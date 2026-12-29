"""R04 + K08. Loss of access must not orphan a runnable job or replay an effect."""

from uuid import uuid4

from psycopg.errors import LockNotAvailable

from checks.identities import TENANT
from src.kestrel.http.routes import Problem
from src.kestrel.store import service_pool
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.questions import pause
from tests.db.support import DatabaseCase


class Revocation(DatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.workers = self.enterContext(service_pool("k_worker"))
        self.jobs = Leases(self.workers, ((TENANT, self.principal),))
        self.ticket = await self.api.createTurn(**self.command())
        self.turn = self.ticket["turn_id"]

    def disable(self):
        self.admin.execute(
            "UPDATE kestrel.principals SET disabled_at=clock_timestamp() WHERE principal_id=%s",
            (self.principal,),
        )

    def check_fence(self, *, pending=False):
        status, stage, code, token, until, finished, seq, answer = self.admin.execute(
            """SELECT status,stage,reason_code,lease_token,lease_until,finished_at,event_seq,answer
            FROM kestrel.turns WHERE turn_id=%s""",
            (self.turn,),
        ).fetchone()
        self.assertEqual(
            (status, stage), ("reconciling", "reconcile") if pending else ("denied", "stop")
        )
        self.assertEqual((code, token, until, answer), ("scope_denied", None, None, None))
        self.assertEqual(finished is None, pending)
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 0
        )
        self.assertEqual(
            self.scalar(
                "SELECT status FROM kestrel.turn_events WHERE turn_id=%s AND event_id=%s", self.turn, seq
            ),
            status,
        )
        self.assertEqual(
            self.admin.execute(
                "SELECT decision FROM kestrel.audit WHERE action='revoke_work' AND turn_id=%s",
                (self.turn,),
            ).fetchall(),
            [("review_required" if pending else "denied",)],
        )
        self.assertIsNone(self.jobs.claim())

    async def test_revoke_serializes_with_inflight_worker(self):
        lease = self.jobs.claim()
        with self.jobs.locked(lease) as (worker, _):
            self.assertNotEqual(worker.info.backend_pid, self.admin.info.backend_pid)
            # A second writer cannot publish revocation halfway through the worker transaction.
            with self.assertRaises(LockNotAvailable), self.admin.transaction():
                self.admin.execute("SET LOCAL lock_timeout = '100ms'")
                self.disable()
        self.disable()
        self.check_fence()
        with self.assertRaises(Problem):
            self.jobs.renew(lease)

    async def test_disabled_queued_turn_does_not_occupy_a_slot(self):
        self.disable()
        self.check_fence()
        await self.rejected(self.api.getTurn(turn_id=self.turn), 403)
        self.admin.execute(
            "UPDATE kestrel.principals SET disabled_at=NULL WHERE principal_id=%s", (self.principal,)
        )
        self.check_fence()
        await self.rejected(self.api.getTurn(turn_id=self.turn), 404)

    async def test_grant_removal_closes_paused_turn(self):
        lease = self.jobs.claim()
        self.assertEqual(pause(self.jobs, lease, "metric"), "needs_input")
        self.admin.execute("DELETE FROM kestrel.entitlements WHERE principal_id=%s", (self.principal,))
        self.check_fence()

    async def test_role_revision_fences_old_lease(self):
        lease = self.jobs.claim()
        self.admin.execute(
            "UPDATE kestrel.entitlements SET scope_ref='other:v1' WHERE principal_id=%s",
            (self.principal,),
        )
        self.check_fence()
        with self.assertRaises(Problem):
            self.jobs.renew(lease)

    async def test_dispatched_effect_preserved_for_reconciliation(self):
        lease = self.jobs.claim()
        op = uuid4()
        with self.jobs.locked(lease) as (c, row):
            c.execute(
                """INSERT INTO operations(tenant_id,thread_id,turn_id,operation_id,step_key,
                   kind,status,input_digest) VALUES(%s,%s,%s,%s,'primary','query','reserved','test')""",
                (TENANT, row["thread_id"], lease.turn_id, op),
            )
            c.execute("UPDATE operations SET status='dispatching' WHERE operation_id=%s", (op,))
        self.disable()
        self.check_fence(pending=True)
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.operations WHERE operation_id=%s", op), "dispatching"
        )
        self.assertIsNotNone(
            self.scalar("SELECT cancel_requested_at FROM kestrel.turns WHERE turn_id=%s", self.turn)
        )
        with self.assertRaises(Problem):
            self.jobs.renew(lease)

    async def test_transaction_rollback_does_not_publish_a_false_revocation(self):
        with self.admin.transaction(force_rollback=True):
            self.disable()
            self.assertEqual(
                self.scalar("SELECT status FROM kestrel.turns WHERE turn_id=%s", self.turn), "denied"
            )
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.turns WHERE turn_id=%s", self.turn), "queued"
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.audit WHERE turn_id=%s AND action='revoke_work'", self.turn
            ),
            0,
        )
        await self.cancel(self.ticket)
