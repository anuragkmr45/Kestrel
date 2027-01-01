"""Compare the K25 transport boundary under disposable, fully authenticated loopback TLS."""
import asyncio
from dataclasses import replace
import json
import secrets
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from deploy.windows import (admission, fixture, gateway, loopback_client, observations, positive_review as review,
                            r08_probe)
from tests.windows import probe_positive


class PositiveReceipts(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = r08_probe.credentials()

    def setUp(self):
        self.token = secrets.token_hex(32)
        self.runtime = uuid4()
        self.service = gateway.Gateway(gateway.ServiceIdentity(self.token), gateway.Synthetic())
        self.events = observations.Window(self.service, 60)
        self.server, self.client = self.contexts
        self.rows = []

    async def call(self, address, key, body=None):
        return await loopback_client.exchange(address, self.client, self.token, body, key=key)

    async def attempt(self, address, position, *, key=None, status="answered", code=200):
        key = key or str(uuid4())
        probe = await self.call(address, key)
        self.assertTrue(probe.status == 200 and probe.echoed)
        self.rows.append(review.Receipt(position, 1, "health", "probe", key, self.runtime))
        if status != "not_sent":
            reply = await self.call(address, key, fixture.request())
            self.assertTrue(reply.status == code and reply.echoed)
        self.rows.append(review.Receipt(position, 2, "analysis", status, key, self.runtime))

    def report(self):
        return review.compare(self.service, self.rows, self.runtime)

    async def test_full_session_and_mutations_never_export_private_identifiers(self):
        async with self.service.loopback(self.server) as address:
            for position in range(1, 11):
                await self.attempt(address, position)
        report = self.report()
        self.assertTrue(report["transport_complete"])
        self.assertEqual((report["probes"], report["answered"], report["omitted"]), (10, 10, 0))
        self.assertEqual((report["unmatched_arrivals"], report["without_trusted_arrival"]), (0, 0))
        self.assertEqual(report["service_ms"]["n"], 10)
        self.assertNotIn("p95", report["service_ms"])
        self.assertEqual(probe_positive.controls(self.service, self.rows, self.runtime), 170)
        for value in (self.token, str(self.runtime), "fixture:", "correlation", *(r.key for r in self.rows)):
            self.assertNotIn(value, json.dumps(report) + repr(self.rows))
        self.events.rows[3].service_ms = None
        bad = self.report()
        self.assertFalse(bad["transport_complete"])
        self.assertFalse(bad["gateway_covered"])
        self.assertIsNone(bad["without_trusted_arrival"])

    async def test_serial_dependent_turns_cannot_overlap_a_pending_health_reply(self):
        queued, release = asyncio.Event(), asyncio.Event()
        original = self.service.send

        async def delayed(*args):
            if not queued.is_set():
                queued.set()
                await release.wait()
            return await original(*args)

        key = str(uuid4())
        async with asyncio.timeout(6), self.service.loopback(self.server) as address:
            with patch.object(self.service, "send", delayed):
                async with asyncio.TaskGroup() as jobs:
                    probe = jobs.create_task(self.call(address, key))
                    await queued.wait()
                    try:
                        reply = await self.call(address, key, fixture.request())
                    finally:
                        release.set()
            self.assertEqual((probe.result().status, reply.status), (200, 200))
            self.rows.extend([review.Receipt(1, 1, "health", "probe", key, self.runtime),
                              review.Receipt(1, 2, "analysis", "answered", key, self.runtime)])
            for position in range(2, 11):
                await self.attempt(address, position)
        result = self.report()
        self.assertTrue(result["gateway_covered"])
        self.assertEqual((result["dispatches"], result["answered"]), (10, 10))
        self.assertFalse(result["transport_complete"])
        self.assertEqual(result["transport_prefix"], 0)

    async def test_lost_second_reply_retains_cost_and_unattempted_positions(self):
        async with self.service.loopback(self.server) as address:
            await self.attempt(address, 1)
            # Successful local send never makes the caller's uncertain receipt successful.
            await self.attempt(address, 2, status="unknown")
        value = self.report()
        self.assertEqual((value["transport_prefix"], value["unresolved"], value["omitted"]), (1, 1, 8))
        self.assertEqual(value["generation_outcomes"], {"answered": 1, "unknown": 1})
        self.assertEqual(value["answered"], 1)
        self.assertEqual(value["service_ms"]["n"], 2)
        self.assertTrue(value["requires_review"])
        self.assertEqual(value["without_trusted_arrival"], 0)

    async def test_interrupted_first_position_needs_both_records_and_settled_work(self):
        class Interrupted(r08_probe.Controlled):
            def prepare(self, payload):
                work = super().prepare(payload)

                async def run():
                    try:
                        return await work()
                    except asyncio.CancelledError:
                        raise admission.Uncertain("lost_worker") from None

                return run

        backend = self.service.backend = Interrupted()
        key = str(uuid4())
        probe = review.Receipt(1, 1, "health", "probe", key, self.runtime)
        generation = review.Receipt(1, 2, "analysis", "unknown", key, self.runtime)

        def report(*rows):
            return probe_positive.interrupted_report(self.service, list(rows), self.runtime)

        with self.assertRaisesRegex(admission.Uncertain, "unconfirmed_shutdown"):
            async with asyncio.timeout(6), self.service.loopback(self.server) as address:
                self.assertEqual((await self.call(address, key)).status, 200)
                request = asyncio.create_task(self.call(address, key, fixture.request()))
                try:
                    await backend.admitted.wait()
                    with self.assertRaisesRegex(ValueError, "unsettled"):
                        report(probe, generation)
                finally:
                    request.cancel()
                    await asyncio.gather(request, return_exceptions=True)
                self.assertTrue(request.cancelled())
                while self.service.gate.active or self.service.connections:
                    await asyncio.sleep(0.01)
        self.assertEqual((backend.interrupted, backend.finished), (1, 1))
        result = report(probe, generation)
        self.assertEqual((result["unresolved"], result["omitted"], result["answered"]), (1, 9, 0))
        self.assertIsNone(result["p95_client_ms"])
        self.assertTrue(result["requires_review"])
        self.assertNotIn(key, json.dumps(result))
        for rows in ((probe,), (generation,), (generation, probe), (probe, generation, generation),
                     (probe, replace(generation, status="answered")), (probe, replace(generation, status="issued")),
                     (probe, replace(generation, key=str(uuid4()))), (probe, replace(generation, transport=3)),
                     (probe, replace(generation, runtime_id=uuid4())), (probe, replace(generation, position=2))):
            with self.assertRaises(ValueError):
                report(*rows)
        self.assertEqual(self.service.gate.dispatched, 1)

    async def test_missing_caller_reply_alone_does_not_prove_worker_interruption(self):
        async with self.service.loopback(self.server) as address:
            await self.attempt(address, 1, status="unknown")
        with self.assertRaisesRegex(ValueError, "interrupted_sequence"):
            probe_positive.interrupted_report(self.service, self.rows, self.runtime)

    async def test_omitted_dispatch_is_never_a_zero_sample(self):
        async with self.service.loopback(self.server) as address:
            await self.attempt(address, 1, status="not_sent")
        result = self.report()
        self.assertTrue(result["requires_review"])
        self.assertEqual(result["service_ms"], {"n": 0})
        self.assertEqual((result["transport_prefix"], result["without_trusted_arrival"], result["dispatches"]),
                         (0, 1, 0))
        self.assertEqual((result["probes"], result["generation_records"], result["omitted"]), (1, 1, 9))

    async def test_withheld_answer_preserves_failed_service_and_local_settlement(self):
        self.service.backend.validate = lambda *_: None
        async with self.service.loopback(self.server) as address:
            await self.attempt(address, 1, code=503, status="rejected")
        result = self.report()
        self.assertFalse(result["transport_complete"])
        self.assertEqual(result["failed_dispatch"], 1)
        for series in ("queue_ms", "service_ms", "settlement_ms", "failed_service_ms"):
            self.assertEqual(result[series]["n"], 1)
        self.assertEqual(result["generation_outcomes"], {"rejected": 1})

    async def test_a_caller_cannot_hide_an_extra_arrival_or_claim_a_different_runtime(self):
        async with self.service.loopback(self.server) as address:
            await self.attempt(address, 1)
            await self.attempt(address, 2)
        self.assertEqual(self.report()["transport_prefix"], 2)
        self.rows[3] = replace(self.rows[3], runtime_id=uuid4())
        self.assertFalse(self.report()["active_runtime"])
        self.assertEqual(self.report()["transport_prefix"], 1)
        del self.rows[-2:]
        self.assertEqual(self.report()["unmatched_arrivals"], 1)
        self.assertEqual(self.report()["dispatches"], 2)

    async def test_trusted_correlation_reuse_does_not_credit_a_second_turn(self):
        key = str(uuid4())
        async with self.service.loopback(self.server) as address:
            await self.attempt(address, 1, key=key)
            await self.attempt(address, 2, key=key)
        self.assertEqual(self.report()["transport_prefix"], 1)
        self.rows[2:] = [replace(row, position=1) for row in self.rows[2:]]
        self.assertEqual(self.report()["duplicate_generations"], 1)
        self.assertEqual(self.report()["dispatches"], 2)

    async def test_wrong_key_never_adds_a_trusted_sample(self):
        key = str(uuid4())
        async with self.service.loopback(self.server) as address:
            denied = await loopback_client.exchange(address, self.client, secrets.token_hex(32),
                                                     fixture.request(), key=key)
            self.assertEqual(denied.status, 401)
            await self.attempt(address, 1, key=key)
        result = self.report()
        self.assertEqual((result["untrusted"], result["dispatches"], result["transport_prefix"]), (1, 1, 0))
        self.assertTrue(result["requires_review"])

    def test_invalid_local_evidence_is_not_serialized(self):
        row = review.Receipt(1, 1, "health", "probe", str(uuid4()), self.runtime)
        for changes in (dict(position=True), dict(position=11), dict(transport=0), dict(transport=7),
                        dict(transport=True), dict(runtime_id=UUID(int=0)), dict(key="wrong"),
                        dict(call_kind="repair"), dict(status="unknown"), dict(status="bad")):
            self.rows = [replace(row, **changes)]
            with self.assertRaises(ValueError):
                self.report()
        self.rows = [row] * 61
        with self.assertRaises(ValueError):
            self.report()
