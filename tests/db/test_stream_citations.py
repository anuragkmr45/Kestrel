"""K36. Reducing idle stream reads must preserve every result authority check."""

from unittest.mock import patch
from uuid import uuid4

from src.kestrel.http.routes import Call, Problem
from tests.db.test_operations import T3, T4
from tests.db.test_pilot import PilotCase


class StreamCitations(PilotCase):
    def request(self, turn):
        actor = self.auth.resolve(self.token, "getTurnEvents")
        return Call("getTurnEvents", {"turn_id": turn["turn_id"]}, actor, uuid4())

    async def revoked(self, turn, result):
        call = self.request(turn)
        stream = await self.service.streams.open(call)
        self.assertEqual((await anext(stream))["event_id"], 1)
        self.assertEqual(
            self.source.execute(
                "UPDATE kestrel_jobs.receipts SET revoked_at=now() WHERE result_id=%s",
                (result["result_id"],),
            ).rowcount,
            1,
        )
        with self.assertRaises(StopAsyncIteration):
            await anext(stream)
        with self.assertRaises(Problem) as rejected:
            await self.service.streams.open(call)
        self.assertEqual(rejected.exception.status, 404)

    async def test_idle_wake_then_committed_result(self):
        turn = await self.api.createTurn(**self.command())
        call = self.request(turn)
        streams = self.service.streams
        with patch.object(streams.results, "check", wraps=streams.results.check) as check:
            self.assertEqual(streams.read(call, 0)[0][0]["event_id"], 1)
            self.assertEqual(streams.read(call, 1), ([], False))
            check.assert_not_called()
            self.assertEqual(await self.worker.once(), "succeeded")
            streams.read(call, 1)
            check.assert_called_once()
        completed = await self.api.getTurn(turn_id=turn["turn_id"])
        await self.revoked(turn, completed)

    async def test_pending_turn_referencing_prior_result(self):
        source = await self.ask()
        turn = await self.api.createTurn(
            **self.command(version=1, referenced_result_id=source["result_id"])
        )
        try:
            await self.revoked(turn, source)
        finally:
            await self.cancel(turn)

    async def test_cohort_origin_also_remains_required(self):
        source = await self.ask(T3["input"])
        turn = await self.ask(T4["input"], 1)
        self.assertEqual(turn["status"], "succeeded")
        await self.revoked(turn, source)

    async def test_checkpoint_only_after_presentation_failure(self):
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
        await self.revoked(ticket, failed)
