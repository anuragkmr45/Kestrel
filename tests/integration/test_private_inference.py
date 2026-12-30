"""R08. Real mutual TLS and a disposable loopback peer. No shared or deployed credentials."""

import asyncio
import json
import os
import secrets
import ssl
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import httpx

from checks.inference_smoke import configured, pairing, smoke
from checks.lab_tls import issue
from src.kestrel.adapters.inference.analysis import BASELINE, AnalysisClient, Runtime
from src.kestrel.adapters.inference.fixture import ALIAS, FIXTURES, Chat, complete, read_fixture
from src.kestrel.adapters.inference.private import (
    HEALTH,
    Client,
    Credential,
    Endpoint,
    TurnBudget,
    Unavailable,
)
from src.kestrel.domain.proposal import BYTE_FIXTURE
from src.kestrel.http.contract import ROOT, decode, encode
from src.kestrel.telemetry import Tracer
from tests.contract.test_projection import completion, second


def budget(seconds=3):
    return TurnBudget(uuid4(), monotonic() + seconds)


def credential():
    return Credential(secrets.token_hex(32), datetime.now(UTC) + timedelta(minutes=1))


class Loopback(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.path = Path(cls.tmp.name)
        issue(cls.path)

    async def asyncSetUp(self):
        self.trace = []
        self.calls = []
        self.admitted = 0
        self.fault = None
        self.active = self.current = credential()
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.connections = set()
        self.errors = []
        loop = asyncio.get_running_loop()

        def handle(context_loop, context):
            # Wrong client and test trust anchors intentionally fail at the handshake.
            if not isinstance(context.get("exception"), (ssl.SSLError, ConnectionResetError)):
                self.errors.append(context.get("message"))

        loop.set_exception_handler(handle)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.path / "peer.crt", self.path / "peer.key")
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_verify_locations(cafile=str(self.path / "issuer.crt"))
        self.server = await asyncio.start_server(
            self.serve, "127.0.0.1", 0, ssl=ctx, ssl_handshake_timeout=2
        )
        self.endpoint = Endpoint(
            "127.0.0.1",
            self.server.sockets[0].getsockname()[1],
            self.path / "issuer.crt",
            self.path / "worker.crt",
            self.path / "worker.key",
        )
        self.client = self.make_client()

    def make_client(self, endpoint=None):
        return Client(endpoint or self.endpoint, lambda: self.current, tracer=Tracer(self.trace.append))

    async def asyncTearDown(self):
        self.release.set()
        self.server.close()
        await self.server.wait_closed()
        if self.connections:
            await asyncio.wait_for(asyncio.gather(*self.connections), 2)
        self.assertEqual(self.errors, [])
        for line in self.trace:
            fields = json.loads(line)
            self.assertEqual(set(fields), {"correlation_id", "stage", "outcome", "duration_ms"})
            self.assertTrue(0 <= fields["duration_ms"] <= 120000)
            self.assertNotIn(self.active.token, line)

    async def serve(self, reader, writer):
        self.connections.add(asyncio.current_task())
        try:
            async with asyncio.timeout(2):
                await self.reply(reader, writer)
        except (asyncio.IncompleteReadError, ConnectionError, ssl.SSLError):
            pass
        except Exception as exc:  # noqa: BLE001 - surface all unexpected server task errors to tearDown.
            self.errors.append(type(exc).__name__)
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, ssl.SSLError):
                pass
            self.connections.discard(asyncio.current_task())

    async def reply(self, reader, writer):
        head = (await reader.readuntil(b"\r\n\r\n")).decode("ascii").split("\r\n")
        headers = {k.lower(): v for k, v in (s.split(": ", 1) for s in head[1:] if s)}
        raw = await reader.readexactly(int(headers.get("content-length", "0")))
        cid = headers["x-correlation-id"]
        self.calls.append((head[0], cid))
        identity = writer.get_extra_info("peercert")["subjectAltName"]
        self.assertNotIn("cookie", headers)
        fault = self.fault
        status = 200
        response = b'{"error":"sensitive diagnostic"}'
        if identity != (("DNS", "worker.test"),) or not secrets.compare_digest(
            self.active.authorization(), headers["authorization"]
        ):
            status = 401
        elif isinstance(fault, int):
            status = fault
        elif head[0] == "GET /health HTTP/1.1":
            response = encode(
                HEALTH if fault != "live" else {"model": "kestrel-4b", "synthetic": False, "ready": True}
            )
        elif fault in ("live", "changed_runtime", "extra_change"):
            self.assertEqual(raw + b"\n", (ROOT / "eval/memory/v1/adapter.json").read_bytes())
            self.admitted += 1
            reply = completion()
            if fault == "changed_runtime":
                self.runtime = replace(self.runtime, engine="unreviewed")
            if fault == "extra_change":
                message = reply["choices"][0]["message"]
                doc = decode(message["content"].encode())
                doc["changes"] = [{"field": "e6", "operation": "set", "values": ["e7"]}]
                message["content"] = encode(doc).decode()
            response = encode(reply)
        else:
            self.assertEqual(head[0], "POST /v1/chat/completions HTTP/1.1")
            chat = Chat.model_validate(decode(raw, 6144))
            self.admitted += 1
            doc = complete(chat).model_dump()
            if fault == "alias":
                doc["model"] = "kestrel-4b"
            if fault == "choices":
                doc["choices"] *= 2
            if fault == "alias_of_another_turn":
                message = doc["choices"][0]["message"]
                message["content"] = message["content"].replace('"e1"', '"e99"')
            response = encode(doc)
            if fault == "duplicate":
                response = b'{"id":"extra",' + response[1:]
            if fault == "unfinished":
                response = response[:13]
            if fault == "overflow":
                response = b" " * 16385
        echo = (
            []
            if fault == "absent"
            else ["X-Correlation-ID: " + (str(uuid4()) if fault == "mismatch" else cid)]
        )
        if fault == "repeat":
            echo *= 2
        if fault == 302:
            echo.append("Location: https://127.0.0.1/redirect")
        if fault == "cookie":
            echo.append("Set-Cookie: session=private")
        if fault == "encoding":
            echo.append("Content-Encoding: gzip")
        if fault != "overflow":
            echo.append(f"Content-Length: {len(response)}")
        lines = [
            f"HTTP/1.1 {status} Reply",
            "Connection: close",
            "Content-Type: application/json",
            *echo,
            "",
            "",
        ]
        writer.write("\r\n".join(lines).encode())
        await writer.drain()
        if fault == "stall":
            self.entered.set()
            await self.release.wait()
        writer.write(response[:13] if fault == "partial" else response)
        await writer.drain()


class PrivateInference(Loopback):
    async def test_four_shapes_with_bound_echo_and_no_proxy(self):
        turn = budget()
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://127.0.0.1:1", "NO_PROXY": ""}):
            self.assertEqual(await self.client.health(turn), HEALTH)
            for key, proposal in FIXTURES.items():
                self.assertEqual(await self.client.fixture(turn, key), proposal)
        self.assertEqual([c[1] for c in self.calls], [str(turn.correlation)] * 5)
        self.assertEqual((self.admitted, turn.attempts, len(self.trace)), (4, 5, 5))
        self.assertIsNone(self.client.unsettled)
        self.fault = "live"
        with self.assertRaisesRegex(Unavailable, "invalid_health"):
            await self.client.health(turn)
        with self.assertRaisesRegex(Unavailable, "attempts_exhausted"):
            await self.client.fixture(turn, "fixture:t4")
        self.assertEqual(len(self.calls), 6)

    def smoke_files(self):
        folder = self.path.resolve()
        endpoint = folder / "endpoint.json"
        identity = folder / "identity.json"
        root = folder / "root.crt"
        root.write_bytes((folder / "issuer.crt").read_bytes())
        config = {"address": "127.0.0.1", "port": self.endpoint.port, "protocol": "MAC-R08-001"}
        endpoint.write_bytes(encode(dict(config, enabled=False)))
        endpoint.chmod(0o600)
        with self.assertRaisesRegex(PermissionError, "route_disabled"):
            configured(folder)
        endpoint.write_bytes(encode(dict(config, enabled=True)))
        identity.write_bytes(
            encode({"token": self.active.token, "expires_at": self.active.expires_at.isoformat()})
        )
        identity.chmod(0o600)
        return folder, endpoint, identity, config

    async def test_private_smoke_configuration_and_rotation(self):
        folder, endpoint, identity, config = self.smoke_files()
        identity.chmod(0o644)
        client = configured(folder)
        with self.assertRaisesRegex(PermissionError, "unsafe_settings"):
            await smoke(client)
        self.assertEqual(self.calls, [])
        identity.chmod(0o600)
        self.assertEqual(await smoke(client), 5)
        self.active = credential()
        with self.assertRaisesRegex(PermissionError, "service_denied"):
            await smoke(client)
        identity.write_bytes(
            encode({"token": self.active.token, "expires_at": self.active.expires_at.isoformat()})
        )
        self.assertEqual(await smoke(client), 5)
        self.assertEqual((self.admitted, len(self.calls)), (8, 11))
        endpoint.write_bytes(encode(dict(config, enabled=False)))
        with self.assertRaisesRegex(PermissionError, "route_disabled"):
            await smoke(client)
        self.assertEqual((self.admitted, len(self.calls)), (8, 11))

    async def test_pairing_rechecks_permission_after_recording(self):
        folder, _, _, _ = self.smoke_files()
        enabled = True
        with (
            self.assertRaisesRegex(PermissionError, "pairing_retired"),
            pairing(folder, lambda: enabled) as client,
        ):
            self.assertEqual(await smoke(client), 5)
            enabled = False
        self.assertEqual((self.admitted, len(self.calls)), (4, 5))
        self.assertEqual(len({call[1] for call in self.calls}), 1)

    async def test_pairing_applies_its_own_expiry_limit_before_tls_clipping(self):
        folder, _, identity, _ = self.smoke_files()
        now = datetime.now(UTC)

        def grant(seconds):
            expiry = now + timedelta(seconds=seconds)
            identity.write_bytes(encode({"token": self.active.token, "expires_at": expiry.isoformat()}))

        with patch("checks.inference_smoke.datetime", wraps=datetime) as clock:
            clock.now.return_value = now
            for seconds in (900.000001, 901, 3600, 0.999999):
                grant(seconds)
                with (
                    self.subTest(seconds=seconds),
                    self.assertRaisesRegex(PermissionError, "pairing_expiry"),
                    pairing(folder, lambda: True),
                ):
                    pass
            self.assertEqual((len(self.calls), self.admitted), (0, 0))
            grant(900)
            with pairing(folder, lambda: True) as client:
                self.assertEqual(await smoke(client), 5)
        self.assertEqual((len(self.calls), self.admitted), (5, 4))

    async def test_pairing_rejects_rotation_between_calls(self):
        folder, _, identity, _ = self.smoke_files()
        with (
            self.assertRaisesRegex(PermissionError, "pairing_retired"),
            pairing(folder, lambda: True) as client,
        ):
            turn = budget()
            await client.health(turn)
            self.active = credential()
            identity.write_bytes(
                encode({"token": self.active.token, "expires_at": self.active.expires_at.isoformat()})
            )
            await client.fixture(turn, "fixture:t4")
        self.assertEqual((self.admitted, len(self.calls)), (0, 1))

    async def test_extra_health_attempt_stops_pairing_before_generation(self):
        original = self.client._exchange
        attempts = 0

        async def exchange(*args):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise httpx.ConnectTimeout("synthetic")
            return await original(*args)

        with (
            patch.object(self.client, "_exchange", exchange),
            self.assertRaisesRegex(Unavailable, "unexpected_transport_count"),
        ):
            await smoke(self.client)
        self.assertEqual((attempts, len(self.calls), self.admitted), (2, 1, 0))

    async def test_reject_multiple_issuers_before_contact(self):
        with tempfile.TemporaryDirectory() as scratch:
            mixed = Path(scratch) / "mixed.crt"
            mixed.write_bytes(self.endpoint.root.read_bytes() + (self.path / "other.crt").read_bytes())
            with self.assertRaisesRegex(PermissionError, "issuer_scope"):
                self.make_client(replace(self.endpoint, root=mixed))
        self.assertEqual(self.calls, [])

    def copy_endpoint(self):
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        paths = {}
        for attr in ("root", "certificate", "key"):
            dest = scratch / attr
            dest.touch(mode=0o600)
            dest.write_bytes(getattr(self.endpoint, attr).read_bytes())
            paths[attr] = dest
        return replace(self.endpoint, **paths)

    @staticmethod
    def modify(path):
        old = path.stat()
        data = path.read_bytes()
        path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
        return data

    async def test_same_length_and_mtime_still_retire_each_tls_input(self):
        for attr in ("root", "certificate", "key"):
            with self.subTest(attr=attr):
                endpoint = self.copy_endpoint()
                client = self.make_client(endpoint)
                path = getattr(endpoint, attr)
                before = path.stat()
                original = self.modify(path)
                after = path.stat()
                self.assertEqual(
                    (before.st_size, before.st_mtime_ns), (after.st_size, after.st_mtime_ns)
                )
                turn = budget()
                with self.assertRaisesRegex(Unavailable, "identity_retired"):
                    await client.fixture(turn, "fixture:t4")
                path.write_bytes(original)
                with self.assertRaisesRegex(Unavailable, "identity_retired"):
                    await client.health(turn)
                self.assertEqual(turn.attempts, 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(await self.make_client(endpoint).health(budget()), HEALTH)

    async def test_revoked_during_registration_never_sends_generation(self):
        endpoint = self.copy_endpoint()
        client = self.make_client(endpoint)
        turn = budget()
        journal = turn.journal = Mock()
        key = uuid4()

        def rotate(generation):
            self.assertTrue(generation)
            self.modify(endpoint.certificate)
            return key

        journal.begin.side_effect = rotate
        with self.assertRaisesRegex(Unavailable, "identity_retired"):
            await client.fixture(turn, "fixture:t4")
        journal.finish.assert_called_once_with(key, "not_sent")
        self.assertEqual((turn.attempts, self.admitted, self.calls), (1, 0, []))
        self.assertFalse(turn.uncertain)

    async def test_changed_tls_material_during_generation_quarantines_the_reply(self):
        endpoint = self.copy_endpoint()
        client = self.make_client(endpoint)
        self.fault = "stall"
        turn = budget()
        journal = turn.journal = Mock()
        key = journal.begin.return_value = uuid4()
        task = asyncio.create_task(client.fixture(turn, "fixture:t4"))
        await asyncio.wait_for(self.entered.wait(), 1)
        self.modify(endpoint.root)
        self.release.set()
        with self.assertRaisesRegex(Unavailable, "identity_retired"):
            await task
        journal.finish.assert_called_once_with(key, "unknown")
        self.assertEqual((turn.attempts, self.admitted, len(self.calls)), (1, 1, 1))
        self.assertEqual(client.unsettled, turn.correlation)
        self.assertTrue(turn.uncertain)
        with self.assertRaisesRegex(Unavailable, "reconciliation_required"):
            await client.fixture(budget(), "fixture:t4")

    async def test_withdrawal_during_trace_delivery_holds_the_generation(self):
        def retire(_):
            self.current = credential()

        client = Client(self.endpoint, lambda: self.current, tracer=Tracer(retire))
        turn = budget()
        journal = turn.journal = Mock()
        ticket = journal.begin.return_value = uuid4()
        with self.assertRaisesRegex(Unavailable, "identity_retired"):
            await client.fixture(turn, "fixture:t4")
        journal.finish.assert_called_once_with(ticket, "unknown")
        self.assertEqual((turn.attempts, self.admitted, len(self.calls)), (1, 1, 1))
        self.assertIsNone(turn.answered)
        self.assertTrue(turn.uncertain)
        self.assertEqual(client.unsettled, turn.correlation)

    async def test_withdrawal_as_journal_returns_does_not_release_the_answer(self):
        turn = budget()
        journal = turn.journal = Mock()
        ticket = journal.begin.return_value = uuid4()

        def withdraw(key, outcome):
            self.current = credential()

        journal.finish.side_effect = withdraw
        with self.assertRaisesRegex(Unavailable, "identity_retired"):
            await self.client.fixture(turn, "fixture:t4")
        journal.finish.assert_called_once_with(ticket, "answered")
        self.assertEqual((turn.attempts, self.admitted, len(self.calls)), (1, 1, 1))
        self.assertIsNone(turn.answered)
        self.assertFalse(turn.uncertain)
        self.assertIsNone(self.client.unsettled)

    async def test_oversized_or_linked_identity_cannot_start_client(self):
        endpoint = self.copy_endpoint()
        sibling = endpoint.key.with_name("other")
        sibling.hardlink_to(endpoint.key)
        with self.assertRaisesRegex(PermissionError, "unsafe_identity_path"):
            self.make_client(endpoint)
        sibling.unlink()
        endpoint.root.write_bytes(b" " * 65537)
        with self.assertRaisesRegex(PermissionError, "unsafe_identity_path"):
            self.make_client(endpoint)
        self.assertEqual(self.calls, [])

    async def test_rotated_identity_while_reading_never_accepts_old_reply(self):
        self.fault = "stall"
        turn = budget()
        journal = turn.journal = Mock()
        ticket = journal.begin.return_value = uuid4()
        task = asyncio.create_task(self.client.fixture(turn, "fixture:t4"))
        await asyncio.wait_for(self.entered.wait(), 1)
        self.current = self.active = credential()
        self.release.set()
        with self.assertRaisesRegex(Unavailable, "identity_retired"):
            await task
        self.assertTrue(turn.uncertain)
        self.assertEqual(self.client.unsettled, turn.correlation)
        journal.begin.assert_called_once_with(True)
        journal.finish.assert_called_once_with(ticket, "unknown")
        self.assertIsNone(turn.answered)
        with self.assertRaisesRegex(Unavailable, "reconciliation_required"):
            await self.client.fixture(budget(), "fixture:t4")
        self.assertEqual((turn.attempts, len(self.calls), self.admitted), (1, 1, 1))

    async def test_issuer_retired_before_attempt_and_disabled_route_during_response(self):
        old = self.make_client()
        old._issuer_expiry = datetime.now(UTC)
        before = budget()
        with self.assertRaisesRegex(Unavailable, "deadline"):
            await old.health(before)
        self.assertEqual((before.attempts, len(self.calls)), (0, 0))
        self.fault = "stall"
        turn = budget()
        task = asyncio.create_task(self.client.fixture(turn, "fixture:t4"))
        await asyncio.wait_for(self.entered.wait(), 1)
        self.client._identity = Mock(side_effect=PermissionError("route_disabled"))
        self.release.set()
        with self.assertRaisesRegex(Unavailable, "identity_retired"):
            await task
        self.assertTrue(turn.uncertain)
        self.assertEqual((turn.attempts, self.admitted), (1, 1))

    async def test_bearer_bounds_response_before_turn_deadline(self):
        self.fault = "stall"
        self.current = self.active = replace(
            self.active, expires_at=datetime.now(UTC) + timedelta(milliseconds=350)
        )
        turn = budget(3)
        task = asyncio.create_task(self.client.fixture(turn, "fixture:t4"))
        await asyncio.wait_for(self.entered.wait(), 1)
        try:
            with self.assertRaisesRegex(Unavailable, "deadline|identity_retired"):
                await asyncio.wait_for(task, 1)
        finally:
            self.release.set()
        self.assertTrue(turn.uncertain)
        self.assertEqual(self.client.unsettled, turn.correlation)
        self.assertEqual((turn.attempts, len(self.calls), self.admitted), (1, 1, 1))

    async def test_worker_identity_has_no_server_purpose(self):
        # Ask OpenSSL to evaluate the existing disposable leaf for each purpose.
        for purpose, expected in (("sslclient", 0), ("sslserver", 2)):
            proc = await asyncio.create_subprocess_exec(
                "openssl",
                "verify",
                "-purpose",
                purpose,
                "-CAfile",
                str(self.endpoint.root),
                str(self.endpoint.certificate),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                self.assertEqual(await asyncio.wait_for(proc.wait(), 5), expected)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()

    async def test_r08_deny_and_rotate(self):
        turn = budget()
        self.assertNotIn(self.current.token, repr(self.current))
        await self.client.health(turn)
        self.active = credential()
        with self.assertRaisesRegex(PermissionError, "service_denied"):
            await self.client.fixture(turn, "fixture:t4")
        self.assertEqual(self.admitted, 0)
        self.current = self.active
        await self.client.fixture(turn, "fixture:t4")
        self.current = replace(self.active, expires_at=datetime.now(UTC))
        with self.assertRaisesRegex(PermissionError, "identity_unavailable"):
            await self.client.health(turn)
        self.assertEqual((turn.attempts, len(self.calls), self.admitted), (3, 3, 1))
        self.current = self.active
        for endpoint in (
            replace(self.endpoint, root=self.path / "other.crt"),
            replace(
                self.endpoint, certificate=self.path / "outsider.crt", key=self.path / "outsider.key"
            ),
        ):
            with self.assertRaisesRegex(Unavailable, "transport_denied|incomplete"):
                await self.make_client(endpoint).health(turn)
        self.assertEqual(len(self.calls), 3)

    async def test_r08_id_partial_and_understated_body_require_reconciliation(self):
        for fault in (
            "absent",
            "repeat",
            "mismatch",
            "partial",
            "unfinished",
            "overflow",
            "cookie",
            "encoding",
            302,
            504,
        ):
            with self.subTest(fault=fault):
                self.fault = fault
                client = self.make_client()
                turn = budget()
                before = len(self.calls)
                with self.assertRaises(Unavailable):
                    await client.fixture(turn, "fixture:t4")
                self.assertEqual(client.unsettled, turn.correlation)
                self.assertTrue(turn.uncertain)
                with self.assertRaisesRegex(Unavailable, "reconciliation_required"):
                    await client.fixture(budget(), "fixture:t5")
                self.assertEqual(len(self.calls), before + 1)

    async def test_r08_shape_rejected_without_retry(self):
        for fault in ("duplicate", "choices", "alias", "alias_of_another_turn"):
            with self.subTest(fault=fault):
                self.fault = fault
                with self.assertRaisesRegex(Unavailable, "invalid_completion"):
                    await self.client.fixture(budget(), "fixture:t4")
        self.assertEqual(len(self.calls), 4)

    async def test_r08_time_stall_inside_body(self):
        self.fault = "stall"
        start = monotonic()
        turn = budget(0.25)
        with self.assertRaisesRegex(Unavailable, "deadline"):
            await self.client.fixture(turn, "fixture:t4")
        self.assertTrue(self.entered.is_set())
        self.assertLess(monotonic() - start, 1.5)
        self.assertTrue(turn.uncertain)
        self.assertEqual(self.admitted, 1)

    async def test_correct_issuer_wrong_worker(self):
        context = replace(
            self.endpoint, certificate=self.path / "different.crt", key=self.path / "different.key"
        )
        with self.assertRaisesRegex(PermissionError, "service_denied"):
            await self.make_client(context).fixture(budget(), "fixture:t4")
        self.assertEqual((len(self.calls), self.admitted), (1, 0))

    async def test_no_dispatch_after_delayed_identity_read(self):
        def delayed():
            sleep(0.020)
            return self.current

        self.client._identity = delayed
        self.client._exchange = AsyncMock(return_value=encode(HEALTH))
        turn = budget(0.005)
        with self.assertRaisesRegex(Unavailable, "deadline"):
            await self.client.health(turn)
        self.client._exchange.assert_not_awaited()
        self.assertEqual(turn.attempts, 0)
        self.assertIsNone(self.client.unsettled)

    async def test_late_success_and_synchronous_parse_are_discarded(self):
        chat = Chat.model_validate(
            {"model": ALIAS, "messages": [{"role": "user", "content": "fixture:t4"}], "max_tokens": 2048}
        )
        reply = encode(complete(chat).model_dump())

        def block():
            # Deliberately model synchronous work that prevents the timeout
            # callback from running until the operation yields.
            sleep(0.020)

        for phase in ("body", "parse"):
            with self.subTest(phase=phase):
                client = self.make_client()

                async def exchange(*args, phase=phase):
                    if phase == "body":
                        block()
                    return reply

                def parse(*args, phase=phase):
                    if phase == "parse":
                        block()
                    return read_fixture(*args)

                client._exchange = exchange
                turn = budget(0.005)
                with (
                    patch("src.kestrel.adapters.inference.private.read_fixture", side_effect=parse),
                    self.assertRaisesRegex(Unavailable, "deadline"),
                ):
                    await client.fixture(turn, "fixture:t4")
                self.assertEqual(turn.attempts, 1)
                self.assertTrue(turn.uncertain)
                with self.assertRaisesRegex(Unavailable, "reconciliation_required"):
                    await client.fixture(budget(), "fixture:t4")

    async def test_retry_does_not_refresh_absolute_cutoff(self):
        self.client._exchange = AsyncMock(side_effect=httpx.ConnectTimeout("unissued"))
        turn = budget(0.010)
        with self.assertRaisesRegex(Unavailable, "deadline"):
            await self.client.fixture(turn, "fixture:t4")
        self.assertEqual(self.client._exchange.await_count, 1)
        self.assertFalse(turn.uncertain)

    async def test_r08_busy_and_cancel_after_admission(self):
        self.fault = 429
        with self.assertRaisesRegex(Unavailable, "capacity"):
            await self.client.fixture(budget(), "fixture:t4")
        self.fault = "stall"
        turn = budget()
        task = asyncio.create_task(self.client.fixture(turn, "fixture:t4"))
        await asyncio.wait_for(self.entered.wait(), 1)
        with self.assertRaisesRegex(Unavailable, "capacity"):
            await self.client.fixture(budget(), "fixture:t5")
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(turn.uncertain)
        self.assertEqual(self.client.unsettled, turn.correlation)
        self.assertEqual((self.admitted, len(self.calls)), (1, 2))
        self.assertEqual(json.loads(self.trace[-1])["outcome"], "cancelled")

    async def test_only_known_unissued_or_health_can_retry(self):
        self.fault = 503
        turn = budget()
        with self.assertRaisesRegex(Unavailable, "unavailable"):
            await self.client.health(turn)
        self.assertEqual(len(self.calls), 2)
        self.assertFalse(turn.uncertain)
        with patch.object(
            self.client, "_exchange", AsyncMock(side_effect=httpx.ConnectTimeout("private"))
        ) as exchange:
            with self.assertRaisesRegex(Unavailable, "^connect_deadline$"):
                await self.client.fixture(turn, "fixture:t4")
            self.assertEqual(exchange.await_count, 2)
            self.assertIsNone(self.client.unsettled)
        with self.assertRaisesRegex(Unavailable, "unavailable"):
            await self.client.fixture(turn, "fixture:t4")
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(turn.attempts, 5)
        self.assertTrue(turn.uncertain)
        self.assertEqual(self.client.unsettled, turn.correlation)
        for client, position in ((self.client, budget()), (self.make_client(), turn)):
            with self.assertRaisesRegex(Unavailable, "reconciliation_required"):
                await client.fixture(position, "fixture:t4")
        self.assertEqual(len(self.calls), 3)

    async def test_live_shape_loopback_only_with_independent_runtime_observation(self):
        self.runtime = Runtime(*BASELINE, datetime.now(UTC) + timedelta(minutes=1))
        client = AnalysisClient(self.client, lambda: self.runtime, BYTE_FIXTURE)
        prompt = second()
        with self.assertRaisesRegex(Unavailable, "probe_required"):
            await client.propose(budget(), prompt)
        with self.assertRaisesRegex(Unavailable, "invalid_health"):
            await client.probe(budget())
        self.fault = "live"
        await client.probe(budget())
        reply = await client.propose(budget(), prompt)
        self.assertEqual(decode(reply)["period"]["start"], "2024-01-01")
        self.fault = "changed_runtime"
        with self.assertRaisesRegex(Unavailable, "probe_required"):
            await client.propose(budget(), prompt)
        with self.assertRaisesRegex(Unavailable, "unqualified_runtime"):
            await client.probe(budget())
        self.assertEqual((len(self.calls), self.admitted), (4, 2))

    async def test_decoder_copy_is_checked_locally_and_health_expires(self):
        self.runtime = Runtime(*BASELINE, datetime.now(UTC) + timedelta(minutes=1))
        client = AnalysisClient(self.client, lambda: self.runtime, BYTE_FIXTURE)
        self.fault = "live"
        await client.probe(budget())
        self.fault = "extra_change"
        with self.assertRaisesRegex(Unavailable, "invalid_completion"):
            await client.propose(budget(), second())
        with self.assertRaisesRegex(Unavailable, "probe_required"):
            await client.propose(budget(), second())
        self.runtime = replace(self.runtime, expires_at=datetime.now(UTC))
        with self.assertRaisesRegex(Unavailable, "unqualified_runtime"):
            await client.probe(budget())
        self.assertEqual((len(self.calls), self.admitted), (2, 1))

    async def test_preflight_before_any_call(self):
        for address in ("0.0.0.0", "localhost", "127.0.0.1:80", "192.0.2.1", "::1"):
            with self.assertRaises(ValueError):
                replace(self.endpoint, address=address)
        with self.assertRaisesRegex(Unavailable, "deadline"):
            await self.client.health(budget(-1))
        for key, limit in (("fixture:t4", 1), ("fixture:t4", 2049), ("unreviewed", 2048)):
            with self.assertRaises(ValueError):
                await self.client.fixture(budget(), key, max_tokens=limit)
        forbidden = self.path / "insecure.key"
        forbidden.write_bytes(b"invalid")
        forbidden.chmod(0o644)
        with self.assertRaisesRegex(PermissionError, "unsafe_identity_path"):
            self.make_client(replace(self.endpoint, key=forbidden))
        self.assertEqual(self.calls, [])
