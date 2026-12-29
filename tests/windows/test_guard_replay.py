"""Adversarial metadata in a disposable, non-live service. Never import a peer fixture as code."""
from contextlib import asynccontextmanager
from dataclasses import replace
from hashlib import sha256
import unittest
from unittest.mock import AsyncMock, call, patch

from deploy.windows import fixture, guard_replay as replay, period_cases, proposal
from tests.windows.test_model_service import Simulated
from tests.windows.test_period_cases import control


class GuardReplay(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = replay.r08_probe.credentials()

    async def asyncSetUp(self):
        # The surrogate data here are distinct from the pinned vectors used by the Docker probe.
        self.control = control()
        pin = sha256(fixture.encode(self.control) + b"\n").hexdigest()
        self.enterContext(patch.dict(replay.qualification_case.HASHES, {"adapter": pin}))
        digest = period_cases.digest(period_cases.examples(self.control))
        self.enterContext(patch.object(period_cases, "FROZEN", digest))
        digest = replay.freeze(tuple(replay.cases(self.control)))
        self.enterContext(patch.object(replay, "FROZEN", digest))
        self.engine = Simulated()
        self.backend = self.engine.backend
        source = self.backend.exchange
        self.observed = []

        async def synthetic(packet):
            reply = await source(packet)
            if packet["op"] == "generate":
                reply["stats"]["input_tokens"] = replay.RENDERED[len(self.observed)]
                self.observed.append(proposal.servable(packet["payload"]))
            return reply

        self.backend.exchange = synthetic
        await self.backend.start()

    async def exercise(self):
        return await replay.evaluate(self.backend, self.control, self.contexts)

    async def test_six_distinct_generations_keep_rights_and_exclusion(self):
        report = await self.exercise()
        self.assertEqual((report["cases"], report["dispatches"], report["refused"]), (12, 6, 6))
        self.assertEqual((report["visible"], report["held"]), (5, 1))
        self.assertTrue(report["restored"])
        self.assertEqual(report["service_ms"]["n"], 6)
        self.assertFalse(report["saved_state_verified"] or report["effects_verified"] or report["paired"])
        self.assertEqual(report["rendered"], list(replay.RENDERED))
        self.assertEqual([proposal.summary(r["summary"])[0]["topic"] for r in self.observed],
                         ["annual", "monthly", "ranked", "retained", "annual", "annual"])
        for item in self.observed:
            self.assertEqual(item, dict(self.observed[0], summary=item["summary"]))
            self.assertEqual(item["state"]["excluded"], ["e8"])
            self.assertEqual(item["editable"], ["period"])
        for private in ("credential", "summary", "request", "content", "aliases", "correlation"):
            self.assertNotIn(private, str(report))

    async def test_noncanonical_input_cannot_reach_worker_even_if_adapter_regresses(self):
        original = self.backend.prepare
        calls = []

        def fail_open(packet):
            if self.observed:
                async def generate():
                    calls.append(True)
                return generate
            return original(packet)

        with patch.object(self.backend, "prepare", fail_open), self.assertRaisesRegex(ValueError, "guard_outcome"):
            await self.exercise()
        self.assertEqual(calls, [])
        self.assertEqual(len(self.observed), 1)

    async def test_wrong_year_on_a_valid_reply_stops_at_first_miss(self):
        self.engine.changes["period"] = period_cases.calendar(2025)
        with self.assertRaisesRegex(ValueError, "guard_outcome"):
            await self.exercise()
        self.assertEqual(len(self.observed), 1)

    async def test_review_loss_must_be_the_cause_of_the_withheld_reply(self):
        original = replay.Review.validate

        def silent_failure(review, packet, result):
            if review.step.label == "review_lost":
                raise RuntimeError("other_failure")
            return original(review, packet, result)

        with (patch.object(replay.Review, "validate", silent_failure),
              self.assertRaisesRegex(ValueError, "unverified_action")):
            await self.exercise()
        self.assertEqual(len(self.observed), 5)

    async def test_changed_token_accounting_or_reordered_controls_hold(self):
        steps = list(replay.frozen(self.control))
        steps[0] = replace(steps[0], label="unknown")
        with patch.object(replay, "cases", return_value=steps), self.assertRaisesRegex(ValueError, "guard_freeze"):
            await self.exercise()
        self.assertEqual(len(self.observed), 0)
        source = self.backend.exchange

        async def damaged(packet):
            reply = await source(packet)
            if packet["op"] == "generate":
                reply["stats"]["input_tokens"] -= 1
            return reply

        self.backend.exchange = damaged
        with self.assertRaisesRegex(ValueError, "unverified_action"):
            await self.exercise()
        self.assertEqual(len(self.observed), 1)

    async def test_unverified_dependencies_prevent_all_startup(self):
        with (patch.object(replay.pilot_gates, "check", side_effect=ValueError("blocked")) as gate,
              patch.object(replay.qualification_case, "read") as data,
              patch.object(replay.r08_probe, "credentials") as keys,
              patch.object(replay.resident, "resident") as worker,
              self.assertRaisesRegex(ValueError, "blocked")):
            await replay.run()
        gate.assert_called_once_with("K34")
        for action in (data, keys, worker):
            action.assert_not_called()

    @asynccontextmanager
    async def worker(self, watch):
        watch.worker = self.backend
        try:
            yield self.backend
        finally:
            self.backend.withdraw()

    @asynccontextmanager
    async def monitor(self, **kwargs):
        self.assertTrue(kwargs["required"])
        peaks = replay.metrics.ResourcePeaks()
        peaks.samples = 2
        yield peaks

    def local(self, gates):
        self.enterContext(patch.object(replay.qualification_case, "read", return_value=self.control))
        self.enterContext(patch.object(replay.r08_probe, "credentials", return_value=self.contexts))
        self.enterContext(patch.object(replay.metrics, "monitor", self.monitor))
        self.enterContext(patch.object(replay.resident, "resident", self.worker))
        return self.enterContext(patch.object(replay.pilot_gates, "check", side_effect=gates))

    async def test_revocation_during_load_prevents_all_dispatches(self):
        gate = self.local([None, ValueError("withdrawn")])
        with patch.object(replay, "evaluate", AsyncMock()) as run, self.assertRaisesRegex(ValueError, "withdrawn"):
            await replay.run()
        run.assert_not_called()
        self.assertEqual(gate.call_args_list, [call("K34")] * 2)
        self.assertTrue(self.backend.retired)

    async def test_wrapper_checks_gates_and_retirement_without_claiming_mac_effects(self):
        gate = self.local([None] * 3)
        result = await replay.run()
        self.assertEqual(gate.call_args_list, [call("K34")] * 3)
        self.assertFalse(result["paired"] or result["effects_verified"])
        self.assertTrue(result["retired"] and self.backend.retired)
