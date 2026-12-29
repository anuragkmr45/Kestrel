"""Mutual TLS and bearer on every route. Loopback by default, one peer per listener."""
import asyncio
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from ipaddress import IPv4Address
import re
import secrets
import ssl
from time import monotonic, monotonic_ns
from typing import TYPE_CHECKING
from uuid import uuid4

from . import fixture, trace
from .admission import GenerationGate

if TYPE_CHECKING:
    from .observations import Attempt

HEADER_LIMIT = 8192
TRANSPORT_DRAIN_SECONDS = 3  # handshake, TLS shutdown and scheduling margin
ROUTES = {"GET /health", "GET /ready", "POST /v1/chat/completions"}
ALLOWED = {"host", "authorization", trace.HEADER.lower(), "content-length", "content-type",
           "connection", "accept", "accept-encoding", "user-agent"}
TOKEN = re.compile("[a-f0-9]{64}")
STATUS = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found",
          413: "Payload Too Large", 415: "Unsupported Media Type", 422: "Unprocessable Content",
          429: "Too Many Requests", 503: "Service Unavailable", 504: "Gateway Timeout"}
OUTCOME = {401: "denied", 429: "capacity", 503: "unavailable", 504: "timeout"}
PUBLIC = {
    400: {"invalid_request", "malformed_json", "duplicate_key", "invalid_number", "invalid_correlation"},
    401: {"unauthenticated"}, 404: {"not_found"}, 413: {"payload_too_large"}, 415: {"media_type"},
    422: {"invalid_fields", "invalid_text", "input_budget", "output_budget", "unknown_fixture"},
    429: {"capacity"}, 503: {"unavailable"}, 504: {"deadline"},
}


def private_address(value):
    if type(value) is not str:
        return False
    try:
        a, b, _, _ = IPv4Address(value).packed
    except ValueError:
        return False
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a, b) == (192, 168)


def private_pair(address, peer, port):
    """Allow only two different unicast LAN endpoints in the standard private ranges."""
    if type(port) is not int or not 1024 <= port <= 65535 or address == peer:
        raise ValueError("private_route")
    if not private_address(address) or not private_address(peer):
        raise ValueError("private_route")


@dataclass(frozen=True, slots=True)
class Request:
    route: str
    key: str
    length: int
    epoch: int
    observation: "Attempt | None" = field(default=None, compare=False, repr=False)


class IncorrectBearer(fixture.Rejected):
    """Internal distinction for a negative control. All authentication failures still return the same 401."""


class ServiceIdentity:
    """Read an independent service secret from protected configuration. Never log it."""

    def __init__(self, token, worker="worker.test", *, lifetime=3600):
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,126}", worker):
            raise ValueError("worker_identity")
        self.worker = worker
        self.epoch = 0
        self.rotate(token, lifetime=lifetime)

    def rotate(self, token, *, lifetime=3600):
        if (type(token) is not str or not TOKEN.fullmatch(token)
                or type(lifetime) is not int or not 1 <= lifetime <= 3600
                or (self.epoch and secrets.compare_digest(token, self._token))):
            raise ValueError("new_service_secret")
        self._token = token
        self._expiry = monotonic() + lifetime
        self.epoch += 1

    def check(self, epoch):
        if self.epoch != epoch or monotonic() >= self._expiry:
            raise fixture.Rejected("unauthenticated", 401)

    def authenticate(self, authorization, sans):
        self.check(self.epoch)
        if (sans != (("DNS", self.worker),) or not authorization.isascii()
                or not authorization.startswith("Bearer ") or not TOKEN.fullmatch(authorization[7:])):
            raise fixture.Rejected("unauthenticated", 401)
        if not secrets.compare_digest(authorization, "Bearer " + self._token):
            raise IncorrectBearer("unauthenticated", 401)
        return self.epoch


def headers(raw, identity, sans):
    """One HTTP/1.1 exchange per connection. No alternate framing, compression or upgrades."""
    bad = fixture.Rejected("invalid_request", 400)
    if len(raw) > HEADER_LIMIT or not raw.endswith(b"\r\n\r\n"):
        raise bad
    try:
        request, *lines = raw[:-4].decode("ascii").split("\r\n")
    except UnicodeDecodeError:
        raise bad from None
    if not 1 <= len(lines) <= 32:
        raise bad
    fields = {}
    for line in lines:
        name, sep, value = line.partition(":")
        name = name.lower()
        if (not sep or not re.fullmatch("[a-z0-9-]{1,64}", name) or name in fields
                or not re.fullmatch(r"[ -~]{0,2048}", value)):
            raise bad
        fields[name] = value.strip()
    epoch = identity.authenticate(fields.get("authorization", ""), sans)
    try:
        key = trace.correlation(fields.get(trace.HEADER.lower(), ""))
    except ValueError:
        raise fixture.Rejected("invalid_correlation", 400) from None
    route, _, version = request.rpartition(" ")
    if version != "HTTP/1.1" or route not in ROUTES:
        raise fixture.Rejected("not_found", 404)
    if (not fields.get("host") or not fields.keys() <= ALLOWED
            or fields.get("connection", "close").lower() not in ("close", "keep-alive")):
        raise bad
    text = fields.get("content-length", "" if route.startswith("POST") else "0")
    if not re.fullmatch(r"0|[1-9][0-9]{0,8}", text):
        raise bad
    length = int(text)
    if length > fixture.MAX_BODY:
        raise fixture.Rejected("payload_too_large", 413)
    if route.startswith("GET") and length:
        raise bad
    if route.startswith("POST"):
        if length == 0:
            raise bad
        if not re.fullmatch(r"application/json(?: *; *charset=utf-8)?",
                            fields.get("content-type", "").lower()):
            raise fixture.Rejected("media_type", 415)
    return Request(route, key, length, epoch)


def response(status, body, key):
    """The caller must pass a validated service response or a constant error."""
    content = fixture.encode(body)
    if len(content) > (16_384 if status == 200 else 1024):
        raise fixture.Rejected("unavailable", 503)
    challenge = "WWW-Authenticate: Bearer\r\n" if status == 401 else ""
    prefix = (f"HTTP/1.1 {status} {STATUS[status]}\r\nContent-Type: application/json\r\n"
              f"Content-Length: {len(content)}\r\n{trace.HEADER}: {trace.correlation(key)}\r\n"
              f"Cache-Control: private, no-store\r\n{challenge}Connection: close\r\n\r\n")
    return prefix.encode("ascii") + content


class Synthetic:
    """K05 test fixtures. Never issue a model or tool request."""

    def health(self):
        return {"model": fixture.ALIAS, "fixtures": len(fixture.FIXTURES), "synthetic": True}

    def validate(self, payload, result):
        value = fixture.verify(payload, fixture.encode(result))
        return type(value) is dict and bool(value)

    def prepare(self, payload):
        # Validate before admission. For this fixed mock the response is deterministic.
        result = fixture.complete(payload)

        async def generate():
            return result

        return generate


class Gateway:
    def __init__(self, identity, backend, *, waiting=0, timeout_ms=3000, client_scope=None):
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= trace.MAX_DURATION_MS:
            raise ValueError("deadline_bound")
        if isinstance(backend, Synthetic) and timeout_ms > 3000:
            raise ValueError("fixture_deadline")
        self.identity = identity
        self.client_scope = client_scope
        self.backend = backend
        self.gate = GenerationGate(waiting)
        self.traces = trace.Collector()
        self.observations = None
        self.timeout = timeout_ms / 1000
        self.connections = set()
        self.accepted = 0
        self.responses = 0
        self._drained = 0  # Length of the locally drained serial prefix, including denials.
        self.completed_ms = deque(maxlen=4096)

    def current(self, request):
        self.identity.check(request.epoch)
        if self.client_scope is not None:
            self.client_scope.check()

    def decode(self, raw):
        return fixture.decode(raw)

    def prepare(self, request, payload, deadline):
        return self.backend.prepare(payload)

    def accepting(self):
        return self.gate.has_capacity

    async def execute(self, request, reader, deadline):
        self.current(request)
        if not self.gate.ready:
            raise fixture.Rejected("unavailable", 503)
        if request.route.startswith("GET"):
            if request.route == "GET /ready" and not self.accepting():
                if request.observation is not None:
                    request.observation.busy = self.gate.ready and not self.gate.has_capacity
                raise fixture.Rejected("unavailable", 503)
            health = self.backend.health()
            if len(fixture.encode(health)) > 1024:
                raise fixture.Rejected("unavailable", 503)
            return health
        raw = await reader.readexactly(request.length)
        self.current(request)
        payload = self.decode(raw)
        admitted = fixture.encode(payload)
        operation = self.prepare(request, payload, deadline)

        async def dispatch():
            self.current(request)
            if fixture.encode(payload) != admitted:
                raise fixture.Rejected("unavailable", 503)
            result = await operation()
            try:
                # A validator may raise or withhold approval. Check both sides of the
                # decision and own the reply before another task can change it.
                encoded = fixture.encode(result)
                if (len(encoded) > 16_384 or fixture.encode(payload) != admitted
                        or self.backend.validate(payload, result) is not True
                        or fixture.encode(payload) != admitted or fixture.encode(result) != encoded):
                    raise ValueError("unverified_reply")
                return fixture.decode(encoded, 16_384)
            except MemoryError:
                raise
            except Exception:
                raise fixture.Rejected("unavailable", 503) from None

        # EOF cancels the admitted work. The gate owns its slot until backend cleanup.
        disconnected = asyncio.create_task(reader.read(1))
        generation = asyncio.create_task(self.gate.run(dispatch, deadline, observation=request.observation))
        try:
            done, _ = await asyncio.wait((disconnected, generation), return_when=asyncio.FIRST_COMPLETED)
            if disconnected in done:
                raise ConnectionAbortedError
            result = generation.result()
            self.completed_ms.append((result.queue_ms, result.service_ms))
            return result.value
        finally:
            for job in (disconnected, generation):
                if not job.done():
                    job.cancel()
            await asyncio.gather(disconnected, generation, return_exceptions=True)

    async def send(self, writer, status, data, key):
        writer.write(response(status, data, key))
        await writer.drain()

    def authorize(self, raw, session):
        sans = (session.getpeercert() or {}).get("subjectAltName", ())
        return headers(raw, self.identity, sans)

    async def handle(self, reader, writer):
        task = asyncio.current_task()
        if len(self.connections) >= 24:
            writer.close()
            return
        self.connections.add(task)
        loop = asyncio.get_running_loop()
        start = monotonic_ns()
        deadline = loop.time() + self.timeout
        key, stage, outcome = str(uuid4()), "execute", "unavailable"
        self.accepted += 1
        window = self.observations
        observation = window.begin() if window is not None else None
        started_reply = drained = False
        try:
            session = writer.get_extra_info("ssl_object")
            if session is None:
                return
            try:
                async with asyncio.timeout_at(deadline):
                    raw = await reader.readuntil(b"\r\n\r\n")
                    request = self.authorize(raw, session)
                    if self.client_scope is not None:
                        await self.client_scope.bind(session)
                    key = request.key
                    stage = "health" if request.route.startswith("GET") else "execute"
                    if observation is not None:
                        observation.bind(key, request.route)
                        request = replace(request, observation=observation)
                    result = await self.execute(request, reader, deadline)
                    self.current(request)
                    if loop.time() >= deadline:
                        raise TimeoutError
                    started_reply = True
                    await self.send(writer, 200, result, key)
                    # Bytes may already have reached the peer. A changed identity or
                    # expired window cannot confirm delivery or justify a second reply.
                    try:
                        self.current(request)
                    except fixture.Rejected:
                        outcome = "unavailable"
                        return
                    if loop.time() >= deadline:
                        raise TimeoutError
                    drained = True
                    outcome = "ok"
                    self.responses += 1
                    return
            except fixture.Rejected as exc:
                status, reason = exc.status, exc.code
                if type(status) is not int or type(reason) is not str or reason not in PUBLIC.get(status, ()):
                    status, reason = 503, "unavailable"
            except asyncio.LimitOverrunError:
                status, reason = 413, "payload_too_large"
            except TimeoutError:
                status, reason = 504, "deadline"
            except (ConnectionError, asyncio.IncompleteReadError, ssl.SSLError):
                outcome = "cancelled"
                return
            except MemoryError:
                self.gate.available(False)
                status, reason = 503, "unavailable"
            except Exception:
                status, reason = 503, "unavailable"
            outcome = OUTCOME.get(status, "invalid")
            # Never append a second HTTP reply to a partial success.
            if started_reply:
                return
            async with asyncio.timeout(0.1):
                await self.send(writer, status, {"error": reason}, key)
                drained = loop.time() < deadline
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        except (ConnectionError, ssl.SSLError, TimeoutError):
            pass
        finally:
            if drained and self.accepted == self._drained + 1:
                self._drained += 1
            elapsed = min(trace.MAX_DURATION_MS, (monotonic_ns() - start) // 1_000_000)
            span = trace.Span(key, stage, outcome, elapsed)
            self.traces.emit(span)
            if observation is not None:
                window.finish(observation, span)
            self.connections.discard(task)
            writer.close()

    def loopback(self, tls):
        return self._listen(tls, "127.0.0.1", 0, "127.0.0.1")

    @asynccontextmanager
    async def _listen(self, tls, address, port, peer):
        if (tls.verify_mode != ssl.CERT_REQUIRED or tls.minimum_version < ssl.TLSVersion.TLSv1_2
                or tls.protocol != ssl.PROTOCOL_TLS_SERVER):
            raise ValueError("mutual_tls_required")
        if (address, port, peer) != ("127.0.0.1", 0, "127.0.0.1"):
            private_pair(address, peer, port)
            if self.client_scope is None or not tls.verify_flags & ssl.VERIFY_X509_STRICT:
                raise ValueError("private_client_scope_required")

        closing = False

        async def restricted(reader, writer):
            # close() stops new TCP accepts, but a handshake already in flight
            # can deliver its first callback after the connection snapshot.
            remote = writer.get_extra_info("peername")
            if closing or not remote or remote[0] != peer:
                writer.close()
                return
            await self.handle(reader, writer)

        server = await asyncio.start_server(restricted, address, port, ssl=tls, backlog=24,
                                            ssl_handshake_timeout=1, ssl_shutdown_timeout=1,
                                            limit=HEADER_LIMIT)
        try:
            yield server.sockets[0].getsockname()[:2]
        finally:
            closing = True
            server.close()
            self.gate.stop()
            active = tuple(self.connections)
            for task in active:
                task.cancel()
            try:
                async with asyncio.timeout(TRANSPORT_DRAIN_SECONDS):
                    if active:
                        await asyncio.wait(active)
                    await server.wait_closed()
            except TimeoutError:
                raise RuntimeError("unconfirmed_transport_shutdown") from None
            finally:
                await self.gate.drain()
