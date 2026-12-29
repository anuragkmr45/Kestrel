"""Dedicated short-lived process. Receives ephemeral test inputs via private pipes."""

import asyncio
import select
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from checks.identities import INDIA, TENANT
from src.kestrel.adapters.inference.analysis import BASELINE, AnalysisClient, Runtime
from src.kestrel.adapters.inference.private import Client, Credential, Endpoint
from src.kestrel.domain.proposal import BYTE_FIXTURE
from src.kestrel.http.contract import decode
from src.kestrel.store import service_pool
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.model import ModelRoute
from src.kestrel.worker.pilot import PilotWorker
from warehouse.sales import Warehouse


def reserve(_):
    # A second process verifies the committed reservation directly on PG17.
    print("reserved", flush=True)
    if not select.select([sys.stdin], [], [], 1.5)[0]:
        return False
    return sys.stdin.buffer.readline(4) == b"ok\n"


def route(config):
    root = Path(config["root"])
    endpoint = Endpoint(
        "127.0.0.1", config["port"], root / "issuer.crt", root / "worker.crt", root / "worker.key"
    )
    end = datetime.now(UTC) + timedelta(seconds=20)
    token = Credential(config["token"], end)
    observed = Runtime(*BASELINE, end, run_id=UUID(config["run"]))
    return ModelRoute(
        lambda: AnalysisClient(Client(endpoint, lambda: token), lambda: observed, BYTE_FIXTURE), reserve
    )


def main():
    config = decode(sys.stdin.buffer.readline(2049), 2048)
    with service_pool("k_worker", size=1) as workers, service_pool("k_executor", size=1) as readers:
        jobs = Leases(workers, ((TENANT, INDIA),))
        model = route(config) if config["mode"] == "issue" else None
        worker = PilotWorker(jobs, Warehouse(readers), model=model)
        lease = jobs.claim()
        if not lease or lease.turn_id != UUID(config["turn"]):
            raise RuntimeError("unexpected_turn")
        if (lease.phase == "running") != (model is not None):
            raise RuntimeError("unexpected_phase")
        outcome = asyncio.run(jobs.supervise(lease, lambda: worker.monitored(lease)))
        print(outcome, flush=True)


if __name__ == "__main__":
    main()
