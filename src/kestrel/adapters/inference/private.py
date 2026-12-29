"""R08 private service hop. Disabled until constructed by a trusted worker.

K05 fixture requests only. No URL, headers, response text or credentials from
the browser. No service can dispatch a tool through this transport.
"""

import asyncio
import hashlib
import ipaddress
import os
import re
import ssl
import stat
from collections.abc import Callable
from contextlib import aclosing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Protocol
from uuid import UUID

import httpx

from ...http.contract import WORKFLOW, decode, encode
from ...telemetry import Tracer
from .fixture import ALIAS, FIXTURES, Chat, Message, complete, read_fixture

LIMITS = WORKFLOW["limits"]
HEALTH = {"model": ALIAS, "fixtures": len(FIXTURES), "synthetic": True}


class Unavailable(RuntimeError):
    """Contains only a local, low-cardinality failure reason."""


def remaining(cutoff):
    seconds = cutoff - monotonic()
    if seconds <= 0:
        raise Unavailable("deadline")
    return seconds


@dataclass(frozen=True, slots=True)
class Credential:
    token: str = field(repr=False)
    expires_at: datetime

    def authorization(self):
        if (
            not isinstance(self.expires_at, datetime)
            or self.expires_at.tzinfo is None
            or self.expires_at <= datetime.now(UTC)
            or type(self.token) is not str
            or not re.fullmatch(r"[A-Za-z0-9._~-]{32,2048}", self.token)
        ):
            raise PermissionError("identity_unavailable")
        return "Bearer " + self.token


@dataclass(frozen=True, slots=True)
class Endpoint:
    """Operator-prepared IPv4 origin with a pinned private trust root. No DNS or proxy."""

    address: str
    port: int
    root: Path = field(repr=False)
    certificate: Path = field(repr=False)
    key: Path = field(repr=False)

    def __post_init__(self):
        addr = ipaddress.IPv4Address(self.address)
        allowed = ("127.0.0.1/32", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        if (
            not any(addr in ipaddress.ip_network(net) for net in allowed)
            or str(addr) != self.address
            or type(self.port) is not int
            or not 1 <= self.port <= 65535
        ):
            raise ValueError("private_endpoint_required")

    def revision(self):
        """Bind the in-memory TLS context to its three bounded local inputs."""
        revision = []
        for path in (self.root, self.certificate, self.key):
            if not path.is_absolute():
                raise PermissionError("unsafe_identity_path")
            info = path.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid not in {0, os.getuid()}
                or info.st_nlink != 1
                or not 0 < info.st_size <= 65536
                or info.st_mode & 0o022
                or path == self.key
                and (info.st_mode & 0o077 or info.st_uid != os.getuid())
            ):
                raise PermissionError("unsafe_identity_path")
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
                opened = os.fstat(handle.fileno())
                if not os.path.samestat(info, opened) or opened.st_ctime_ns != info.st_ctime_ns:
                    raise PermissionError("changed_identity")
                raw = handle.read(info.st_size + 1)
                if len(raw) != info.st_size or os.fstat(handle.fileno()).st_ctime_ns != info.st_ctime_ns:
                    raise PermissionError("changed_identity")
                revision.append(
                    (info.st_dev, info.st_ino, info.st_ctime_ns, hashlib.sha256(raw).digest())
                )
        return tuple(revision)

    def context(self):
        return self.bound_context()[0]

    def bound_context(self):
        before = self.revision()
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.hostname_checks_common_name = False
        tls.load_verify_locations(cafile=str(self.root))
        # A second trust anchor would silently admit another issuer on the same IP.
        if tls.cert_store_stats() != {"x509": 1, "x509_ca": 1, "crl": 0}:
            raise PermissionError("issuer_scope")
        tls.load_cert_chain(self.certificate, self.key, password=lambda: "")
        if self.revision() != before:
            raise PermissionError("changed_identity")
        return tls, before


class TransportLog(Protocol):
    def begin(self, generation: bool) -> UUID | None: ...
    def finish(self, key: UUID, outcome: str) -> None: ...


@dataclass(slots=True)
class TurnBudget:
    correlation: UUID
    deadline: float
    attempts: int = 0
    uncertain: bool = False
    journal: TransportLog | None = field(default=None, repr=False)
    answered: UUID | None = field(default=None, init=False)

    def __post_init__(self):
        if (
            not isinstance(self.correlation, UUID)
            or self.correlation.version != 4
            or type(self.attempts) is not int
            or not 0 <= self.attempts <= LIMITS["model_transport_attempts_per_turn"]
            or type(self.deadline) not in (int, float)
            or not 0 < self.deadline < float("inf")
        ):
            raise ValueError("invalid_transport_budget")

    def claim(self, generation: bool = False):
        if self.uncertain:
            raise Unavailable("reconciliation_required")
        if self.attempts >= LIMITS["model_transport_attempts_per_turn"]:
            raise Unavailable("attempts_exhausted")
        ticket = self.journal.begin(generation) if self.journal is not None else None
        if generation and self.journal is not None and not isinstance(ticket, UUID):
            raise Unavailable("admission_required")
        self.attempts += 1
        return ticket


class Client:
    """One trusted worker endpoint per pilot process. Quarantine uncertain generations."""

    def __init__(
        self, endpoint: Endpoint, identity: Callable[[], Credential], *, tracer: Tracer | None = None
    ):
        self._origin = f"https://{endpoint.address}:{endpoint.port}"
        self._endpoint = endpoint
        self._tls, self._revision = endpoint.bound_context()
        (issuer,) = self._tls.get_ca_certs()
        self._issuer_expiry = datetime.fromtimestamp(ssl.cert_time_to_seconds(issuer["notAfter"]), UTC)
        self._identity = identity
        self._tracer = tracer or Tracer()
        self._slot = asyncio.Lock()
        self._unsettled: UUID | None = None

    @property
    def unsettled(self):
        return self._unsettled

    def _check_tls(self):
        # A missing or replaced input retires this process-local channel.
        # Restoring the previous bytes must not revive a retired context.
        try:
            if self._revision is not None and self._endpoint.revision() == self._revision:
                return
        except OSError:
            pass
        self._revision = None
        raise Unavailable("identity_retired")

    def _still_authorized(self, original):
        # A changed operator route or bearer during an admitted call is not
        # evidence of rejection. Discard the reply and keep its reservation.
        try:
            current = self._identity()
            self._check_tls()
            if current == original and self._issuer_expiry > datetime.now(UTC):
                current.authorization()
                return
        except (OSError, TypeError, ValueError, Unavailable):
            pass
        raise Unavailable("identity_retired")

    @contextmanager
    def _admission(self, budget: TurnBudget, generation: bool, credential: Credential, cutoff: float):
        key = budget.claim(generation)
        if budget.journal is not None:
            # A durable reservation can block. Recheck before exposing any
            # input on this connection while non-issue is still certain.
            try:
                self._still_authorized(credential)
                remaining(cutoff)
            except BaseException:
                if generation:
                    budget.journal.finish(key, "not_sent")
                raise
        if not generation or budget.journal is None:
            yield None
            return
        budget.answered = None
        try:
            yield key
        except BaseException as error:
            if isinstance(error, (httpx.ConnectTimeout, httpx.ConnectError)):
                outcome = "not_sent"
            elif (
                isinstance(error, PermissionError)
                or isinstance(error, Unavailable)
                and str(error) == "capacity"
            ):
                outcome = "rejected"
            elif isinstance(error, Unavailable) and str(error) == "invalid_completion":
                outcome = "invalid"
            else:
                outcome = "unknown"
                budget.uncertain = True
                self._unsettled = budget.correlation
            try:
                budget.journal.finish(key, outcome)
            except Unavailable as exc:
                if outcome != "unknown" or str(exc) != "reconciliation_required":
                    raise
            raise
        else:
            budget.journal.finish(key, "answered")

    async def health(self, budget: TurnBudget):
        cutoff = min(budget.deadline, monotonic() + 3.0)

        def read_health(response):
            try:
                doc = decode(response, 1024)
            except ValueError:
                raise Unavailable("invalid_health") from None
            if doc != HEALTH or doc.get("synthetic") is not True:
                raise Unavailable("invalid_health")
            return doc

        return await self._call(budget, None, cutoff, read_health)

    async def fixture(self, budget: TurnBudget, key: str, *, max_tokens: int = 2048):
        cutoff = min(budget.deadline, monotonic() + 3.0)
        if (
            type(key) is not str
            or key not in FIXTURES
            or type(max_tokens) is not int
            or not 1 <= max_tokens <= 2048
        ):
            raise ValueError("unapproved_fixture")
        chat = Chat(model=ALIAS, messages=[Message(role="user", content=key)], max_tokens=max_tokens)
        complete(chat)  # input and output budgets before any network or slot
        if self._unsettled or budget.uncertain:
            raise Unavailable("reconciliation_required")
        if self._slot.locked():
            raise Unavailable("capacity")

        def read(raw):
            try:
                return read_fixture(chat, raw)
            except ValueError as exc:
                if str(exc) == "malformed_json":
                    # A peer can close a connection-delimited response in mid-JSON.
                    raise Unavailable("incomplete") from None
                raise Unavailable("invalid_completion") from None

        async with self._slot:
            return await self._call(budget, encode(chat.model_dump(), 6144), cutoff, read)

    async def _call(self, budget, body, cutoff, parse):
        generation = body is not None
        issued = False

        def quarantine():
            if generation and issued:
                budget.uncertain = True
                self._unsettled = budget.correlation

        try:
            # Cancellation is cooperative. Also fence synchronous work that
            # can run past the deadline without yielding to the event loop.
            async with asyncio.timeout(remaining(cutoff)):
                for attempt in range(LIMITS["model_attempts_per_call"]):
                    remaining(cutoff)
                    credential = self._identity()
                    self._check_tls()
                    headers = {
                        "Authorization": credential.authorization(),
                        "X-Correlation-ID": str(budget.correlation),
                        "Accept-Encoding": "identity",
                        "Accept": "application/json",
                    }
                    if generation:
                        headers["Content-Type"] = "application/json"
                    # Never refresh the original deadline on a retry or rotation.
                    expiry = min(credential.expires_at, self._issuer_expiry)
                    cutoff = min(cutoff, monotonic() + (expiry - datetime.now(UTC)).total_seconds())
                    remaining(cutoff)
                    try:
                        with self._admission(budget, generation, credential, cutoff) as ticket:
                            remaining(cutoff)
                            issued = True
                            with self._tracer.worker(
                                budget.correlation, "execute" if generation else "resolve"
                            ):
                                async with asyncio.timeout(remaining(cutoff)):
                                    raw = await self._exchange(headers, body, cutoff)
                                remaining(cutoff)
                                result = parse(raw)
                                self._still_authorized(credential)
                                remaining(cutoff)
                            # A synchronous observer can overlap withdrawal. While
                            # the reservation is open, keep that outcome uncertain.
                            self._still_authorized(credential)
                            remaining(cutoff)
                            issued = False
                        if ticket is not None:
                            # A completed receipt records delivery. It cannot
                            # grant use if authority changed during commit.
                            self._still_authorized(credential)
                        remaining(cutoff)
                        if ticket is not None:
                            budget.answered = ticket
                        return result
                    except httpx.ConnectTimeout:
                        issued = False  # No connection and hence no application request.
                        if attempt + 1 == LIMITS["model_attempts_per_call"]:
                            raise Unavailable("connect_deadline") from None
                    except httpx.ConnectError:
                        raise Unavailable("transport_denied") from None
                    except Unavailable as error:
                        if str(error) in {
                            "incomplete",
                            "invalid_correlation",
                            "identity_retired",
                            "deadline",
                            "unexpected_status",
                            # The gateway can withdraw a response after a
                            # generation was admitted. A 503 cannot prove
                            # non-dispatch, including in the fixture client.
                            "unavailable",
                        }:
                            quarantine()
                        issued = False
                        if (
                            generation
                            or str(error) != "unavailable"
                            or attempt + 1 == LIMITS["model_attempts_per_call"]
                        ):
                            raise
                    await asyncio.sleep(0.025)
        except asyncio.CancelledError:
            quarantine()
            raise
        except (TimeoutError, httpx.TimeoutException):
            quarantine()
            raise Unavailable("deadline") from None
        except (httpx.HTTPError, ssl.SSLError):
            quarantine()
            raise Unavailable("incomplete") from None
        raise Unavailable("attempts_exhausted")

    def _transport(self):
        return httpx.AsyncHTTPTransport(
            verify=self._tls,
            trust_env=False,
            retries=0,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=0),
        )

    async def _exchange(self, headers, body, cutoff):
        # The bare transport has no cookie jar, implicit redirects or URL access log.
        async with self._transport() as transport:
            generation = body is not None
            path = "/v1/chat/completions" if generation else "/health"
            seconds = remaining(cutoff)
            timeout = httpx.Timeout(seconds, connect=min(1.0, seconds))
            request = httpx.Request(
                "POST" if generation else "GET",
                self._origin + path,
                content=body,
                headers=headers,
                extensions={"timeout": timeout.as_dict()},
            )
            remaining(cutoff)
            async with aclosing(await transport.handle_async_request(request)) as res:
                remaining(cutoff)
                if res.status_code in (401, 403):
                    raise PermissionError("service_denied")
                if res.status_code != 200:
                    raise Unavailable(
                        {429: "capacity", 503: "unavailable", 504: "deadline"}.get(
                            res.status_code, "unexpected_status"
                        )
                    )
                if res.headers.get_list("x-correlation-id") != [headers["X-Correlation-ID"]]:
                    raise Unavailable("invalid_correlation")
                if (
                    res.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    != "application/json"
                    or res.headers.get("content-encoding", "identity").lower() != "identity"
                    or "set-cookie" in res.headers
                ):
                    raise Unavailable("incomplete")
                cap = 16384 if generation else 1024
                length = res.headers.get("content-length")
                if length is not None and (not re.fullmatch("[0-9]{1,6}", length) or int(length) > cap):
                    raise Unavailable("incomplete")
                data = bytearray()
                async for chunk in res.aiter_raw(chunk_size=2048):
                    if len(data) + len(chunk) > cap:
                        raise Unavailable("incomplete")
                    data.extend(chunk)
                return bytes(data)
