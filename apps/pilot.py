"""A disposable synthetic application with a single local origin and no inference service."""

import argparse
import asyncio
import base64
import hashlib
import json
import os
import re
import socket
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

import uvicorn
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from checks.identities import INDIA, REGIONAL, TENANT, VIEWER
from checks.install import CONTROL, connect
from checks.isolated_pg import disposable
from src.kestrel.control.questions import maintain
from src.kestrel.control.service import Control
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.http.contract import ROOT
from src.kestrel.http.routes import PRIVATE, create_api
from src.kestrel.store import service_pool
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.pilot import PilotWorker
from warehouse.sales import Warehouse

WEB = ROOT / "apps/web"


def frontend(api):
    export = WEB / "out"
    index = (export / "index.html").read_bytes()
    hashes = {
        base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")
        for data in re.findall(rb"<script\b[^>]*>(.*?)</script>", index, re.S)
        if data
    }
    safe = " ".join(f"'sha256-{h}'" for h in sorted(hashes))
    headers = PRIVATE | {
        "Content-Security-Policy": f"default-src 'self'; script-src 'self' {safe}; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; "
        "form-action 'self'; base-uri 'none'",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
    }
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"], www_redirect=False)

    @api.get("/", include_in_schema=False)
    async def home():
        return HTMLResponse(index, headers=headers)

    api.mount("/_next/static", StaticFiles(directory=export / "_next/static"))


async def exercise(origin, token, scenario):
    clean = {k: os.environ[k] for k in ("HOME", "PATH", "TMPDIR", "LANG") if k in os.environ}
    if scenario == "journey" and os.environ.get("KESTREL_K18_CAPTURE") == "1":
        (ROOT / ".private").mkdir(mode=0o700, exist_ok=True)
        clean["KESTREL_K18_CAPTURE"] = "1"
    child = await asyncio.create_subprocess_exec(
        "node", "scripts/live.mjs", origin, scenario, env=clean, cwd=WEB, stdin=asyncio.subprocess.PIPE
    )
    try:
        async with asyncio.timeout(100):
            await child.communicate(token.encode("ascii"))
        if child.returncode:
            raise RuntimeError("Browser acceptance failed")
    finally:
        if child.returncode is None:
            child.terminate()
            await child.wait()


async def serve(scenario):
    # Never accept an endpoint or database argument from a user of this command.
    with connect(CONTROL) as admin:
        if admin.execute("SELECT to_regclass('installation.ledger')").fetchone()[0] is None:
            raise RuntimeError("Expected private synthetic installation")
    with ExitStack() as stack:
        pool, workers, wh = [
            stack.enter_context(service_pool(role)) for role in ("k_api", "k_worker", "k_executor")
        ]
        issuer = SyntheticIssuer(environment="development")
        data = Warehouse(wh)
        roster = Leases(workers, tuple((TENANT, p) for p in (INDIA, REGIONAL, VIEWER)))
        if scenario == "journey":
            from .private_fixture import Drafts, FixtureControl, FixtureWorker

            drafts = Drafts()
            control = FixtureControl(pool, data, drafts)
            worker = FixtureWorker(roster, data, drafts)
        else:
            control = Control(pool, warehouse=data)
            worker = PilotWorker(roster, data)
        api = create_api(Identity(issuer, pool), control.handlers())
        frontend(api)
        halt = asyncio.Event()
        server = uvicorn.Server(
            uvicorn.Config(
                api,
                host="127.0.0.1",
                port=0,
                access_log=False,
                proxy_headers=False,
                server_header=False,
                log_level="error",
                timeout_graceful_shutdown=3,
                limit_concurrency=64,
                ws="none",
            )
        )
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        origin = "http://127.0.0.1:" + str(sock.getsockname()[1])
        task = asyncio.create_task(server.serve(sockets=[sock]))
        dispatch = asyncio.create_task(worker.serve(halt))
        expiry = asyncio.create_task(maintain(pool, worker.jobs.owners, halt))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Service unavailable")
                    await asyncio.sleep(0.02)
            token = issuer.issue("synthetic-india")
            if scenario == "interactive":
                with tempfile.NamedTemporaryFile(dir=os.environ["PGHOST"], mode="w") as session:
                    session.write(token)
                    session.flush()
                    print(f"Open {origin} and use the temporary session from {session.name}", flush=True)
                    await asyncio.wait({task, dispatch, expiry}, return_when=asyncio.FIRST_COMPLETED)
            else:
                if scenario == "journey":
                    token = json.dumps(
                        [token, issuer.issue("synthetic-regional"), issuer.issue("synthetic-viewer")]
                    )
                await exercise(origin, token, scenario)
        finally:
            halt.set()
            server.should_exit = True
            await asyncio.gather(task, dispatch, expiry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, default=ROOT / ".private/pg17/bin")
    parser.add_argument("--scenario", choices=("t1", "interactive", "journey"), default="t1")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        asyncio.run(serve(args.scenario))
        return
    if not (WEB / "out/index.html").is_file():
        raise SystemExit(
            "Build with KESTREL_WEB_EXPORT=1 NEXT_TELEMETRY_DISABLED=1 npm run build in apps/web"
        )
    with disposable(args.bin) as (_, invoke):
        invoke(sys.executable, "-B", "-m", "checks.install")
        invoke(sys.executable, "-B", "-m", "apps.pilot", "--child", "--scenario", args.scenario)


if __name__ == "__main__":
    main()
