"""R10. DB-backed fault points reused at K24. Never resubmit an uncertain query."""

import asyncio
from unittest.mock import patch
from uuid import UUID

from src.kestrel.domain.plan import FIRST, SalesPlan
from src.kestrel.worker.leases import Fenced, Leases
from src.kestrel.worker.pilot import PilotWorker
from tests.db.test_operations import T3, T4, sales_turn
from tests.db.test_pilot import PilotCase


class Reconciliation(PilotCase):
    def replacement(self):
        return PilotWorker(Leases(self.workers, self.worker.jobs.owners), self.warehouse)

    def expire(self, turn):
        self.admin.execute(
            "UPDATE kestrel.turns SET lease_until=now()-interval '1s' WHERE turn_id=%s", (turn,)
        )

    async def lost(self, item, version):
        cmd = self.command(item["input"], version=version)
        ticket = await self.api.createTurn(**cmd)
        lease = self.worker.jobs.claim()
        self.assertEqual(lease.turn_id, UUID(ticket["turn_id"]))
        original = self.warehouse.receipt
        committed = []

        def disconnect(actor, op, source, **options):
            response = original(actor, op, source, **options)
            committed.append((op, source, response))
            raise ConnectionError("synthetic_response_loss")

        with patch.object(self.warehouse, "receipt", side_effect=disconnect):
            self.assertEqual(self.worker.process(lease), "reconcile")
        self.assertEqual(len(committed), 1)
        self.assertEqual(await self.api.createTurn(**cmd), ticket)
        self.assertEqual((await self.api.getTurn(turn_id=ticket["turn_id"]))["status"], "reconciling")
        self.expire(lease.turn_id)
        return ticket, lease, *committed[0]

    async def test_lost_fixed_ack_change_source_fence_old_lease(self):
        rank = await sales_turn(self, T3, 0)
        ticket, old, op, source, result = await self.lost(T4, 1)
        update = """UPDATE sales_source.daily SET net_amount=%s
           WHERE snapshot_id=%s AND product_id='A' AND business_day='2024-01-01'"""
        self.source.execute(update, (950, FIRST))
        try:
            fresh = self.replacement()
            contenders = await asyncio.gather(
                asyncio.to_thread(fresh.jobs.claim), asyncio.to_thread(self.worker.jobs.claim)
            )
            winners = [lease for lease in contenders if lease]
            self.assertEqual(len(winners), 1)
            self.assertNotEqual(winners[0].token, old.token)
            with self.assertRaises(Fenced):
                self.worker.effects.settle(old, op, source, result)
            with patch.object(self.warehouse, "compute", side_effect=AssertionError("second primary")):
                self.assertEqual(fresh.process(winners[0]), "succeeded")
            self.assertIsNone(await self.worker.once())
            state = await self.api.getTurn(turn_id=ticket["turn_id"])
            self.assertEqual(state["result_id"], str(result.result_id))
            self.assertEqual(state["analysis"]["cohort"]["result_id"], rank["result_id"])
            self.assertIn("INR 180.00", state["answer"])
            self.assertEqual(state["committed_version"], 2)
            self.assertEqual(
                (await self.api.getResult(result_id=state["result_id"]))["rows"], T4["expected"]["rows"]
            )
            self.assertEqual(
                self.admin.execute(
                    """SELECT count(*),count(DISTINCT s.state_id),count(t.answer)
                FROM kestrel.turns t JOIN kestrel.operations o USING(tenant_id,thread_id,turn_id)
                JOIN kestrel.analysis_states s USING(tenant_id,thread_id,turn_id)
                WHERE t.turn_id=%s AND o.status='succeeded' AND o.operation_id=%s""",
                    (old.turn_id, op),
                ).fetchone(),
                (1, 1, 1),
            )
            self.assertEqual(
                self.source.execute(
                    """SELECT count(*) FROM kestrel_jobs.receipts
                WHERE operation_id=%s AND result_id=%s""",
                    (op, result.result_id),
                ).fetchone()[0],
                1,
            )
            with self.assertRaises(Fenced):
                self.worker.effects.complete(
                    old, source, result, "Late answer", cohort=source.plan.cohort
                )
        finally:
            self.source.execute(update, (50, FIRST))

    async def test_missing_receipt_fences_late_warehouse_submit(self):
        ticket = await self.api.createTurn(**self.command())
        old = self.worker.jobs.claim()
        source = self.warehouse.prepare(old.actor, SalesPlan())
        op = self.worker.effects.dispatch(old, source)
        self.expire(old.turn_id)
        with patch.object(self.warehouse, "compute", side_effect=AssertionError("late submit")):
            self.assertEqual(await self.replacement().once(), "failed")
            late = self.warehouse.receipt(old.actor, op, source, action="submit", deadline=old.deadline)
        self.assertEqual(late.status, "stopped")
        self.assertEqual((await self.api.getTurn(turn_id=ticket["turn_id"]))["status"], "failed")
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 0
        )

    async def test_cancel_after_commit_records_one_receipt_without_publishing(self):
        ticket, old, op, source, result = await self.lost(T3, 0)
        await self.cancel(ticket)
        with patch.object(self.warehouse, "compute", side_effect=AssertionError("second query")):
            self.assertEqual(await self.replacement().once(), "stopped")
        state = await self.api.getTurn(turn_id=ticket["turn_id"])
        self.assertEqual(state["status"], "cancelled")
        self.assertNotIn("answer", state)
        self.assertNotIn("result_id", state)
        await self.rejected(self.api.getResult(result_id=str(result.result_id)), 404)
        await self.rejected(
            self.api.createTurn(**self.command(referenced_result_id=str(result.result_id))), 404
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.analysis_states WHERE turn_id=%s", old.turn_id), 0
        )
        self.assertEqual(
            self.scalar("SELECT external_ref FROM kestrel.operations WHERE operation_id=%s", op),
            str(result.result_id),
        )

    async def test_elapsed_turn_deadline_requires_settlement_without_publication(self):
        ticket, old, op, source, result = await self.lost(T3, 0)
        # Let database time elapse. This is distinct from aging a simulated escalation record.
        self.admin.execute(
            """UPDATE kestrel.turns SET deadline_at=clock_timestamp()+interval '100 milliseconds'
            WHERE turn_id=%s""",
            (old.turn_id,),
        )
        await asyncio.sleep(0.15)
        self.assertTrue(
            self.scalar(
                "SELECT deadline_at < clock_timestamp() FROM kestrel.turns WHERE turn_id=%s", old.turn_id
            )
        )
        with patch.object(self.warehouse, "compute", side_effect=AssertionError("second query")):
            self.assertEqual(await self.replacement().once(), "stopped")
        final = await self.api.getTurn(turn_id=ticket["turn_id"])
        self.assertEqual(final["status"], "expired")
        self.assertEqual(final["problem"]["code"], "deadline_expired")
        self.assertNotIn("answer", final)
        await self.rejected(self.api.getResult(result_id=str(result.result_id)), 404)
        self.assertEqual(
            self.scalar("SELECT external_ref FROM kestrel.operations WHERE operation_id=%s", op),
            str(result.result_id),
        )
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 0
        )

    async def test_interruption_after_control_settlement_reuses_manifest(self):
        ticket = await self.api.createTurn(**self.command())
        old = self.worker.jobs.claim()
        with (
            patch.object(self.worker.effects, "complete", side_effect=ConnectionError("lost worker")),
            self.assertRaises(ConnectionError),
        ):
            self.worker.process(old)
        original = self.scalar(
            "SELECT external_ref FROM kestrel.operations WHERE turn_id=%s", old.turn_id
        )
        await self.rejected(self.api.getResult(result_id=original), 404)
        self.expire(old.turn_id)
        with patch.object(self.warehouse, "compute", side_effect=AssertionError("duplicate effect")):
            self.assertEqual(await self.replacement().once(), "succeeded")
        self.assertEqual((await self.api.getTurn(turn_id=ticket["turn_id"]))["result_id"], original)

    async def test_verified_result_survives_later_presentation_failure(self):
        ticket = await self.api.createTurn(**self.command())
        lease = self.worker.jobs.claim()
        with (
            patch.object(self.worker.effects, "complete", side_effect=ConnectionError("presentation")),
            self.assertRaises(ConnectionError),
        ):
            self.worker.process(lease)
        self.worker.jobs.stop(lease)
        failed = await self.api.getTurn(turn_id=ticket["turn_id"])
        self.assertEqual(failed["status"], "failed")
        self.assertEqual((await self.api.getResult(result_id=failed["result_id"]))["rows"], [["400.00"]])
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 0
        )

    async def test_unavailable_lookup_backs_off_and_escalates_once(self):
        ticket, old, op, source, result = await self.lost(T3, 0)
        fresh = self.replacement()
        lease = fresh.jobs.claim()
        with self.admin.transaction():
            self.admin.execute("SELECT set_config('kestrel.lease_token',%s,true)", (str(lease.token),))
            self.admin.execute(
                """UPDATE kestrel.operations SET created_at=now()-interval '3 minutes'
                             WHERE operation_id=%s""",
                (op,),
            )
        with patch.object(self.warehouse, "receipt", side_effect=ConnectionError("no lookup")) as calls:
            self.assertEqual(fresh.process(lease), "reconcile")
            self.assertIsNone(fresh.jobs.claim())
            self.expire(old.turn_id)
            self.assertEqual(await fresh.once(), "reconcile")
            self.assertEqual(calls.call_count, 2)
            self.assertTrue(
                all(call.kwargs.get("action", "lookup") == "lookup" for call in calls.call_args_list)
            )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.audit WHERE turn_id=%s AND action='reconcile_query'",
                old.turn_id,
            ),
            1,
        )
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.operations WHERE operation_id=%s", op), "unknown"
        )
        self.expire(old.turn_id)
        self.assertEqual(await fresh.once(), "succeeded")
        self.assertEqual(
            (await self.api.getTurn(turn_id=ticket["turn_id"]))["result_id"], str(result.result_id)
        )
