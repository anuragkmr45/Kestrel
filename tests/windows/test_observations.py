"""K33. Use only disposable authenticated loopback peers and in-memory event records."""
import asyncio
import json
import secrets
import unittest
from uuid import uuid4

from deploy.windows import admission, fixture, gateway, loopback_client, observations, r08_probe, trace
from tests.windows import probe_observations


class WindowsObservations(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = r08_probe.credentials()

    def setUp(self):
        self.token = secrets.token_hex(32)
        self.key = str(uuid4())
        self.server, self.tls = self.contexts
        self.service = gateway.Gateway(gateway.ServiceIdentity(self.token), gateway.Synthetic())

    async def call(self, address, data=None, *, ready=False):
        return await loopback_client.exchange(address, self.tls, self.token, data, ready=ready, key=self.key)

    async def test_two_turns_and_untrusted_correlation_across_late_cleanup(self):
        result = await probe_observations.observe(self.contexts)
        report = result["observations"]
        self.assertEqual((report["seen"], report["trusted"], report["turns"]), (7, 6, 2))
        self.assertEqual(report["terminal"], 7)
        self.assertEqual(report["dropped"], 0)
        self.assertTrue(report["covered"])
        self.assertEqual(result["visible_generations"], 0)

    async def test_order_by_arrival_preserves_distinct_attempts_on_one_trusted_turn(self):
        held = r08_probe.Controlled()
        self.service.backend = held
        window = observations.Window(self.service, 3)
        async with asyncio.timeout(3), self.service.loopback(self.server) as address:
            first = asyncio.create_task(self.call(address, fixture.request()))
            try:
                await held.admitted.wait()
                self.assertEqual((await self.call(address, ready=True)).status, 503)
                self.assertEqual((await self.call(address, fixture.request())).status, 429)
                self.assertFalse(window.report(self.service)["covered"])
            finally:
                held.release.set()
            self.assertEqual((await first).status, 200)
        order = [("execute", "ok"), ("ready", "unavailable"), ("execute", "capacity")]
        self.assertTrue(window.matches({self.key: order}))
        self.assertFalse(window.matches({self.key: order[1:] + order[:1]}))
        self.assertFalse(window.matches({str(uuid4()): order}))
        self.assertFalse(window.matches({self.key: order}, unattributed=True))
        report = window.report(self.service)
        self.assertTrue(report["covered"])
        self.assertEqual((report["queue_ms"]["n"], report["service_ms"]["n"]), (1, 1))
        self.assertEqual(report["refused_before_queue"], 1)
        for marker in (self.key, self.token, "fixture:", "correlation", "prompt", "content", "authorization"):
            self.assertNotIn(marker, json.dumps(report) + repr(window.rows))

    async def test_lost_client_reply_cannot_be_reconstructed_from_server_success(self):
        service = r08_probe.FaultStub(gateway.ServiceIdentity(self.token), gateway.Synthetic())
        service.fault = "wrong"
        window = observations.Window(service, 1)
        async with service.loopback(self.server) as address:
            with self.assertRaisesRegex(loopback_client.Discard, "correlation"):
                await self.call(address, fixture.request())
        self.assertTrue(window.report(service)["covered"])
        self.assertTrue(window.matches({self.key: [("execute", "ok")]}))
        self.assertFalse(window.matches({self.key: [("execute", "unknown")]}))
        self.assertEqual(service.gate.dispatched, 1)

    async def test_overflow_does_not_break_service_or_hide_loss(self):
        for cap in (0, True, 4097, 1.5):
            with self.assertRaisesRegex(ValueError, "observation_window"):
                observations.Window(self.service, cap)
        window = observations.Window(self.service, 1)
        with self.assertRaises(ValueError):
            observations.Window(self.service, 1)
        async with self.service.loopback(self.server) as address:
            for _ in range(2):
                self.assertEqual((await self.call(address)).status, 200)
        report = window.report(self.service)
        self.assertEqual((report["seen"], report["terminal"], report["dropped"]), (2, 1, 1))
        self.assertFalse(report["covered"])
        self.assertFalse(window.matches({self.key: [("health", "ok")]}))

    async def test_span_or_timing_substitution_and_invalid_ordinal_hold_coverage(self):
        window = observations.Window(self.service, 2)
        async with self.service.loopback(self.server) as address:
            self.assertEqual((await self.call(address, fixture.request())).status, 200)
            self.assertEqual((await self.call(address)).status, 200)
        self.assertTrue(window.report(self.service)["covered"])
        row = window.rows[0]
        for field, change in (("arrival", 2), ("arrival", True), ("last_arrival", None),
                              ("last_arrival", False), ("last_arrival", 0), ("last_arrival", 3),
                              ("settled_ms", None), ("turn", str(uuid4())),
                              ("wait_ms", None), ("wait_ms", row.wait_ms + 1),
                              ("service_ms", None), ("service_ms", row.service_ms + 1),
                              ("span", window.rows[1].span)):
            original = getattr(row, field)
            setattr(row, field, change)
            self.assertFalse(window.report(self.service)["covered"])
            setattr(row, field, original)
        self.service.traces = trace.Collector(1)
        self.service.traces.emit(row.span)
        self.service.traces.emit(row.span)
        self.assertFalse(window.report(self.service)["covered"])

    async def test_unconfirmed_backend_exit_is_distinct_from_incomplete_observation(self):
        class Gone(gateway.Synthetic):
            def prepare(self, payload):
                async def lost():
                    raise RuntimeError("synthetic failure")
                return lost

        self.service.backend = Gone()
        window = observations.Window(self.service, 1)
        with self.assertRaises(admission.Uncertain):
            async with self.service.loopback(self.server) as address:
                answer = await self.call(address, fixture.request())
                self.assertEqual(answer.status, 503)
        result = window.report(self.service)
        self.assertTrue(result["covered"] and result["local_idle"] and result["reconciliation_required"])
        self.assertEqual((result["failed_dispatch"], result["failed_wait"]), (1, 0))
        self.assertNotIn("synthetic failure", json.dumps(result))
