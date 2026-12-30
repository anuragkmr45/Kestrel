"""K24 and R10. Drop a real PG17 commit acknowledgement under R09 history."""

from contextlib import contextmanager
from time import monotonic, sleep
from unittest.mock import patch
from uuid import UUID

from checks.catalogue import refresh
from src.kestrel.domain.plan import FIRST
from src.kestrel.domain.proposal import BYTE_FIXTURE
from src.kestrel.store import service_pool
from src.kestrel.worker.flow import Analysis
from src.kestrel.worker.guard import ProposalGuard
from src.kestrel.worker.leases import Fenced, Leases
from src.kestrel.worker.pilot import PilotWorker
from tests.db.test_edits import EXCLUDE
from tests.db.test_pilot import PilotCase


class CommitLoss(PilotCase):
    @contextmanager
    def drop_ack(self, *args, **kwargs):
        with self.session(*args, **kwargs) as c:
            yield c
            if not kwargs.get("write"):
                return
            self.assertFalse(self.dropped)
            self.op = self.scalar(
                """SELECT operation_id FROM kestrel.operations
                   WHERE turn_id=%s AND step_key='primary' AND status='dispatching'""",
                self.turn,
            )
            # The worker never consumes the COMMIT response. Observe visibility
            # from a different warehouse session, then discard the actual socket.
            c.pgconn.send_query(b"COMMIT")
            try:
                self.assertEqual(c.pgconn.flush(), 0)
                end = monotonic() + 2
                while monotonic() < end:
                    observed = self.source.execute(
                        """SELECT result_id FROM kestrel_jobs.receipts
                           WHERE operation_id=%s AND status='ready'""",
                        (self.op,),
                    ).fetchone()
                    if observed:
                        (self.result,) = observed
                        break
                    sleep(0.005)
                else:
                    self.fail("independent session did not see the commit")
            finally:
                c.close()
            self.dropped = c.closed
            raise ConnectionResetError("lost_commit_acknowledgement")

    async def lose(self):
        refresh(self.admin)
        self.first = await self.ask(EXCLUDE)
        for version in range(1, 8):
            await self.ask("Keep these filters for 2025.", version)
        guard = ProposalGuard(self.worker.jobs, self.warehouse, BYTE_FIXTURE)
        actor = self.auth.resolve(self.token, "createTurn")
        self.assertIsNotNone(guard.summaries.compact(actor, UUID(self.branch)))
        args = self.command("Keep these filters for 2024.", 8)
        ticket = await self.api.createTurn(**args)
        self.turn = ticket["turn_id"]
        self.old = self.worker.jobs.claim()
        self.assertEqual(self.old.turn_id, UUID(self.turn))
        self.assertEqual(guard.prompt(self.old).binding.evidence.base.plan.excluded, ("F",))
        self.assertEqual(len(guard.summaries.recall(self.old).summary), 5)
        self.dropped = False
        self.session = self.warehouse.session
        with patch.object(self.warehouse, "session", self.drop_ack):
            self.assertEqual(self.worker.process(self.old), "reconcile")
        self.assertTrue(self.dropped)
        self.assertEqual(await self.api.createTurn(**args), ticket)
        self.assertEqual((await self.api.getTurn(turn_id=self.turn))["status"], "reconciling")
        self.assert_pending()
        self.expire()
        pool = self.enterContext(service_pool("k_worker", size=1))
        self.fresh = PilotWorker(Leases(pool, self.worker.jobs.owners), self.warehouse)

    def expire(self):
        self.admin.execute(
            "UPDATE kestrel.turns SET lease_until=clock_timestamp()-interval '1s' WHERE turn_id=%s",
            (self.turn,),
        )

    def assert_pending(self):
        self.assertEqual(
            self.admin.execute(
                """SELECT o.operation_id,o.status,t.answer,b.version
                   FROM kestrel.operations o JOIN kestrel.turns t USING(tenant_id,turn_id)
                   JOIN kestrel.branches b ON (b.tenant_id,b.branch_id)=(t.tenant_id,t.branch_id)
                   WHERE t.turn_id=%s""",
                (self.turn,),
            ).fetchall(),
            [(self.op, "unknown", None, 8)],
        )

    @contextmanager
    def lookup_only(self, count=1):
        with (
            patch.object(self.warehouse, "compute", side_effect=AssertionError("second submit")),
            patch.object(Analysis, "_plan", side_effect=AssertionError("second plan")),
            patch.object(self.warehouse, "receipt", wraps=self.warehouse.receipt) as lookups,
        ):
            yield
        self.assertEqual(
            [(call.args[1], call.kwargs.get("action", "lookup")) for call in lookups.call_args_list],
            [(self.op, "lookup")] * count,
        )


class Recover(CommitLoss):
    async def test_original_answer_after_change_and_withdrawal_of_old_summary_source(self):
        await self.lose()
        self.source.execute(
            "UPDATE kestrel_jobs.receipts SET revoked_at=now() WHERE result_id=%s",
            (self.first["result_id"],),
        )
        change = """UPDATE sales_source.daily SET net_amount=%s WHERE snapshot_id=%s
                    AND product_id='A' AND business_day='2024-01-01'"""
        self.assertEqual(self.source.execute(change, (950, FIRST)).rowcount, 1)
        try:
            with self.lookup_only():
                self.assertEqual(await self.fresh.once(), "succeeded")
            with self.assertRaises(Fenced):
                self.worker.effects.read(self.old)
            self.assertIsNone(await self.fresh.once())
            result = await self.api.getTurn(turn_id=self.turn)
            self.assertEqual(result["committed_version"], 9)
            self.assertEqual(result["result_id"], str(self.result))
            self.assertEqual(result["analysis"]["filters"], self.first["analysis"]["filters"])
            self.assertIn("INR 180.00", result["answer"])
            self.assertEqual(
                self.admin.execute(
                    """SELECT o.operation_id,r.result_id,s.turn_id FROM kestrel.operations o
                       JOIN kestrel.results r USING(tenant_id,operation_id)
                       JOIN kestrel.analysis_states s USING(tenant_id,turn_id)
                       WHERE o.turn_id=%s AND o.status='succeeded'""",
                    (self.turn,),
                ).fetchall(),
                [(self.op, self.result, UUID(self.turn))],
            )
            await self.api.createTurn(**self.command("Keep these filters for 2025.", 9))
            check = self.fresh.jobs.claim()
            guard = ProposalGuard(self.fresh.jobs, self.warehouse, BYTE_FIXTURE)
            self.assertEqual(guard.prompt(check).binding.evidence.base.plan.excluded, ("F",))
            self.assertEqual(guard.summaries.recall(check).summary, ())
            self.fresh.jobs.stop(check)
        finally:
            self.source.execute(change, (50, FIRST))
