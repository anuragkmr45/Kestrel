"""MAC-RESIDENT-002. Control frames for the dedicated development operator only.

The authenticated forced channel and issuer live outside the checkout. No HTTP listener,
credential storage, model prompts or administrative actions belong here.
"""

import asyncio
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import monotonic
from uuid import UUID

from apps.interactive.wire import receipt_bytes
from checks.ordered import require, uuid4_text
from checks.paired_model import observation
from src.kestrel.adapters.inference.analysis import BASELINE
from src.kestrel.http.contract import decode, encode

# GPU-RELIABILITY-004. The new resident opener must match the peer's exact policy.
# In order, LF-normalize catalogue_scope, plan_labels, plan_periods, plan_constraints
# and dynamic_plan, then hash their bytes joined with one NUL per boundary.
RESIDENT_POLICY = "b5b6977a52c5fd326f1d1d29042c4dc0311ac6fc11c23f5bf17b62d3ecfeb584"


def moment(value):
    require(type(value) is str)
    parsed = datetime.fromisoformat(value)
    require(parsed.utcoffset() == timedelta(0) and parsed.isoformat() == value)
    return parsed


def expect(doc, action, *fields):
    require(type(doc) is dict and set(doc) == {"op", *fields} and doc["op"] == action)
    if "epoch" in fields:
        require(type(doc["epoch"]) is int and doc["epoch"] > 0)


class Window:
    """Bound elapsed and calendar time independently. A clock change cannot rearm a lease."""

    def __init__(self, ceiling, *, utc=None, tick=monotonic):
        self.utc = utc or (lambda: datetime.now(UTC))
        self.tick = tick
        self.start = None
        self.end = None
        self.ceiling = ceiling
        now = self.utc()
        self.validation = min(ceiling - timedelta(hours=6), now + timedelta(minutes=20))
        require(90 < (self.validation - now).total_seconds() <= 1200)
        self.limit = self.tick() + (self.validation - now).total_seconds()

    def remaining(self):
        return min(
            self.limit - self.tick(), ((self.end or self.validation) - self.utc()).total_seconds()
        )

    def arm(self, reply, epoch):
        expect(reply, "active", "epoch", "start", "end")
        start, end = moment(reply["start"]), moment(reply["end"])
        now = self.utc()
        require(
            self.start is None
            and self.remaining() > 0
            and reply["epoch"] == epoch
            and abs((start - now).total_seconds()) <= 30
            and start <= self.validation
            and end - start == timedelta(hours=6)
            and end <= self.ceiling
        )
        self.limit = self.tick() + min(21600, (end - now).total_seconds())
        self.start, self.end = start, end


class Ledger:
    """Constant-space transcript. Unique correlations are also enforced in PostgreSQL."""

    def __init__(self):
        self.digest = sha256()
        self.count = 0
        self.rejected = 0
        self.last = (0, 0, 0)
        self.previous = None

    def add(self, correlation, *, rejected=False):
        require(type(rejected) is bool and (not rejected or self.count >= 2))
        require(uuid4_text(correlation) and correlation != self.previous)
        self.previous = correlation
        self.digest.update(receipt_bytes(correlation, rejected=rejected))
        self.count += 1
        self.rejected += int(rejected)

    def reconcile(self, response, run, epoch, *, idle):
        expect(
            response,
            "pong",
            "epoch",
            "run_id",
            "health",
            "dispatches",
            "successes",
            "idle",
            "pairs_sha256",
        )
        require(
            response["run_id"] == str(run)
            and response["epoch"] == epoch
            and type(response["idle"]) is bool
        )
        counts = tuple(response[k] for k in ("health", "dispatches", "successes"))
        require(all(type(x) is int and x >= prev for x, prev in zip(counts, self.last, strict=True)))
        health, dispatches, completed = counts
        require(
            0 <= completed <= dispatches <= health <= self.count + 1
            and health - completed <= 1
            and re.fullmatch("[0-9a-f]{64}", response["pairs_sha256"])
        )
        if idle:
            require(
                response["idle"]
                and counts == (self.count,) * 3
                and response["pairs_sha256"] == self.digest.hexdigest()
            )
        self.last = counts


class Control:
    """One validated exchange at a time. A failed exchange is never retried."""

    def __init__(self, stream, opener, window, permitted):
        expect(opener, "open", "csr", "run_id", "runtime", "sampler_sha256", "utc")
        require(
            abs((moment(opener["utc"]) - window.utc()).total_seconds()) <= 30
            and uuid4_text(opener["run_id"])
            and opener["sampler_sha256"] == RESIDENT_POLICY
            and type(opener["csr"]) is str
            and 0 < len(opener["csr"]) <= 2048
        )
        self.run = UUID(opener["run_id"])
        fields = ("model_revision", "tokenizer_sha256", "template_blob", "engine")
        self.record = {"run_id": str(self.run), **dict(zip(fields, BASELINE, strict=True))}
        require(self.record == opener["runtime"])
        self.stream = stream
        self.window = window
        self.permitted = permitted
        self.guard = asyncio.Lock()
        self.ledger = Ledger()
        self.epoch = 0
        self.active = True
        self.last_beat = window.tick()
        self.observation = None
        self.committed = False

    def current(self):
        return (
            self.active
            and self.window.remaining() > 0
            and self.window.tick() - self.last_beat < 55
            and self.permitted()
        )

    def transfer(self, request):
        payload = encode(request, 32767) + b"\n"
        self.stream.write(payload)
        self.stream.flush()
        reply = self.stream.readline(32769)
        require(0 < len(reply) <= 32768 and reply.endswith(b"\n"))
        return decode(reply[:-1], 32767)

    async def one(self, request):
        require(self.current())
        try:
            reply = await asyncio.wait_for(
                asyncio.to_thread(self.transfer, request), timeout=45 if request["op"] == "issue" else 12
            )
        except BaseException:
            self.active = False
            raise
        require(self.current())
        return reply

    async def issue(self, bundle, expires):
        async with self.guard:
            now = self.window.utc()
            remaining = (expires - now).total_seconds()
            require(25 < remaining <= 900 and expires <= (self.window.end or self.window.ceiling))
            if self.epoch:
                require(self.observation.expires_at > now)
                await self._ping(True)
            self.epoch += 1
            reply = await self.one(
                {"op": "issue", "epoch": self.epoch, "bundle": bundle, "utc": now.isoformat()}
            )
            expect(reply, "online", "epoch", "run_id", "expires_at")
            require(
                reply["epoch"] == self.epoch
                and reply["run_id"] == str(self.run)
                and moment(reply["expires_at"]) == expires
            )
            self.observation = observation(
                encode({**self.record, "expires_at": expires.isoformat()}, 2048), trusted_run=self.run
            )
            self.last_beat = self.window.tick()
            return self.observation

    async def _ping(self, idle):
        require(self.epoch >= 1)
        reply = await self.one({"op": "ping", "epoch": self.epoch})
        self.ledger.reconcile(reply, self.run, self.epoch, idle=idle)
        self.last_beat = self.window.tick()

    async def ping(self, *, idle=False):
        async with self.guard:
            await self._ping(idle)

    async def rejected(self, correlation, position, epoch):
        """Confirm the same settled terminal response on the independent control channel."""
        async with self.guard:
            require(
                self.committed
                and self.window.end
                and self.current()
                and type(epoch) is int
                and epoch == self.epoch
                and type(position) is int
                and position == self.ledger.count + 1
                and position > 2
            )
            self.ledger.add(correlation, rejected=True)
            try:
                await self._ping(True)
                require(self.current())
            except BaseException:
                self.active = False
                raise

    async def commit(self, proof):
        async with self.guard:
            require(
                not self.committed
                and self.ledger.count == 2
                and not self.ledger.rejected
                and self.epoch == 2
                and set(proof) == {"browser", "sql", "follow_up", "reopened"}
                and all(x is True for x in proof.values())
            )
            await self._ping(True)
            self.committed = True
            reply = await self.one(
                {
                    "op": "commit",
                    "epoch": self.epoch,
                    "successes": 2,
                    "pairs_sha256": self.ledger.digest.hexdigest(),
                    **proof,
                }
            )
            self.window.arm(reply, self.epoch)
            self.last_beat = self.window.tick()

    async def revoke(self):
        async with self.guard:
            require(self.epoch > 0)
            reply = await self.one({"op": "revoke", "epoch": self.epoch})
            self.active = False
            expect(reply, "stopping", "epoch")
            require(reply["epoch"] == self.epoch)
