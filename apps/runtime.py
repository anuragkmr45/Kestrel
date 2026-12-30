"""Single-role development containers. The issuer is private to the API process."""

import asyncio
import os
import re
import signal
import sys
from time import monotonic

import psycopg
import uvicorn
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout, TooManyRequests

from apps.health import HTTP, PULSE
from apps.monitor import observe
from apps.qa_load import owners
from apps.session import operator
from checks.identities import INDIA, REGIONAL, TENANT, VIEWER
from src.kestrel.adapters import board_socket
from src.kestrel.adapters.inference.simulated import SOCKET, SimulatedClient, reserve
from src.kestrel.control.questions import maintain
from src.kestrel.control.service import Control
from src.kestrel.deployment import require_runtime
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.http.routes import PRIVATE, create_api
from src.kestrel.store import DATABASES, service_pool
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.model import ModelRoute
from src.kestrel.worker.pilot import PilotWorker
from warehouse.sales import Warehouse

OWNERS = owners() or tuple((TENANT, key) for key in (INDIA, REGIONAL, VIEWER))


def mode():
    selected = os.environ.get("INFERENCE_MODE", "mock")
    if selected == "paired-qa":
        projects = {
            os.environ[k] for k in ("KESTREL_QA_PROJECT", "KESTREL_DRAFT_PROJECT") if k in os.environ
        }
        if len(projects) != 1 or not re.fullmatch(r"kestrel-qa-[0-9a-f]{16}", projects.pop()):
            raise ValueError("Disposable project required")
        # Only a disposable worker can inject the bounded operator. This
        # label identifies the test mode and never establishes readiness.
        return selected
    if selected == "remote":
        # Retain deterministic service during an outage. Never impersonate a live
        # model with the simulation or infer qualification from a health response.
        return "remote-unavailable"
    if selected != "mock":
        raise ValueError("Unknown inference mode")
    return selected


class OptionalSimulation(ModelRoute):
    @staticmethod
    def eligible(base, request):
        # Evaluate availability only before dispatch. Once admitted there is no
        # fallback through a failed probe or an uncertain generation.
        return SOCKET.is_socket() and ModelRoute.eligible(base, request)


def model_route(tracer=None):
    if tracer is not None:
        tracer = tracer.component("simulation")
    return (
        OptionalSimulation(lambda: SimulatedClient(tracer=tracer), reserve) if mode() == "mock" else None
    )


def connected(*pools):
    for pool in pools:
        with pool.connection(timeout=1) as db:
            expected = DATABASES[pool.name][0]
            if (
                db.execute("""SELECT current_database(),current_user,inet_server_addr(),
                    current_setting('kestrel.instance'),current_setting('server_version_num')::int/10000""").fetchone()
                != (expected, pool.name, None, expected.removeprefix("kestrel_"), 17)
            ):
                return False
    return True


def bound_api(identity, control, warehouse, tracer=None):
    data = Warehouse(warehouse)
    service = Control(control, warehouse=data, dashboards=board_socket.mode())
    api = create_api(identity, service.handlers(), tracer=tracer)

    @api.get("/healthz", include_in_schema=False)
    def health():
        return JSONResponse({"status": "running", "synthetic": True}, headers=PRIVATE)

    @api.get("/readyz", include_in_schema=False)
    def ready():
        try:
            ok = connected(control, warehouse)
        except (psycopg.Error, PoolTimeout, TooManyRequests, OSError):
            ok = False
        return JSONResponse(
            {"ready": ok, "synthetic": True, "inference": mode()},
            status_code=200 if ok else 503,
            headers=PRIVATE,
        )

    return api


async def serve_api():
    require_runtime(11001)
    mode()
    # Reserve one API login for LISTEN and one for the optional private observer.
    slots = 2 if board_socket.mode() else 3
    with service_pool("k_api", size=slots) as control, service_pool("k_results") as warehouse:
        async with observe("api", control, OWNERS, mode()) as tracer:
            identity = Identity(SyntheticIssuer(environment="development"), control)
            api = bound_api(identity, control, warehouse, tracer)
            server = uvicorn.Server(
                uvicorn.Config(
                    api,
                    uds=HTTP,
                    access_log=False,
                    server_header=False,
                    proxy_headers=False,
                    ws="none",
                    limit_concurrency=64,
                    timeout_graceful_shutdown=10,
                    log_level="critical",
                )
            )
            halt = asyncio.Event()
            async with operator(identity):
                maintenance = asyncio.create_task(maintain(control, OWNERS, halt))
                try:
                    await server.serve()
                    if not server.started:
                        raise RuntimeError("API failed to start")
                finally:
                    halt.set()
                    await maintenance


async def serve_worker(*, route=None):
    require_runtime(11002)
    if (route is not None) != (mode() == "paired-qa"):
        raise ValueError("Missing or unexpected QA injection")
    halt = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, halt.set)
    with service_pool("k_worker") as control, service_pool("k_executor") as warehouse:
        async with observe("worker", control, OWNERS, mode()) as tracer:
            worker = PilotWorker(
                Leases(control, OWNERS, tracer=tracer),
                Warehouse(warehouse),
                model=model_route(tracer) if route is None else route(tracer),
                dashboards=board_socket.mode(),
            )
            work = asyncio.create_task(worker.serve(halt))

            async def heartbeat():
                while not halt.is_set() and not work.done():
                    try:
                        if await asyncio.to_thread(connected, control, warehouse):
                            PULSE.write_text(str(monotonic()))
                    except (psycopg.Error, OSError, PoolTimeout, TooManyRequests):
                        PULSE.unlink(missing_ok=True)
                    try:
                        await asyncio.wait_for(halt.wait(), timeout=5)
                    except TimeoutError:
                        pass

            monitor = asyncio.create_task(heartbeat())
            try:
                await asyncio.wait({work, monitor}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                halt.set()
                PULSE.unlink(missing_ok=True)
                await asyncio.gather(work, monitor)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        if sys.argv[1:] == ["api"]:
            asyncio.run(serve_api())
        elif sys.argv[1:] == ["worker"]:
            asyncio.run(serve_worker())
        else:
            raise ValueError("Unknown service")
    except Exception as exc:
        print("Service unavailable", type(exc).__name__, getattr(exc, "sqlstate", None), file=sys.stderr)
        raise SystemExit(1) from None
