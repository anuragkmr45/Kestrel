"""R09 operator tests. Real local mutual TLS, synthetic authorization and simulated engine."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from deploy.windows import delayed_history as history, fixture, proposal
from tests.windows.test_model_service import Simulated
from tests.windows.test_period_cases import control


class Delay(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = history.r08_probe.credentials()

    async def asyncSetUp(self):
        self.seed = control()
        self.worker = Simulated()
        self.backend = self.worker.backend
        self.observed = []
        source = self.backend.exchange

        async def observe(packet):
            reply = await source(packet)
            if packet["op"] == "generate":
                reply["stats"]["input_tokens"] = history.CASES[len(self.observed)][2]
                self.observed.append(proposal.servable(packet["payload"]))
            return reply

        self.backend.exchange = observe
        await self.backend.start()

    async def exercise(self):
        return await history.evaluate(self.backend, history.metrics.ResourcePeaks(), self.contexts, self.seed)

    async def test_delay_keeps_authorized_parent_and_fresh_request_only(self):
        previous = fixture.encode(self.seed)
        result = await self.exercise()
        self.assertEqual((result["dispatches"], result["deliveries"], result["stale_held"]), (5, 2, 3))
        self.assertEqual(result["inputs"], [400, 400, 470, 470, 389])
        self.assertEqual(result["secondary_branch_held"], 2)
        self.assertEqual(result["invalid_before_admission"], 2)
        self.assertEqual(result["protected_mismatches"], 0)
        self.assertFalse(result["paired"] or result["persisted_state"])
        self.assertEqual(result["engine"]["validated"], 5)
        self.assertEqual(self.worker.calls.count("generate"), 5)
        for current in self.observed:
            self.assertEqual(current, dict(proposal.servable(self.seed), summary=current["summary"]))
        self.assertEqual([len(proposal.summary(row["summary"])) for row in self.observed], [1, 1, 8, 8, 0])
        self.assertEqual(fixture.encode(self.seed), previous)
        for forbidden in ("messages", "aliases", "authorization_header", "e8", "correlation", "request"):
            self.assertNotIn(forbidden, str(result))

    async def test_every_version_fence_and_expiry_rejects_old_delivery(self):
        review = history.Delivery(self.backend)
        original = history.Ticket(1, 1)
        review.expect(self.seed, original)
        self.assertTrue(review.live(original))
        for name in ("version", "principal", "lease", "branch", "snapshot", "scope", "epoch"):
            self.assertFalse(review.live(replace(original, **{name: 2})))
            with self.assertRaises(ValueError):
                replace(original, **{name: True})
        self.assertFalse(review.live(replace(original, current=False)))
        with patch.object(history, "monotonic_ns", return_value=original.deadline_ns):
            self.assertFalse(review.live(original))
            with self.assertRaises(ValueError):
                review.prepare(self.seed)
        self.assertNotIn("generate", self.worker.calls)

    async def test_changed_period_never_counts_as_a_withdrawal(self):
        self.worker.changes["period"] = {"start": "2025-01-01", "end_exclusive": "2026-01-01"}
        with self.assertRaisesRegex(ValueError, "premature_result"):
            await self.exercise()
        self.assertEqual(self.worker.calls.count("generate"), 1)

    async def test_stale_delivery_must_actually_be_denied(self):
        with (patch.object(history.Delivery, "change", return_value=None),
              self.assertRaisesRegex(ValueError, "delivery")):
            await self.exercise()
        self.assertEqual(self.worker.calls.count("generate"), 2)

    async def test_gate_blocks_before_accessing_any_credentials_or_worker(self):
        with (patch.object(history.pilot_gates, "check", side_effect=ValueError("hold")) as gate,
              patch.object(history.r08_probe, "credentials") as tls,
              patch.object(history.resident, "resident") as worker,
              self.assertRaisesRegex(ValueError, "hold")):
            await history.run()
        gate.assert_called_once_with("R09")
        tls.assert_not_called()
        worker.assert_not_called()
