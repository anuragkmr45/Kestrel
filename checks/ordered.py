"""MAC-K21-003. One ordered client for the frozen synthetic qualification.

The challenge is separate from the two worker transports. It gets no turn,
trace or reservation. Outside loopback the operator must bind a current,
independently verified runtime and a private endpoint. No CLI or API route.
"""

import asyncio
import secrets
from collections.abc import Callable
from contextlib import aclosing
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from time import monotonic
from uuid import UUID, uuid4

import httpx

from src.kestrel.adapters.inference.analysis import Runtime
from src.kestrel.adapters.inference.private import Client, Endpoint, Unavailable
from src.kestrel.http.contract import ROOT


def require(ok):
    if not ok:
        raise Unavailable("qualification_held")


def uuid4_text(value):
    try:
        return str(UUID(value, version=4)) == value
    except (TypeError, ValueError, AttributeError):
        return False


async def read_denial(reply, sent, turn):
    # An unauthenticated request gets the gateway's fresh error correlation.
    # Never adopt or export it. Match the exact wire profile of this trial.
    body = b'{"error":"unauthenticated"}'
    reference = reply.headers.get("x-correlation-id", "")
    expected = {
        "content-type": "application/json",
        "content-length": str(len(body)),
        "cache-control": "private, no-store",
        "connection": "close",
        "www-authenticate": "Bearer",
        "x-correlation-id": reference,
    }
    require(
        reply.status_code == 401
        and uuid4_text(reference)
        and reference not in (sent, str(turn))
        and len(reply.headers.raw) == len(expected)
        and dict(reply.headers) == expected
    )
    data = bytearray()
    async for chunk in reply.aiter_raw(chunk_size=1024):
        require(len(data) + len(chunk) <= len(body))
        data.extend(chunk)
    require(data == body)


@dataclass(frozen=True, repr=False)
class TrialGrant:
    endpoint: Endpoint
    runtime: Runtime
    current: Callable[[], bool]

    def check(self):
        require(
            type(self.endpoint) is Endpoint
            and type(self.runtime) is Runtime
            and type(self.runtime.run_id) is UUID
            and self.runtime.run_id.version == 4
            and self.current() is True
        )
        self.runtime.verify()
        require((self.runtime.expires_at - datetime.now(UTC)).total_seconds() <= 900)
        return self.runtime


class OrderedClient(Client):
    """One authorized correlation, no overlapping requests, no repair or retry."""

    def __init__(self, endpoint, identity, turn, *, tracer, grant: TrialGrant | None = None):
        require(type(turn) is UUID and turn.version == 4)
        if grant is None:
            require(endpoint.address == "127.0.0.1")
        else:
            require(type(grant) is TrialGrant and endpoint == grant.endpoint)
            grant.check()

        def current():
            if grant is not None:
                grant.check()
            credential = identity()
            if grant is not None:
                require(1 <= (credential.expires_at - datetime.now(UTC)).total_seconds() <= 900)
                grant.check()
            return credential

        super().__init__(endpoint, current, tracer=tracer)
        self._turn = turn
        self._original = current()
        self._phase = "new"
        with (ROOT / "eval/memory/v1/adapter.json").open("rb") as frozen:
            self._wire = frozen.read(476)
        require(
            len(self._wire) == 475
            and self._wire.endswith(b"\n")
            and sha256(self._wire).hexdigest()
            == "ca0863f4f41dc646362f1f368ae89f2678b41c853eae5ead818578bf1bf663cc"
        )

    @property
    def answered(self):
        return self._phase == "answered" and self.unsettled is None

    def take(self, phase):
        before, self._phase = self._phase, "held"
        require(before == phase)
        self._still_authorized(self._original)
        self._phase = "pending"

    async def challenge(self):
        self.take("new")
        wrong = "Bearer " + secrets.token_hex(32)
        sent = str(uuid4())
        require(
            sent != str(self._turn) and not secrets.compare_digest(wrong, self._original.authorization())
        )
        request = httpx.Request(
            "GET",
            self._origin + "/health",
            headers={
                "Authorization": wrong,
                "X-Correlation-ID": sent,
                "Accept-Encoding": "identity",
                "Accept": "application/json",
            },
            extensions={"timeout": httpx.Timeout(2.0, connect=1.0).as_dict()},
        )
        try:
            async with (
                asyncio.timeout(2),
                self._transport() as peer,
                aclosing(await peer.handle_async_request(request)) as response,
            ):
                await read_denial(response, sent, self._turn)
            self._still_authorized(self._original)
            require(self._phase == "pending")
        except (TimeoutError, httpx.HTTPError, OSError, Unavailable):
            raise Unavailable("qualification_held") from None
        self._phase = "denied"

    async def _call(self, budget, body, cutoff, parse):
        generating = body is not None
        self.take("healthy" if generating else "denied")
        require(
            budget.correlation == self._turn
            and budget.journal is not None
            and not budget.uncertain
            and budget.attempts == int(generating)
            and (not generating or body == self._wire[:-1])
        )
        result = await super()._call(budget, body, cutoff, parse)
        require(self._phase == "pending" and monotonic() < cutoff)
        self._phase = "answered" if generating else "healthy"
        return result

    async def _exchange(self, headers, body, cutoff):
        require(
            self._phase == "pending"
            and headers["X-Correlation-ID"] == str(self._turn)
            and secrets.compare_digest(headers["Authorization"], self._original.authorization())
        )
        try:
            data = await super()._exchange(headers, body, cutoff)
        except httpx.ConnectTimeout:
            # Treat a known connection failure as not sent, without retrying.
            raise httpx.ConnectError("qualification_held") from None
        except Unavailable as exc:
            if body is None and str(exc) == "unavailable":
                raise Unavailable("qualification_held") from None
            raise
        # This is inside the worker admission. An overlap after dispatch
        # must preserve the uncertain receipt and prevent publication.
        require(self._phase == "pending")
        return data
