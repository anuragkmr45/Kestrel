"""MAC-K21-003. Check both sides of an ordered loopback exchange with real PG17 receipts."""

import asyncio
import json
import re
import secrets
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

from checks.paired_model import match_delivery
from src.kestrel.adapters.inference.analysis import AnalysisClient
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.domain.proposal import BYTE_FIXTURE
from src.kestrel.telemetry import Tracer
from src.kestrel.worker.attempts import Attempts
from tests.integration.test_private_inference import credential
from tests.paired.ordered import OrderedClient, uuid4_text
from tests.paired.test_graph_tls import GraphPeerCase, Peer


class OrderedPeer(Peer):
    arrived = 0

    async def reply(self, reader, writer):
        leaf = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
        self.arrived += 1
        if self.arrived > 1:
            self.assertTrue(secrets.compare_digest(leaf, self.leaf))
            self.assertTrue(self.drained)
            return await super().reply(reader, writer)
        self.leaf = leaf
        self.drained = False
        head = (await reader.readuntil(b"\r\n\r\n")).decode("ascii").split("\r\n")
        headers = {k.lower(): v for k, v in (s.split(": ", 1) for s in head[1:] if s)}
        self.assertEqual(head[0], "GET /health HTTP/1.1")
        self.assertEqual(headers.get("content-length", "0"), "0")
        self.assertEqual(writer.get_extra_info("peercert")["subjectAltName"], (("DNS", "worker.test"),))
        self.assertTrue(re.fullmatch(r"Bearer [a-f0-9]{64}", headers["authorization"]) is not None)
        self.assertFalse(secrets.compare_digest(self.active.authorization(), headers["authorization"]))
        sent = headers["x-correlation-id"]
        self.assertTrue(uuid4_text(sent) and sent != str(self.authorized))
        cid = sent if self.fault == "denial_echo" else str(uuid4())
        if self.fault == "denial_turn":
            cid = str(self.authorized)
        body = b'{"error":"unauthenticated"}'
        code = "200 OK" if self.fault == "accepted" else "401 Unauthorized"
        header = (
            f"HTTP/1.1 {code}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n"
            f"X-Correlation-ID: {cid}\r\nCache-Control: private, no-store\r\n"
            "WWW-Authenticate: Bearer\r\nConnection: close\r\n\r\n"
        ).encode()
        if self.fault == "partial_denial":
            body = body[:-1]
        if self.fault == "slow_denial":
            writer.write(header + body[:-1])
            await writer.drain()
            self.entered.set()
            await self.release.wait()
            header, body = b"", body[-1:]
        writer.write(header + body)
        await writer.drain()
        self.drained = True


class OrderedGraph(GraphPeerCase):
    peer_type = OrderedPeer

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.addAsyncCleanup(self.close_unused_turn)
        self.correlation = self.scalar(
            "SELECT correlation_id FROM kestrel.turns WHERE turn_id=%s", self.turn
        )
        self.peer.authorized = self.correlation
        self.channel = self.local_client()
        self.route = replace(
            self.route, factory=lambda: AnalysisClient(self.channel, lambda: self.runtime, BYTE_FIXTURE)
        )
        self.worker.model = self.route

    async def close_unused_turn(self):
        # A challenge failure precedes any worker claim. Never leave that
        # queued ticket for the next independent scenario on this test DB.
        if (await self.status())["status"] == "queued":
            await self.cancel(self.ticket)

    def local_client(self, endpoint=None):
        return OrderedClient(
            endpoint or self.peer.endpoint,
            lambda: self.peer.current,
            self.correlation,
            tracer=Tracer(self.peer.trace.append),
        )

    async def test_drained_denial_then_health_then_frozen_projection(self):
        self.peer.fault = "slow_denial"
        task = asyncio.create_task(self.channel.challenge())
        await asyncio.wait_for(self.peer.entered.wait(), 2)
        self.assertFalse(task.done())
        self.assertEqual(self.peer.arrived, 1)
        self.peer.release.set()
        await task
        self.assertEqual((self.peer.trace, self.peer.calls, self.attempts()), ([], [], []))
        self.assertEqual(await self.worker.once(), "succeeded")
        self.assertTrue(self.channel.answered)
        self.assertEqual((self.peer.arrived, self.peer.admitted), (3, 1))
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "answered")])
        self.assertEqual(
            self.peer.calls,
            [
                (method, str(self.correlation))
                for method in ("GET /health HTTP/1.1", "POST /v1/chat/completions HTTP/1.1")
            ],
        )
        self.assertEqual(
            [json.loads(s)["correlation_id"] for s in self.peer.trace], [str(self.correlation)] * 2
        )
        # Exercise the operator comparator with real local receipts and a
        # disposable peer span. No run IDs leave this isolated cluster.
        (challenge,) = self.peer.challenges
        attempts = self.admin.execute(
            """SELECT attempt_id,runtime_id,correlation_id,transport,call_kind,status
               FROM kestrel.inference_attempts WHERE turn_id=%s ORDER BY transport""",
            (self.turn,),
        ).fetchall()
        span = json.dumps(
            {
                "correlation_id": self.peer.calls[-1][1],
                "stage": "execute",
                "outcome": "ok",
                "duration_ms": 1,
            }
        ).encode()
        records = {
            "attempts": attempts,
            "worker": self.peer.trace,
            "peer_run": self.runtime.run_id,
            "execution": span,
        }
        self.assertTrue(match_delivery(challenge, **records))
        self.assertFalse(match_delivery(replace(challenge, challenge=uuid4()), **records))
        self.assertFalse(match_delivery(challenge, **(records | {"peer_run": uuid4()})))
        self.assertIn("180.00", (await self.status())["answer"])
        self.assertEqual(await self.api.createTurn(**self.args), self.ticket)
        self.assertIsNone(await self.worker.once())
        with self.assertRaises(Unavailable):
            await self.channel.challenge()
        self.assertFalse(self.channel.answered)
        self.assertEqual(self.peer.arrived, 3)

    async def test_withdrawal_while_returning_committed_receipt_rejects_use_and_replay(self):
        await self.channel.challenge()
        finish = Attempts.finish

        def withdraw(record, key, outcome):
            finish(record, key, outcome)
            if outcome == "answered":
                self.peer.current = credential()

        with patch.object(Attempts, "finish", withdraw):
            self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual((await self.status())["problem"]["code"], "dependency_offline")
        self.assertFalse(self.channel.answered)
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "answered")])
        self.assertEqual(await self.api.createTurn(**self.args), self.ticket)
        self.assertIsNone(await self.worker.once())
        self.assertEqual((self.peer.arrived, self.peer.admitted), (3, 1))
        self.no_effect()

    async def test_missing_rejected_prefix(self):
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual((self.peer.arrived, self.attempts()), (0, []))
        self.no_effect()

    async def test_missing_final_byte_never_enables_authenticated_calls(self):
        self.peer.fault = "partial_denial"
        with self.assertRaises(Unavailable):
            await self.channel.challenge()
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual((self.peer.arrived, self.attempts()), (1, []))
        self.no_effect()

    async def test_cancellation_before_denial_drain(self):
        self.peer.fault = "slow_denial"
        task = asyncio.create_task(self.channel.challenge())
        await asyncio.wait_for(self.peer.entered.wait(), 2)
        task.cancel()
        self.peer.release.set()
        with self.assertRaises(asyncio.CancelledError):
            await task
        with self.assertRaises(Unavailable):
            await self.channel.challenge()
        self.assertEqual((self.peer.arrived, self.attempts()), (1, []))
        self.no_effect()

    async def test_fixed_authorized_turn_must_match_after_health(self):
        await self.channel.challenge()
        exchange = self.channel._call

        async def different(budget, body, cutoff, parse):
            other = replace(budget, correlation=uuid4()) if body is not None else budget
            return await exchange(other, body, cutoff, parse)

        with patch.object(self.channel, "_call", new=different):
            self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual(self.attempts(), [("health", "probe")])
        self.assertEqual((self.peer.arrived, self.peer.admitted), (2, 0))
        self.no_effect()

    async def test_changed_identity_after_denial(self):
        await self.channel.challenge()
        self.peer.current = credential()
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual((self.peer.arrived, self.attempts()), (1, []))
        self.no_effect()

    async def test_no_health_retry_on_service_withdrawal(self):
        await self.channel.challenge()
        self.peer.fault = "withdraw_health"
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual((self.peer.arrived, self.peer.admitted), (2, 0))
        self.assertEqual(self.attempts(), [("health", "probe")])
        self.no_effect()

    async def test_equal_length_changed_projection_never_reserved(self):
        await self.channel.challenge()
        exchange = self.channel._call

        async def substitute(budget, body, cutoff, parse):
            changed = body[:-1] + b" " if body is not None else body
            return await exchange(budget, changed, cutoff, parse)

        with patch.object(self.channel, "_call", new=substitute):
            self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual(self.peer.challenges, [])
        self.assertEqual((self.peer.arrived, self.peer.admitted), (2, 0))
        self.assertEqual(self.attempts(), [("health", "probe")])
        self.no_effect()

    async def test_failed_prefix_holds_second_attempt_and_foreign_turn(self):
        self.correlation = uuid4()
        self.channel = self.local_client()
        await self.channel.challenge()
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual((self.peer.arrived, self.attempts()), (1, []))
        with self.assertRaises(Unavailable):
            await self.channel.challenge()
        self.assertEqual(self.peer.arrived, 1)
        self.no_effect()

    async def test_no_automatic_repair_in_qualification(self):
        await self.channel.challenge()
        self.peer.fault = "invalid"
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual((self.peer.arrived, self.peer.admitted), (3, 1))
        self.assertFalse(self.channel.answered)
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "invalid")])
        self.no_effect()

    async def test_post_dispatch_unavailable_needs_independent_retirement(self):
        await self.channel.challenge()
        self.peer.fault = "withdraw"
        self.assertEqual(await self.worker.once(), "reconcile")
        self.assertEqual(self.attempts()[-1], ("analysis", "unknown"))
        self.assertEqual(self.channel.unsettled, self.correlation)
        self.assertFalse(self.channel.answered)
        await self.recover("failed")
        self.assertEqual((self.peer.arrived, self.peer.admitted), (3, 1))

    async def test_overlapping_attempt_preserves_admitted_generation(self):
        await self.channel.challenge()
        self.peer.fault = "stall"
        task = asyncio.create_task(self.worker.once())
        await asyncio.wait_for(self.peer.entered.wait(), 2)
        try:
            with self.assertRaises(Unavailable):
                await self.channel.challenge()
        finally:
            self.peer.release.set()
        self.assertEqual(await task, "reconcile")
        self.assertEqual(self.attempts()[-1], ("analysis", "unknown"))
        self.assertFalse(self.channel.answered)
        await self.recover("failed")

    async def test_error_echo_is_not_an_unauthenticated_denial(self):
        self.peer.fault = "denial_echo"
        with self.assertRaises(Unavailable):
            await self.channel.challenge()
        self.assertEqual((self.peer.trace, self.attempts()), ([], []))

    async def test_denial_cannot_borrow_turn_identity(self):
        self.peer.fault = "denial_turn"
        with self.assertRaises(Unavailable):
            await self.channel.challenge()
        self.assertEqual((self.peer.trace, self.attempts()), ([], []))

    async def test_unexpected_challenge_success_never_advances(self):
        self.peer.fault = "accepted"
        with self.assertRaises(Unavailable):
            await self.channel.challenge()
        self.assertEqual((self.peer.trace, self.attempts()), ([], []))
