"""One approved development health probe and at most one pinned request.

The application owns admission and deadlines. Callers retain the per-run
one-shot claim separately. No public endpoint, registration or retry.
"""

import secrets
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

import httpx

from checks.ordered import TrialGrant, require
from src.kestrel.adapters.inference.private import Client, Credential, Unavailable
from src.kestrel.http.contract import decode
from src.kestrel.telemetry import Tracer


class SingleTurn(Client):
    def __init__(self, grant, identity, correlation, *, request_digest):
        require(type(grant) is TrialGrant and type(correlation) is UUID and correlation.version == 4)
        self.runtime = grant.check()
        require(self.runtime.run_id != correlation)

        def current():
            require(grant.check() == self.runtime)
            value = identity()
            require(
                type(value) is Credential
                and 1 <= (value.expires_at - datetime.now(UTC)).total_seconds() <= 900
                and grant.check() == self.runtime
            )
            return value

        self._spans = []
        super().__init__(grant.endpoint, current, tracer=Tracer(self._spans.append))
        self.original = current()
        self.correlation = correlation
        require(request_digest is None or type(request_digest) is bytes and len(request_digest) == 32)
        self._pin = request_digest
        self.probe_only = request_digest is None
        self.phase = "new"
        self.returned = False

    def observed(self, *expected):
        return len(self._spans) == len(expected) and all(
            (event["correlation_id"], event["stage"], event["outcome"])
            == (str(self.correlation), stage, outcome)
            for event, (stage, outcome) in zip(
                (decode(line.encode(), 256) for line in self._spans), expected, strict=True
            )
        )

    async def _call(self, budget, body, cutoff, parse):
        generation = body is not None
        prior, self.phase = self.phase, "held"
        require(
            prior == ("healthy" if generation else "new")
            and budget.correlation == self.correlation
            and not budget.uncertain
            and budget.attempts == int(generation)
            and (budget.journal is None) == self.probe_only
        )
        if generation:
            require(
                not self.probe_only
                and type(body) is bytes
                and 0 < len(body) <= 32768
                and sha256(body + b"\n").digest() == self._pin
            )
        self._still_authorized(self.original)
        self.phase = "pending"
        try:
            value = await super()._call(budget, body, cutoff, parse)
            require(self.phase == "sent")
        except BaseException:
            self.phase = "held"
            raise
        self.phase = "complete" if generation or self.probe_only else "healthy"
        return value

    async def _exchange(self, headers, body, cutoff):
        require(
            self.phase == "pending"
            and headers["X-Correlation-ID"] == str(self.correlation)
            and secrets.compare_digest(headers["Authorization"], self.original.authorization())
        )
        self.phase = "sent"
        try:
            raw = await super()._exchange(headers, body, cutoff)
        except httpx.ConnectTimeout:
            raise httpx.ConnectError("trial_held") from None
        except Unavailable as exc:
            if body is None and str(exc) == "unavailable":
                raise Unavailable("trial_held") from None
            raise
        if body is not None:
            self.returned = True
            return self._received(raw)
        return raw

    def _received(self, raw):
        """Default closed. Only the approved evaluation caller consumes replies."""
        raise Unavailable("unapproved_delivery")
