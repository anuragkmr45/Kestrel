"""K24 cold worker replay with PostgreSQL as the only durable checkpoint."""

import asyncio
import json
import sys
from unittest.mock import patch
from uuid import UUID, uuid4

from checks.catalogue import refresh
from src.kestrel.http.contract import ROOT
from src.kestrel.store import service_pool
from src.kestrel.worker.flow import Analysis
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.memory import Summaries
from src.kestrel.worker.pilot import PilotWorker
from tests.db.graph_fault import COMMITTED
from tests.db.test_edits import EXCLUDE
from tests.db.test_pilot import PilotCase


class Graph(PilotCase):
    def checkpoint(self, turn):
        return self.scalar("SELECT checkpoint FROM kestrel.turns WHERE turn_id=%s", turn)

    def expire(self, turn):
        self.admin.execute(
            "UPDATE kestrel.turns SET lease_until=clock_timestamp()-interval '1s' WHERE turn_id=%s",
            (turn,),
        )

    def replacement(self):
        pool = self.enterContext(service_pool("k_worker", size=1))
        return PilotWorker(Leases(pool, self.worker.jobs.owners), self.warehouse)

    async def test_checkpoints_and_events_match(self):
        result = await self.ask()
        turn = result["turn_id"]
        stages = self.admin.execute(
            "SELECT stage FROM kestrel.turn_events WHERE turn_id=%s ORDER BY event_id", (turn,)
        ).fetchall()
        self.assertEqual(
            [s[0] for s in stages],
            [
                "accepted",
                "resolve",
                "retrieve",
                "plan",
                "validate",
                "preflight",
                "execute",
                "verify",
                "compose",
                "complete",
            ],
        )
        cp = self.checkpoint(turn)
        self.assertEqual(cp["visits"], len(stages) - 1)
        self.assertEqual(cp["next_node"], "complete")
        self.assertEqual(cp["verified_result_id"], result["result_id"])
        self.assertEqual(cp["plan_ref"], cp["operation_id"])
        self.assertLess(len(json.dumps(cp).encode()), 1024)
        self.assertNotIn("India net revenue", str(cp))
        self.assertNotIn("400.00", str(cp))
        self.assertNotIn(result["answer"], str(self.spans))

    async def test_process_death_after_warehouse_commit_with_summary(self):
        refresh(self.admin)
        first = await self.ask(EXCLUDE)
        for version in range(1, 8):
            await self.ask("Keep these filters for 2025.", version)
        actor = self.auth.resolve(self.token, "createTurn")
        memory = Summaries(self.worker.jobs, self.warehouse)
        self.assertIsNotNone(memory.compact(actor, UUID(self.branch)))
        arguments = self.command("Keep these filters for 2024.", 8)
        ticket = await self.api.createTurn(**arguments)
        turn = ticket["turn_id"]
        # Release the observer's warehouse slot for the independent service.
        self.source.close()
        child = await asyncio.create_subprocess_exec(
            sys.executable, "-B", "-m", "tests.db.graph_fault", turn, cwd=ROOT
        )
        try:
            self.assertEqual(await asyncio.wait_for(child.wait(), 20), COMMITTED)
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()
        self.assertEqual(await self.api.createTurn(**arguments), ticket)
        saved = self.checkpoint(turn)
        original, status = self.admin.execute(
            "SELECT operation_id,status FROM kestrel.operations WHERE turn_id=%s", (turn,)
        ).fetchone()
        self.assertEqual(
            (saved["next_node"], saved["operation_id"], status),
            ("execute", str(original), "dispatching"),
        )
        self.assertNotIn("verified_result_id", saved)
        self.expire(turn)
        fresh = self.replacement()
        with (
            patch.object(self.warehouse, "compute", side_effect=AssertionError("new submit")),
            patch.object(self.warehouse, "receipt", wraps=self.warehouse.receipt) as calls,
            patch.object(Analysis, "_plan", side_effect=AssertionError("second model call")),
        ):
            self.assertEqual(await fresh.once(), "succeeded")
            self.assertEqual(calls.call_count, 1)
            self.assertEqual(calls.call_args.args[1], original)
            self.assertEqual(calls.call_args.kwargs.get("action", "lookup"), "lookup")
        result = await self.api.getTurn(turn_id=turn)
        self.assertEqual(result["committed_version"], 9)
        self.assertIn("INR 180.00", result["answer"])
        self.assertEqual(result["analysis"]["filters"], first["analysis"]["filters"])
        self.assertEqual(self.checkpoint(turn)["operation_id"], str(original))
        self.assertEqual(self.checkpoint(turn)["verified_result_id"], result["result_id"])
        self.assertIsNone(await fresh.once())
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.analysis_states WHERE turn_id=%s", turn), 1
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", turn), 1
        )

    async def test_before_dispatch_rebuilds_no_issued_effect(self):
        ticket = await self.api.createTurn(**self.command())
        turn = ticket["turn_id"]
        lease = self.worker.jobs.claim()
        with (
            patch.object(Analysis, "_execute", side_effect=ConnectionError),
            self.assertRaises(ConnectionError),
        ):
            self.worker.process(lease)
        self.assertEqual(self.checkpoint(turn)["next_node"], "preflight")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", turn), 0
        )
        self.expire(turn)
        other = self.replacement()
        self.assertEqual(await other.once(), "queued")
        self.assertEqual(await other.once(), "succeeded")
        self.assertEqual(self.checkpoint(turn)["visits"], 14)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", turn), 1
        )

    async def test_stale_release_or_branch_and_insufficient_visits_deny_dispatch(self):
        for replacement in (
            {"release_id": str(uuid4())},
            {"source_branch_version": 1},
            {"scope_ref": "other"},
            {"visits": 28},
        ):
            ticket = await self.api.createTurn(**self.command())
            turn = ticket["turn_id"]
            lease = self.worker.jobs.claim()
            self.admin.execute(
                "UPDATE kestrel.turns SET checkpoint=checkpoint||%s::jsonb WHERE turn_id=%s",
                (json.dumps(replacement), turn),
            )
            with patch.object(self.warehouse, "receipt", side_effect=AssertionError("issued")):
                self.assertEqual(self.worker.process(lease), "stopped")
            self.assertEqual(
                self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", turn), 0
            )
            self.assertLessEqual(self.checkpoint(turn)["visits"], 32)
            self.assertEqual((await self.api.getTurn(turn_id=turn))["status"], "failed")

    async def test_atomic_dispatch_rollback_on_event_failure(self):
        ticket = await self.api.createTurn(**self.command())
        turn = ticket["turn_id"]
        with (
            patch("src.kestrel.worker.effects.append", side_effect=ConnectionError),
            self.assertRaises(ConnectionError),
        ):
            await self.worker.once()
        self.assertEqual(self.checkpoint(turn)["next_node"], "preflight")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", turn), 0
        )
        self.expire(turn)
        self.assertEqual(await self.worker.once(), "queued")
        self.assertEqual(await self.worker.once(), "succeeded")
