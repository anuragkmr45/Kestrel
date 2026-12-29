import asyncio
from pathlib import Path
import secrets
import ssl
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import fixture, gateway, trace, trace_probe


def packet(key, token, body=None, path=None, extra=b""):
    method = "POST" if body is not None else "GET"
    path = path or ("/v1/chat/completions" if body is not None else "/health")
    payload = b"" if body is None else body
    return (f"{method} {path} HTTP/1.1\r\nHost: localhost\r\n"
            f"Authorization: Bearer {token}\r\nX-Correlation-ID: {key}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n".encode()
            + extra + b"\r\n" + payload)


async def call(address, ctx, raw):
    async with asyncio.timeout(3):
        reader, writer = await asyncio.open_connection(*address, ssl=ctx, ssl_handshake_timeout=1,
                                                       ssl_shutdown_timeout=1)
        try:
            writer.write(raw)
            await writer.drain()
            headers = await reader.readuntil(b"\r\n\r\n")
            status, *rows = headers.decode("ascii").strip().split("\r\n")
            fields = dict(row.split(": ", 1) for row in rows)
            assert int(fields["Content-Length"]) <= fixture.MAX_BODY
            body = await reader.readexactly(int(fields["Content-Length"]))
            return int(status.split()[1]), fields, body
        finally:
            writer.close()
            await writer.wait_closed()


class ServiceBoundary(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if Path(tempfile.gettempdir()).resolve().is_relative_to(fixture.ROOT):
            raise RuntimeError("test credentials must stay outside Git")
        with tempfile.TemporaryDirectory() as tmp:
            cls.server, cls.client = trace_probe.tls_pair(Path(tmp))

    def setUp(self):
        self.token = secrets.token_hex(32)
        self.identity = gateway.ServiceIdentity(self.token)
        self.service = gateway.Gateway(self.identity, gateway.Synthetic())
        self.key = str(uuid4())

    def test_identity_and_framing(self):
        good = packet(self.key, self.token)
        sans = (("DNS", "worker.test"),)
        self.assertEqual(gateway.headers(good, self.identity, sans).key, self.key)
        for names in ((), (("DNS", "other.test"),), (("CN", "worker.test"),),
                      sans * 2, sans + (("DNS", "other.test"),)):
            with self.assertRaisesRegex(fixture.Rejected, "unauthenticated"):
                gateway.headers(good, self.identity, names)
        for bad in (good.replace(b"/health", b"/health?secret"), good.replace(b"GET", b"DELETE"),
                    good.replace(b"HTTP/1.1", b"HTTP/1.0"), good.replace(b"Host", b"Host "),
                    packet(self.key, self.token, extra=b"Transfer-Encoding: chunked\r\n"),
                    packet(self.key, self.token, extra=b"X-Forwarded-For: untrusted\r\n"),
                    packet(self.key, self.token, extra=b"Connection: upgrade\r\n"),
                    packet(self.key, self.token, extra=b"Content-Length: 0\r\n"),
                    packet(self.key, self.token, extra=b"Authorization: Bearer hidden\r\n"),
                    packet("invalid", self.token), b"X" * 9000):
            with self.assertRaises(fixture.Rejected):
                gateway.headers(bad, self.identity, sans)
        with self.assertRaisesRegex(ValueError, "new_service_secret"):
            self.identity.rotate(self.token)
        with self.assertRaisesRegex(ValueError, "new_service_secret"):
            self.identity.rotate(None)
        with self.assertRaisesRegex(ValueError, "fixture_deadline"):
            gateway.Gateway(self.identity, gateway.Synthetic(), timeout_ms=3001)

    async def test_shutdown_retires_one_call_and_never_starts_the_waiter(self):
        admitted, settled = asyncio.Event(), asyncio.Event()

        class Held(gateway.Synthetic):
            def prepare(self, payload):
                super().prepare(payload)

                async def run():
                    admitted.set()
                    try:
                        await asyncio.Future()
                    finally:
                        await asyncio.sleep(0.01)
                        settled.set()

                return run

        service = gateway.Gateway(self.identity, Held(), waiting=1)
        gate = service.gate

        async def attempt(turn):
            raw = packet(turn, self.token, fixture.encode(fixture.request()))
            try:
                return (await call(target, self.client, raw))[0]
            except (asyncio.IncompleteReadError, ConnectionError):
                return None

        async with asyncio.timeout(4), asyncio.TaskGroup() as tasks:
            async with service.loopback(self.server) as target:
                active = tasks.create_task(attempt(self.key))
                await admitted.wait()
                queued = tasks.create_task(attempt(str(uuid4())))
                while not gate.depth:
                    await asyncio.sleep(0.001)
            self.assertTrue(settled.is_set())
        self.assertIn(active.result(), (None, 503))
        self.assertIn(queued.result(), (None, 503))
        self.assertEqual((service.responses, gate.dispatched, gate.finished, gate.depth), (0, 1, 1, 0))
        self.assertFalse(service.connections or gate.active or gate.ready)
        self.assertEqual([row["outcome"] for row in service.traces.export()], ["cancelled"] * 2)

    async def test_client_hello_before_shutdown_cannot_open_a_late_request(self):
        # Stop after ClientHello, before the TLS stack hands an authenticated
        # stream to asyncio. The peer completes its handshake after close().
        hello = asyncio.Event()
        self.server.set_servername_callback(lambda *_: hello.set())
        self.addCleanup(self.server.set_servername_callback, None)

        async def connect():
            reader, writer = await asyncio.open_connection(*address, ssl=self.client, ssl_handshake_timeout=1,
                                                           ssl_shutdown_timeout=1)
            try:
                return await reader.read()
            finally:
                writer.close()
                await writer.wait_closed()

        async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
            async with self.service.loopback(self.server) as address:
                peer = tasks.create_task(connect())
                await hello.wait()
        self.assertEqual(peer.result(), b"")
        self.assertEqual((self.service.accepted, self.service.responses, self.service.gate.dispatched), (0, 0, 0))
        self.assertFalse(self.service.connections)
        self.assertFalse(self.service.gate.ready)

    async def test_mutual_tls_required_by_configuration(self):
        insecure = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        with self.assertRaisesRegex(ValueError, "mutual_tls"):
            async with self.service.loopback(insecure):
                self.fail("no unauthenticated listener")

    def test_expired_or_revoked_service_identity(self):
        with patch.object(gateway, "monotonic", return_value=100):
            identity = gateway.ServiceIdentity(self.token, lifetime=10)
            epoch = identity.authenticate("Bearer " + self.token, (("DNS", "worker.test"),))
            identity.check(epoch)
        with patch.object(gateway, "monotonic", return_value=110):
            with self.assertRaisesRegex(fixture.Rejected, "unauthenticated"):
                identity.check(epoch)
            with self.assertRaisesRegex(fixture.Rejected, "unauthenticated"):
                identity.authenticate("Bearer " + self.token, (("DNS", "worker.test"),))
            with self.assertRaises(ValueError):
                identity.rotate("a" * 64, lifetime=3601)

    async def test_simulation_reservation_has_no_windows_route_even_with_credentials(self):
        async with self.service.loopback(self.server) as addr:
            for method in (None, b"{}"):
                for token, expected in ((self.token, 404), (secrets.token_hex(32), 401)):
                    raw = packet(self.key, token, body=method, path="/_fixture/reserve")
                    status, fields, body = await call(addr, self.client, raw)
                    self.assertEqual(status, expected)
                    self.assertEqual(fields["Cache-Control"], "private, no-store")
                    self.assertEqual(fixture.decode(body),
                                     {"error": "not_found" if expected == 404 else "unauthenticated"})
            self.assertEqual(self.service.gate.dispatched, 0)
            self.assertEqual(self.service.responses, 0)

    async def test_protected_synthetic_and_health(self):
        async with self.service.loopback(self.server) as addr:
            self.assertEqual(addr[0], "127.0.0.1")
            for route in ("/health", "/ready"):
                status, fields, data = await call(addr, self.client, packet(self.key, self.token, path=route))
                self.assertEqual(status, 200)
                self.assertEqual(fixture.decode(data), self.service.backend.health())
                self.assertEqual(fields[trace.HEADER], self.key)
                self.assertEqual(fields["Cache-Control"], "private, no-store")
            for key in fixture.FIXTURES:
                payload = fixture.request(key)
                raw = packet(self.key, self.token, fixture.encode(payload))
                status, fields, data = await call(addr, self.client, raw)
                self.assertEqual(status, 200)
                self.assertEqual(fields[trace.HEADER], self.key)
                self.assertEqual(fixture.verify(payload, data), fixture.FIXTURES[key])
            self.assertEqual(self.service.gate.dispatched, 4)
        self.assertFalse(self.service.connections)
        self.assertFalse(self.service.gate.ready)
        exported = self.service.traces.encode()
        for marker in (self.token, "content", "fixture:", "assistant", "Bearer", "message"):
            self.assertNotIn(marker.encode(), exported)

    async def test_denials_and_invalid_input_never_dispatched(self):
        raw = packet(self.key, self.token, fixture.encode(fixture.request()))
        async with self.service.loopback(self.server) as addr:
            for request, expected in (
                (packet(self.key, secrets.token_hex(32)), 401),
                (packet(self.key, self.token, b"{"), 400),
                (packet(self.key, self.token, b'{"model":1,"model":2}'), 400),
                (raw.replace(b"application/json", b"application/xml"), 415),
                (packet(self.key, self.token, fixture.encode(fixture.request(limit=2049))), 422),
                (packet(self.key, self.token, b"A" * (fixture.MAX_BODY + 1)), 413),
                (packet(self.key, self.token, b"{}", extra=b"X-Correlation-ID: x\r\n"), 400),
                (packet(self.key, self.token, b"{}", path="/admin"), 404),
            ):
                status, _, body = await call(addr, self.client, request)
                self.assertEqual(expected, status)
                self.assertEqual(set(fixture.decode(body)), {"error"})
                self.assertNotIn(self.token.encode(), body)
            self.service.gate.available(False)
            for request in (raw, packet(self.key, self.token, path="/ready")):
                self.assertEqual((await call(addr, self.client, request))[0], 503)
            self.assertEqual(self.service.gate.dispatched, 0)

    async def test_saturated_route_refuses_ready_then_readmits_without_replay(self):
        gate = self.service.gate
        held = asyncio.Event()
        raw = packet(self.key, self.token, path="/ready")
        async with self.service.loopback(self.server) as address:
            first = asyncio.create_task(gate.run(held.wait, asyncio.get_running_loop().time() + 3))
            try:
                await asyncio.sleep(0)
                self.assertFalse(gate.has_capacity)
                bad = packet(self.key, secrets.token_hex(32), path="/ready")
                self.assertEqual((await call(address, self.client, bad))[0], 401)
                status, fields, body = await call(address, self.client, raw)
                self.assertEqual(status, 503)
                self.assertEqual(fields[trace.HEADER], self.key)
                self.assertEqual(fixture.decode(body), {"error": "unavailable"})
                self.assertEqual(gate.dispatched, 1)
            finally:
                held.set()
                await first
            self.assertTrue(gate.has_capacity)
            self.assertEqual((await call(address, self.client, raw))[0], 200)
            self.assertEqual(gate.dispatched, 1)

    async def test_no_late_success_after_rotation(self):
        start, finish = asyncio.Event(), asyncio.Event()

        class Held(gateway.Synthetic):
            def prepare(self, payload):
                operation = super().prepare(payload)

                async def proceed():
                    start.set()
                    await finish.wait()
                    return await operation()

                return proceed

        service = gateway.Gateway(self.identity, Held())
        raw = packet(self.key, self.token, fixture.encode(fixture.request()))
        async with service.loopback(self.server) as addr:
            client = asyncio.create_task(call(addr, self.client, raw))
            await asyncio.wait_for(start.wait(), 1)
            fresh = secrets.token_hex(32)
            self.identity.rotate(fresh)
            finish.set()
            self.assertEqual((await client)[0], 401)
            self.assertEqual((await call(addr, self.client, raw))[0], 401)
            self.assertEqual((await call(addr, self.client, packet(self.key, fresh)))[0], 200)
        self.assertEqual(service.gate.dispatched, 1)
        self.assertEqual(service.responses, 1)

    async def test_backend_details_are_never_exposed(self):
        class Broken(gateway.Synthetic):
            def prepare(self, payload):
                raise fixture.Rejected("private_backend_diagnostic", 422)

        service = gateway.Gateway(self.identity, Broken())
        async with service.loopback(self.server) as addr:
            status, _, reply = await call(addr, self.client, packet(self.key, self.token, b"{}"))
        self.assertEqual(status, 503)
        self.assertEqual(fixture.decode(reply), {"error": "unavailable"})
        self.assertNotIn(b"private_backend_diagnostic", service.traces.encode())

    async def test_rotation_while_draining_is_neither_confirmation_nor_a_wire_denial(self):
        class Retiring(gateway.Gateway):
            async def send(self, writer, status, data, key):
                await super().send(writer, status, data, key)
                self.identity.rotate(secrets.token_hex(32))

        service = Retiring(self.identity, gateway.Synthetic())
        async with service.loopback(self.server) as addr:
            raw = packet(self.key, self.token, fixture.encode(fixture.request()))
            self.assertEqual((await call(addr, self.client, raw))[0], 200)
        self.assertEqual((service.gate.dispatched, service.responses), (1, 0))
        self.assertEqual([row["outcome"] for row in service.traces.export()], ["unavailable"])

    async def test_interrupted_reply_never_appends_another_http_status(self):
        class Interrupted(gateway.Gateway):
            async def send(self, writer, status, data, key):
                writer.write(gateway.response(status, data, key)[:-1])
                await writer.drain()
                raise TimeoutError

        service = Interrupted(self.identity, gateway.Synthetic())
        async with service.loopback(self.server) as addr:
            with self.assertRaises(asyncio.IncompleteReadError):
                await call(addr, self.client, packet(self.key, self.token))
        self.assertEqual(service.traces.export()[0]["outcome"], "timeout")
        self.assertEqual(service.responses, 0)

    async def test_pressure_before_admission_removes_readiness(self):
        class Overloaded(gateway.Synthetic):
            def prepare(self, payload):
                raise MemoryError

        service = gateway.Gateway(self.identity, Overloaded())
        async with service.loopback(self.server) as addr:
            for raw in (packet(self.key, self.token, b"{}"), packet(self.key, self.token)):
                self.assertEqual((await call(addr, self.client, raw))[0], 503)
            self.assertFalse(service.gate.ready)
            self.assertEqual(service.gate.dispatched, 0)

    async def test_invalid_model_reply_never_reaches_client(self):
        class BadOutput(gateway.Synthetic):
            def prepare(self, payload):
                async def generate():
                    return {"content": "unverified-output"}

                return generate

        service = gateway.Gateway(self.identity, BadOutput())
        async with service.loopback(self.server) as addr:
            raw = packet(self.key, self.token, fixture.encode(fixture.request()))
            status, _, reply = await call(addr, self.client, raw)
        self.assertEqual(status, 503)
        self.assertEqual(fixture.decode(reply), {"error": "unavailable"})
        self.assertEqual(service.responses, 0)
