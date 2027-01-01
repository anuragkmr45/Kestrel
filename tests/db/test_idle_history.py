"""R09. Exercise the real idle path, including abandoned claims and active grants."""

import asyncio
from unittest.mock import patch
from uuid import UUID

import psycopg

from checks.identities import INDIA, TENANT
from src.kestrel.store import scoped
from src.kestrel.worker.idle import IdleHistory, enqueue
from src.kestrel.worker.pilot import PilotWorker
from tests.db.test_edits import EXCLUDE
from tests.db.test_pilot import PilotCase


class Idle(PilotCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.actor = self.auth.resolve(self.token, "createTurn")
        self.history = IdleHistory(self.worker.jobs, self.warehouse)
        self.branch_id = UUID(self.branch)

    def values(self):
        return self.admin.execute(
            """SELECT branch_version,cardinality(source_turn_ids) FROM kestrel.summaries
               WHERE branch_id=%s ORDER BY branch_version""",
            (self.branch,),
        ).fetchall()

    def current(self):
        return self.admin.execute(
            "SELECT branch_version,input_units FROM kestrel.summary_work WHERE branch_id=%s",
            (self.branch,),
        ).fetchall()

    def ready(self):
        # Other test branches may also be waiting. Age only this branch.
        self.admin.execute(
            """UPDATE kestrel.summary_work SET due_at=clock_timestamp()-interval '1 day'
                WHERE branch_id=%s""",
            (self.branch,),
        )

    async def seed(self, count=8):
        first = await self.ask(EXCLUDE)
        for v in range(1, count):
            reply = await self.ask("Keep these filters for 2024.", v)
            self.assertEqual(reply["committed_version"], v + 1)
        self.ready()
        return first

    async def test_service_replacement_consumes_one_hint_without_changing_state(self):
        await self.seed(9)
        self.assertEqual(self.current(), [(9, 0)])
        before = self.scalar(
            "SELECT head_state_id FROM kestrel.branches WHERE branch_id=%s", self.branch
        )
        other = PilotWorker(self.worker.jobs, self.warehouse)
        halt = asyncio.Event()
        worker = asyncio.create_task(other.serve(halt))
        try:
            async with asyncio.timeout(5):
                while not self.values() or self.current():
                    await asyncio.sleep(0.05)
        finally:
            halt.set()
            await asyncio.wait_for(worker, 4)
        self.assertEqual(self.values(), [(9, 6)])
        self.assertEqual(
            self.scalar("SELECT head_state_id FROM kestrel.branches WHERE branch_id=%s", self.branch),
            before,
        )
        fresh = await self.ask("Keep these filters for 2025.", 9)
        self.assertTrue(fresh["answer"].endswith("350.00."))
        self.ready()
        self.history.once()
        self.assertFalse(self.current())
        self.assertEqual(self.values(), [(9, 6)])

    async def test_interactive_work_takes_priority_and_supersedes_a_claim(self):
        await self.seed()
        await self.api.createTurn(**self.command("Keep these filters for 2025.", 8))
        self.assertIsNone(self.history.once())
        self.assertEqual(self.current(), [(8, 0)])
        self.assertEqual(await self.worker.once(), "succeeded")
        self.assertEqual(self.current(), [(9, 0)])
        self.ready()
        actor, row = self.history._claim()
        self.assertEqual(row[:2], (self.branch_id, 9))
        await self.ask("Keep these filters for 2024.", 9)
        with patch.object(self.history, "_claim", return_value=(actor, row)):
            self.assertIsNone(self.history.once())
        self.assertEqual(self.current(), [(10, 0)])
        self.ready()
        self.assertIsNotNone(self.history.once())
        self.assertEqual(self.values(), [(10, 7)])

    async def test_high_pressure_propagates_and_invalid_measurement_rolls_back(self):
        await self.seed(4)

        def flag(units):
            with scoped(self.workers, self.actor, "createTurn") as c:
                enqueue(c, self.actor, self.branch_id, 4, input_units=units)

        for invalid in (-1, 6145, True):
            with self.assertRaises(ValueError):
                flag(invalid)
        flag(4915)
        self.assertFalse(self.current())
        flag(4916)
        self.assertEqual(self.current(), [(4, 4916)])
        await self.ask("Keep these filters for 2025.", 4)
        self.assertEqual(self.current(), [(5, 4916)])
        self.ready()
        self.assertIsNotNone(self.history.once())
        self.assertEqual(self.values(), [(5, 2)])

    async def test_abandoned_work_recoverable_and_new_grant_drops_old_citations(self):
        first = await self.seed()
        with patch.object(self.history.memory, "save", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                self.history.once()
        self.assertEqual(self.current(), [(8, 0)])
        self.assertEqual(self.values(), [])
        self.assertTrue(
            self.scalar(
                "SELECT due_at>statement_timestamp() FROM kestrel.summary_work WHERE branch_id=%s",
                self.branch,
            )
        )
        self.admin.execute(
            "UPDATE kestrel.entitlements SET read_result=read_result WHERE tenant_id=%s AND principal_id=%s",
            (TENANT, INDIA),
        )
        self.ready()
        replacement = IdleHistory(self.worker.jobs, self.warehouse)
        self.assertIsNone(replacement.once())
        self.assertFalse(self.values())
        self.assertFalse(self.current())
        await self.rejected(self.api.getResult(result_id=first["result_id"]), 404)

    async def test_hint_private_and_idempotent_after_lost_acknowledgement(self):
        await self.seed()
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            with scoped(self.pool, self.actor, "createTurn") as c:
                c.execute("SELECT branch_id FROM summary_work")
        for subject in ("synthetic-regional", "synthetic-other"):
            other = self.auth.resolve(self.issuer.issue(subject), "createTurn")
            with scoped(self.workers, other, "createTurn") as c:
                self.assertFalse(
                    c.execute(
                        "SELECT branch_id FROM summary_work WHERE branch_id=%s", (self.branch,)
                    ).fetchall()
                )
                self.assertEqual(
                    c.execute("DELETE FROM summary_work WHERE branch_id=%s", (self.branch,)).rowcount, 0
                )
        actor, row = self.history._claim()
        self.assertEqual(row[0], self.branch_id)
        saved = self.history.memory.compact(actor, self.branch_id)
        self.assertIsNotNone(saved)
        self.ready()
        self.assertIsNone(self.history.once())
        self.assertFalse(self.current())
        self.assertEqual(self.values(), [(8, 5)])
