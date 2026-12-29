"""R08 and K34 local reply checks. No external reviewer, model inference or tool effects."""
import asyncio
import secrets
import unittest
from unittest.mock import patch

from deploy.windows import admission, fixture, gateway, loopback_client, observations, proposal, r08_probe
from tests.windows.test_model_service import Simulated
from tests.windows.test_period_cases import control


class Review(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.tls = r08_probe.credentials()

    def setUp(self):
        self.token = secrets.token_hex(32)
        self.backend = gateway.Synthetic()
        self.service = gateway.Gateway(gateway.ServiceIdentity(self.token), self.backend)
        self.events = observations.Window(self.service, 24)
        self.packet = fixture.request()

    async def send(self, address, expected):
        reply = await loopback_client.exchange(address, self.tls, self.token, self.packet)
        self.assertEqual(reply.status, expected)
        self.assertTrue(reply.echoed)
        if expected == 200:
            self.assertEqual(fixture.verify(self.packet, reply.body), fixture.FIXTURES["fixture:t4"])
        else:
            self.assertEqual(fixture.decode(reply.body), {"error": "unavailable"})

    async def test_missing_required_review_holds_only_its_action(self):
        async with self.service.loopback(self.server) as target:
            await self.send(target, 200)
            for decision in (False, None, 1, "approved", {}, RuntimeError("internal_review_error")):
                with self.subTest(decision=type(decision).__name__):
                    with patch.object(self.backend, "validate", side_effect=[decision]) as review:
                        await self.send(target, 503)
                        review.assert_called_once()
            await self.send(target, 200)
        report = self.events.report(self.service)
        self.assertTrue(report["covered"])
        self.assertEqual(report["outcomes"], {"ok": 2, "unavailable": 6})
        self.assertEqual((self.service.gate.dispatched, self.service.gate.finished), (8, 8))
        self.assertNotIn(b"internal_review_error", self.service.traces.encode())

    async def test_changed_request_never_grants_a_different_action(self):
        sent = []

        def prepare(payload):
            async def operation():
                sent.append(True)
                payload["messages"][0]["content"] = "fixture:t5"
                return fixture.complete(payload)
            return operation

        async with self.service.loopback(self.server) as target:
            with patch.object(self.backend, "prepare", prepare):
                await self.send(target, 503)
            await self.send(target, 200)
        self.assertEqual(sent, [True])

    async def test_change_after_preparation_stops_before_worker_invocation(self):
        sent = []

        def prepare(payload):
            payload["temperature"] = False  # Equal to zero under ordinary Python equality.

            async def operation():
                sent.append(True)
                return fixture.complete(self.packet)

            return operation

        async with self.service.loopback(self.server) as target:
            with patch.object(self.backend, "prepare", prepare):
                await self.send(target, 503)
        self.assertEqual(sent, [])

    async def test_validator_cannot_rewrite_a_decision_or_its_input(self):
        checked = self.backend.validate

        def alter(payload, result):
            checked(payload, result)
            result["choices"][0]["message"]["content"] = "unreviewed"
            return True

        def alter_input(payload, result):
            checked(payload, result)
            payload["messages"].clear()
            return True

        async with self.service.loopback(self.server) as target:
            for callback in (alter, alter_input):
                with patch.object(self.backend, "validate", callback):
                    await self.send(target, 503)
            await self.send(target, 200)

    async def test_deferred_mutation_cannot_replace_the_validated_reply(self):
        checked = self.backend.validate
        altered = asyncio.Event()

        def late(payload, result):
            def replace():
                result.clear()
                altered.set()
            asyncio.get_running_loop().call_soon(replace)
            return checked(payload, result)

        async with self.service.loopback(self.server) as target:
            with patch.object(self.backend, "validate", late):
                await self.send(target, 200)
        self.assertTrue(altered.is_set())

    async def test_nested_validator_outage_cannot_produce_a_success_or_valid_stats(self):
        with patch.object(fixture, "verify", return_value=None):
            async with self.service.loopback(self.server) as target:
                await self.send(target, 503)
        simulated = Simulated()
        await simulated.backend.start()
        with patch.object(proposal, "verify", return_value=None):
            with self.assertRaises(admission.Uncertain):
                await simulated.backend.prepare(control())()
        self.assertTrue(simulated.backend.retired)
        self.assertFalse(simulated.backend.stats)
        self.assertEqual(simulated.calls, ["start", "generate"])

    async def test_different_or_mutating_nested_verdict_cannot_credit_worker_stats(self):
        original = proposal.verify

        def changed(packet, reply):
            result = original(packet, reply)
            if drift == "envelope":
                reply["choices"][0]["index"] = False
                return result
            if drift == "argument":
                packet["temperature"] = False
                return result
            return dict(result, metric="e2")

        for drift in ("envelope", "argument", "decision"):
            simulated = Simulated()
            await simulated.backend.start()
            with patch.object(proposal, "verify", side_effect=changed), self.assertRaises(admission.Uncertain):
                await simulated.backend.prepare(control())()
            self.assertTrue(simulated.backend.retired)
            self.assertFalse(simulated.backend.stats)
            self.assertEqual(simulated.calls, ["start", "generate"])

    async def test_scheduled_nested_change_does_not_own_the_approved_frame(self):
        original = proposal.verify
        changed = asyncio.Event()

        def deferred(packet, response):
            def alter():
                packet.clear()
                response.clear()
                changed.set()
            decision = original(packet, response)
            asyncio.get_running_loop().call_soon(alter)
            return decision

        simulated = Simulated()
        await simulated.backend.start()
        packet = control()
        with patch.object(proposal, "verify", side_effect=deferred):
            reply = await simulated.backend.prepare(packet)()
            await asyncio.wait_for(changed.wait(), 1)
        self.assertEqual(proposal.verify(packet, reply)["action"], "analysis")
        self.assertEqual(packet, control())
        self.assertEqual(len(simulated.backend.stats), 1)

    async def test_valid_model_shape_still_needs_final_host_review(self):
        simulated = Simulated()
        pipe = simulated.backend
        await pipe.start()
        gate = gateway.Gateway(gateway.ServiceIdentity(self.token), pipe)
        calls = []
        checked = pipe.validate

        def decide(packet, result):
            calls.append(checked(packet, result))
            return None if len(calls) == 2 else True

        async with gate.loopback(self.server) as target:
            with patch.object(pipe, "validate", decide):
                held = await loopback_client.exchange(target, self.tls, self.token, control())
                self.assertEqual(held.status, 503)
                self.assertEqual(fixture.decode(held.body), {"error": "unavailable"})
                self.assertTrue(held.echoed and gate.gate.ready)
                self.assertEqual(simulated.calls, ["start", "generate"])
                fresh = await loopback_client.exchange(target, self.tls, self.token, control())
                self.assertEqual(fresh.status, 200)
                self.assertTrue(fresh.echoed)
        self.assertEqual((gate.responses, gate.gate.dispatched, gate.gate.finished), (1, 2, 2))
        self.assertEqual(calls, [True] * 4)
