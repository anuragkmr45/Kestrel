"""K36. Distinct matching requirements for simultaneous, independent synthetic owners."""
import asyncio
from dataclasses import replace
import json
import secrets
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import fixture, gateway, loopback_client, observations, positive_review as review, r08_probe
from tests.windows import probe_chat_stage as stage


class Wave(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.client = r08_probe.credentials()

    def setUp(self):
        self.token, self.runtime = secrets.token_hex(32), uuid4()
        self.service = gateway.Gateway(gateway.ServiceIdentity(self.token), gateway.Synthetic(), waiting=19)
        self.window = observations.Window(self.service, 44)
        self.keys = tuple(str(uuid4()) for _ in range(5))
        self.rows = [review.Receipt(n, ordinal, kind, status, key, self.runtime)
                     for ordinal, kind, status in ((1, "health", "probe"), (2, "analysis", "answered"))
                     for n, key in enumerate(self.keys, 1)]

    async def call(self, address, index, *, execute=False, status=200):
        reply = await loopback_client.exchange(address, self.client, self.token,
                                               fixture.request() if execute else None, key=self.keys[index])
        self.assertEqual((reply.status, reply.echoed), (status, True))
        if execute and status == 200:
            fixture.verify(fixture.request(), reply.body)

    async def complete(self, address):
        async with asyncio.TaskGroup() as probe:
            for i in range(5):
                probe.create_task(self.call(address, i))
        async with asyncio.TaskGroup() as wave:
            for i in reversed(range(5)):
                wave.create_task(self.call(address, i, execute=True))

    def compare(self, rows=None, keys=None):
        return review.compare_wave(self.service, self.keys if keys is None else keys,
                                   self.rows if rows is None else rows, self.runtime)

    async def test_interleaved_calls_can_finish_in_different_orders(self):
        async with self.service.loopback(self.server) as address:
            await self.complete(address)
        result = self.compare()
        self.assertTrue(result["transport_complete"])
        self.assertEqual((result["matched"], result["peak_running"], result["overlaps"]), (5, 1, 0))
        self.assertEqual(stage.controls(self.service, self.keys, self.rows, self.runtime), 21)
        for field in ("queue_ms", "service_ms", "settlement_ms"):
            self.assertEqual(result[field]["n"], 5)
            self.assertNotIn("p95", result[field])
        for private in (*self.keys, self.token, str(self.runtime), "fixture:", "correlation"):
            self.assertNotIn(private, json.dumps(result) + repr(self.rows))
        self.assertTrue(self.compare(self.rows[4::-1] + self.rows[5:])["transport_complete"])
        for change in (self.rows[::-1], self.rows + self.rows[-1:], self.rows[:-1]):
            self.assertFalse(self.compare(change)["transport_complete"])
        self.assertFalse(self.compare(keys=self.keys[::-1])["transport_complete"])
        self.assertEqual(self.compare(self.rows[:-1])["unexpected_arrivals"], 1)
        self.assertEqual(self.compare(self.rows + self.rows[-1:])["duplicates"], 1)
        self.window.rows[-1].settled_ms = None
        lost = self.compare()
        self.assertFalse(lost["covered"] or lost["transport_complete"])
        self.assertIsNone(lost["without_trusted_arrival"])

    async def test_lost_reply_and_unsent_positions_never_become_confirmations(self):
        async with self.service.loopback(self.server) as address:
            await self.call(address, 0)
            await self.call(address, 1)
            await self.call(address, 0, execute=True)
        rows = self.rows[:2] + [replace(self.rows[5], status="unknown"), replace(self.rows[6], status="not_sent")]
        report = self.compare(rows)
        self.assertFalse(report["transport_complete"])
        self.assertTrue(report["covered"])
        self.assertEqual((report["omitted"], report["unresolved"], report["dispatches"]), (3, 1, 1))
        self.assertEqual(report["generation_outcomes"], {"unknown": 1, "not_sent": 1})
        self.assertEqual((report["service_ms"]["n"], report["without_trusted_arrival"]), (1, 0))
        report = self.compare(rows[:-1] + [replace(rows[-1], status="issued")])
        self.assertEqual((report["without_trusted_arrival"], report["unresolved"]), (1, 2))
        self.assertTrue(report["requires_review"])

    async def test_uncertain_after_dispatch_keeps_service_cost(self):
        with patch.object(self.service.backend, "validate", return_value=False):
            async with self.service.loopback(self.server) as address:
                await self.call(address, 0)
                await self.call(address, 0, execute=True, status=503)
        report = self.compare([self.rows[0], replace(self.rows[5], status="unknown")])
        self.assertEqual((report["dispatches"], report["failed_dispatch"], report["unresolved"]), (1, 1, 1))
        self.assertEqual(report["failed_service_ms"]["n"], 1)
        self.assertEqual(report["matched"], 0)
        self.assertFalse(report["transport_complete"])

    async def test_overlap_is_scoped_to_the_affected_turn(self):
        pending, resume = asyncio.Event(), asyncio.Event()
        original = self.service.send

        async def slow(*args):
            if not pending.is_set():
                pending.set()
                await resume.wait()
            await original(*args)

        async with asyncio.timeout(6), self.service.loopback(self.server) as address:
            with patch.object(self.service, "send", slow):
                async with asyncio.TaskGroup() as calls:
                    calls.create_task(self.call(address, 0))
                    await pending.wait()
                    try:
                        for i in range(1, 5):
                            await self.call(address, i)
                            await self.call(address, i, execute=True)
                        await self.call(address, 0, execute=True)
                    finally:
                        resume.set()
        report = self.compare()
        self.assertTrue(report["covered"])
        self.assertEqual((report["overlaps"], report["matched"], report["dispatches"]), (1, 4, 5))
        self.assertFalse(report["transport_complete"])

    async def test_roster_and_stage_limits_are_strict(self):
        for invalid in ([], (), self.keys[:3], (self.keys[0],) * 5, self.keys * 5, ("bad",)):
            with self.assertRaises(ValueError):
                self.compare(keys=invalid)
        for rows in (tuple(self.rows), self.rows * 4, [object()], [replace(self.rows[0], position=6)],
                     [replace(self.rows[0], transport=True)]):
            with self.assertRaises(ValueError):
                self.compare(rows)
        with self.assertRaises(ValueError):
            await stage.wave(self.service.backend, None, None, 1, self.runtime, None)

    async def test_sustained_batches_cannot_reuse_or_reorder_complete_pairs(self):
        first = self.keys
        async with self.service.loopback(self.server) as address:
            await self.complete(address)
            self.keys = tuple(str(uuid4()) for _ in first)
            await self.complete(address)
        keys = first + self.keys

        def ledger(roster):
            return [review.Receipt(i % 5 + 1, ordinal, kind, status, key, self.runtime)
                    for ordinal, kind, status in ((1, "health", "probe"), (2, "analysis", "answered"))
                    for i, key in enumerate(roster)]

        rows = ledger(keys)
        report = stage.series_report(self.service, keys, rows, self.runtime, 5)
        self.assertEqual((report["matched"], report["arrivals"], report["peak_running"]), (10, 20, 1))
        self.assertTrue(all(k not in json.dumps(report) for k in keys))
        for swapped in (keys[5:] + keys[:5], first + first):
            with self.assertRaises(ValueError):
                stage.series_report(self.service, swapped, ledger(swapped), self.runtime, 5)
        for field in (dict(runtime_id=uuid4()), dict(position=2), dict(status="unknown"), dict(transport=3)):
            with self.assertRaises(ValueError):
                stage.series_report(self.service, keys, rows[:-1] + [replace(rows[-1], **field)], self.runtime, 5)
        for count in (0, 1, 2, 10, 15, True):
            with self.assertRaises(ValueError):
                stage.series_report(self.service, keys, rows, self.runtime, count)
        self.window.rows[9].last_arrival = 11
        with self.assertRaisesRegex(ValueError, "series_receipt"):
            stage.series_report(self.service, keys, rows, self.runtime, 5)
