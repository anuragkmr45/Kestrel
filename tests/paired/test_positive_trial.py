"""Real worker, database and private loopback, with synthetic model responses."""

import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from time import monotonic
from unittest import IsolatedAsyncioTestCase
from uuid import uuid4

from apps.mock_runtime import proposal
from checks.ordered import TrialGrant
from checks.paired_application import application
from checks.positive_trial import compare
from src.kestrel.adapters.inference.analysis import BASELINE, Runtime
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.adapters.inference.projection import LIVE_HEALTH
from src.kestrel.http.contract import decode, encode
from src.kestrel.worker.idle import IdleHistory
from tests.contract.test_projection import completion
from tests.integration import test_private_inference


async def reply(peer, reader, writer):
    lines = (await reader.readuntil(b"\r\n\r\n")).decode("ascii").split("\r\n")
    headers = {k.lower(): v for k, v in (s.split(": ", 1) for s in lines[1:] if s)}
    raw = await reader.readexactly(int(headers.get("content-length", "0")))
    peer.assertEqual(writer.get_extra_info("peercert")["subjectAltName"], (("DNS", "worker.test"),))
    peer.assertTrue(secrets.compare_digest(peer.active.authorization(), headers["authorization"]))
    key = headers["x-correlation-id"]
    peer.calls.append((lines[0], key))
    if lines[0] == "GET /health HTTP/1.1":
        body = encode(LIVE_HEALTH)
    else:
        peer.assertEqual(lines[0], "POST /v1/chat/completions HTTP/1.1")
        peer.assertEqual(peer.calls[-2], ("GET /health HTTP/1.1", key))
        peer.admitted += 1
        if peer.fault == "lost":
            return
        message = completion()
        decision = proposal(decode(raw))
        if peer.fault == "invalid":
            decision["action"] = "invalid"
        message["choices"][0]["message"]["content"] = encode(decision).decode()
        body = encode(message)
    writer.write(
        f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\nX-Correlation-ID: {key}\r\nContent-Length: {len(body)}\r\n\r\n".encode()
        + body
    )
    await writer.drain()


class Comparison(IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        class Session(test_private_inference.Loopback):
            pass

        Session.reply = reply
        Session.setUpClass()
        cls.peer_type = Session
        cls.addClassCleanup(Session.doClassCleanups)

    async def run_family(self, fault=None):
        app = await self.enterAsyncContext(application())
        peer = self.peer_type()
        await peer.asyncSetUp()
        self.addAsyncCleanup(peer.asyncTearDown)
        peer.fault = fault
        runtime = Runtime(*BASELINE, datetime.now(UTC) + timedelta(seconds=270), run_id=uuid4())
        grant = TrialGrant(peer.endpoint, runtime, lambda: True)

        def identity():
            return peer.current

        delivery, report = await compare(app, grant, identity, cutoff=monotonic() + 220)
        baseline = report["deterministic"]
        self.assertEqual(baseline["stage"], "complete", baseline)
        self.assertEqual((baseline["exact"], baseline["source_facts"], baseline["probes"]), (10, 70, 0))
        model = report["model"]
        self.assertFalse(model["qualified"])
        self.assertEqual(len(peer.calls), len(delivery.receipts), model)
        self.assertEqual(peer.admitted, model["generation_records"])
        self.assertEqual(len({key for _, key in peer.calls}), peer.admitted)
        self.assertGreater(peer.admitted, 0, model)
        with self.assertRaises(Unavailable):
            await compare(app, grant, identity, cutoff=monotonic() + 220)
        self.assertEqual(len(peer.calls), len(delivery.receipts))
        if delivery.matched:
            # The terminal hint falls outside the measured family. Empty the
            # ordinary idle queue for the next case in this shared test cluster.
            await asyncio.to_thread(IdleHistory(app.worker.jobs, app.worker.warehouse).once)
        return delivery, model

    async def test_ordered_completion_needs_peer_and_no_reuse(self):
        delivery, model = await self.run_family()
        self.assertTrue(delivery.matched, model)
        self.assertEqual((model["exact"], model["fields"], model["source_facts"]), (10, [90, 90], 70))
        self.assertEqual(
            (model["answered"], model["generation_records"], model["unsettled"]), (10, 10, 0)
        )
        self.assertEqual(len(model["samples"]), 10)
        self.assertEqual(model["p95_client_us"], max(s["client_us"] for s in model["samples"]))
        self.assertEqual(decode(delivery.packet())["result"], "compared_pending")

    async def test_unresolved_stops_before_next_position(self):
        delivery, model = await self.run_family("lost")
        self.assertFalse(delivery.matched)
        self.assertEqual((model["missing"], model["held_effects"], model["unsettled"]), (9, 0, 1))
        self.assertEqual(model["omitted_generations"], 9)
        self.assertGreater(model["held_client_us"], 0)
        self.assertEqual(delivery.receipts[-1].status, "unknown")
        self.assertEqual(decode(delivery.packet())["result"], "held_reconcile")

    async def test_invalid_never_repairs(self):
        delivery, model = await self.run_family("invalid")
        self.assertFalse(delivery.matched)
        self.assertEqual((model["missing"], model["held_effects"], model["answered"]), (9, 0, 0))
        self.assertEqual([r.status for r in delivery.receipts], ["probe", "invalid"])
