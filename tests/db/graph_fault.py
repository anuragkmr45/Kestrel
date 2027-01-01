"""Disposable PG17 child process for the commit/crash boundary."""

import os
import sys
from uuid import UUID

from checks.identities import INDIA, TENANT
from checks.install import CONTROL, connect
from src.kestrel.domain.proposal import BYTE_FIXTURE
from src.kestrel.store import service_pool
from src.kestrel.worker.guard import ProposalGuard
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.pilot import PilotWorker
from warehouse.sales import Warehouse

COMMITTED = 84


class Interrupt(Warehouse):
    def receipt(self, *args, **options):
        result = super().receipt(*args, **options)
        if options.get("action") == "submit" and result.status == "ready":
            # No finally, acknowledgement, retry or cleanup in the crashed process.
            os._exit(COMMITTED)
        raise RuntimeError("unexpected_receipt")


def crash(expected):
    with connect(CONTROL) as c:
        if not c.execute(
            "SELECT 1 FROM kestrel.turns WHERE turn_id=%s AND status='queued'", (expected,)
        ).fetchone():
            raise RuntimeError("missing_fixture")
    with service_pool("k_executor", size=1) as readers, service_pool("k_worker", size=1) as workers:
        worker = PilotWorker(Leases(workers, ((TENANT, INDIA),)), Interrupt(readers))
        lease = worker.jobs.claim()
        if not lease or lease.turn_id != expected:
            raise RuntimeError("wrong_turn")
        guard = ProposalGuard(worker.jobs, worker.warehouse, BYTE_FIXTURE)
        prompt = guard.prompt(lease)
        if (
            prompt.binding.evidence.base.plan.excluded != ("F",)
            or len(guard.summaries.recall(lease).summary) != 5
        ):
            raise RuntimeError("missing_summary")
        worker.process(lease)
        raise RuntimeError("expected_interruption")


if __name__ == "__main__":
    crash(UUID(sys.argv[1]))
