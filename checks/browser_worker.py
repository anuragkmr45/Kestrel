"""Private, isolated QA worker for the exact MAC-K21-002 browser follow-up.

The worker has no network interface or service credentials. A foreground
operator in this same disposable container passes one fixed-shape request at
a time over its private exec streams. It cannot supply text, SQL, an endpoint,
a model input or a command. The deployment never registers this module.
"""

import asyncio
import os
import re
import select
import socket
import sys
from base64 import b64decode
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import UUID

from checks.model_meter import FROZEN
from src.kestrel.adapters.inference.analysis import AnalysisClient, Runtime
from src.kestrel.adapters.inference.private import Unavailable, remaining
from src.kestrel.http.contract import decode, encode
from src.kestrel.worker.model import ModelRoute, Reservation

PIN = "ca0863f4f41dc646362f1f368ae89f2678b41c853eae5ead818578bf1bf663cc"
FOLDER = Path("/tmp/kestrel-period")
ADDRESS = str(FOLDER / "operator")
REPLY = 22528


def require(condition):
    if not condition:
        raise Unavailable("browser_pair_held")


def exchange(frame, seconds):
    """One bounded exchange. A lost connection can never cause a resend."""
    request = encode(frame, 512)
    stop = monotonic() + seconds
    try:
        with socket.socket(socket.AF_UNIX) as peer:
            peer.settimeout(remaining(stop))
            peer.connect(ADDRESS)
            peer.settimeout(remaining(stop))
            peer.sendall(request + b"\n")
            peer.shutdown(socket.SHUT_WR)
            reply = bytearray()
            while True:
                peer.settimeout(remaining(stop))
                data = peer.recv(REPLY + 1 - len(reply))
                if not data:
                    break
                reply.extend(data)
                require(len(reply) <= REPLY)
        frame = decode(bytes(reply), REPLY)
        require(type(frame) is dict and set(frame) == {"for", "data"} and type(frame["data"]) is str)
        require(frame["for"] == sha256(request).hexdigest())
        raw = b64decode(frame["data"], validate=True)
        require(0 < len(raw) <= 16384)
        return raw
    except (TimeoutError, ValueError, OSError):
        raise Unavailable("broker_lost") from None


class Channel:
    """One application turn. Keep the durable journal in the real worker."""

    def __init__(self, lease, send=exchange, *, tracer=None):
        self.tracer = tracer
        self.lease = lease
        self.send = send
        self._slot = asyncio.Lock()
        self.unsettled = None
        self.ticket = None
        self.phase = "new"
        self.runtime = None

    def frame(self, action):
        return {"action": action, "turn": str(self.lease.turn_id), "key": str(self.lease.correlation)}

    def observe(self):
        require(self.phase != "held" and self.lease.deadline > datetime.now(UTC))
        try:
            info = decode(self.send(self.frame("authority"), 2), 1024)
            require(type(info) is dict and set(info) == {"run", "expires", "identity"})
            require(type(info["identity"]) is list and len(info["identity"]) == 4)
            run = UUID(info["run"])
            stop = datetime.fromisoformat(info["expires"])
            current = Runtime(*info["identity"], stop, run)
            current.verify()
            require(
                0 < (stop - datetime.now(UTC)).total_seconds() <= 900
                and run.version == 4
                and str(run) == info["run"]
                and len({self.lease.correlation, self.lease.turn_id, run}) == 3
                and self.runtime in (None, current)
            )
            self.runtime = current
            return current
        except (ValueError, AttributeError, KeyError, TypeError, OSError, Unavailable):
            self.phase = "held"
            raise Unavailable("browser_authority") from None

    def reserve(self, record):
        require(self.phase == "reserving" and self.ticket is None)
        runtime = self.observe()
        require(
            type(record) is Reservation
            and record
            == Reservation(
                record.challenge, self.lease.correlation, runtime.run_id, 2, runtime.model_revision
            )
            and type(record.challenge) is UUID
            and record.challenge.version == 4
            and record.challenge not in (record.correlation, record.run_id, self.lease.turn_id)
        )
        self.ticket = record.challenge
        return True

    async def _call(self, budget, body, cutoff, parse):
        if self.tracer is None:
            return await self._exchange(budget, body, cutoff, parse)
        with self.tracer.worker(budget.correlation, "resolve" if body is None else "execute"):
            return await self._exchange(budget, body, cutoff, parse)

    async def _exchange(self, budget, body, cutoff, parse):
        generation = body is not None
        before, self.phase = self.phase, "held"
        require(
            before == ("healthy" if generation else "new")
            and budget.correlation == self.lease.correlation
            and not budget.uncertain
            and budget.attempts == int(generation)
            and budget.journal is not None
            and self.runtime is not None
        )
        if generation:
            require(type(body) is bytes and len(body) == 474 and sha256(body + b"\n").hexdigest() == PIN)
        self.phase = "reserving"
        remaining(cutoff)
        key = budget.claim(generation)
        issued = False
        outcome = "not_sent"
        try:
            require(self.ticket == key and generation == (key is not None))
            self.phase = "authorized"
            runtime = self.observe()
            request = self.frame("generate" if generation else "health") | {"run": str(runtime.run_id)}
            if generation:
                request.update(attempt=str(key), digest=PIN)
            async with asyncio.timeout(remaining(cutoff)):
                issued = True
                raw = await asyncio.to_thread(self.send, request, remaining(cutoff))
                remaining(cutoff)
                self.observe()
                remaining(cutoff)
                try:
                    value = parse(raw)
                except Unavailable as exc:
                    if str(exc) == "invalid_completion":
                        outcome = "invalid"
                        raise Unavailable("browser_invalid") from None
                    raise
                self.observe()
                remaining(cutoff)
        except BaseException as exc:
            self.phase = "held"
            if generation:
                if issued and outcome != "invalid":
                    outcome = "unknown"
                    budget.uncertain = True
                    self.unsettled = budget.correlation
                budget.journal.finish(key, outcome)
            if isinstance(exc, TimeoutError):
                raise Unavailable("deadline") from None
            raise
        if generation:
            self.phase = "held"
            try:
                budget.journal.finish(key, "answered")
            except BaseException:
                budget.uncertain = True
                self.unsettled = budget.correlation
                raise
            budget.answered = key
        self.phase = "complete" if generation else "healthy"
        return value


class BrowserRoute:
    """Single generation slot. Never substitute a local result for a failed live call."""

    eligible = staticmethod(ModelRoute.eligible)

    def __init__(self, owners, tracer=None):
        self.tracer = None if tracer is None else tracer.component("inference")
        self.owners = frozenset(owners)
        self.used = set()
        self.lock = Lock()

    def propose(self, jobs, warehouse, lease, cancel):
        owner = lease.actor.tenant_id, lease.actor.principal_id
        with self.lock:
            require(owner in self.owners and owner not in self.used)
            self.used.add(owner)
        require(lease.phase == "running" and lease.attempt == 1)
        with jobs.locked(lease) as (_, row):
            require(row["expected_version"] == 1)
        channel = Channel(lease, tracer=self.tracer)
        client = AnalysisClient(channel, channel.observe, FROZEN)
        return ModelRoute(lambda: client, channel.reserve).propose(jobs, warehouse, lease, cancel)


def attach():
    """Foreground docker exec only. No TTY, IP listener, output logs or inherited identity."""
    require(not sys.stdin.isatty() and not sys.stdout.isatty())
    FOLDER.mkdir(mode=0o700)
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(ADDRESS)
        listener.listen(1)
        sys.stdout.buffer.write(b"attached\n")
        sys.stdout.buffer.flush()
        stop = monotonic() + 300
        for _ in range(1024):
            ready, _, _ = select.select([listener, sys.stdin], [], [], remaining(stop))
            if sys.stdin in ready:
                require(sys.stdin.buffer.read(1) == b"")
                return
            require(listener in ready)
            stream, _ = listener.accept()
            with stream:
                stream.settimeout(min(2, remaining(stop)))
                with stream.makefile("rb") as frames:
                    message = frames.readline(514)
                    require(message.endswith(b"\n") and len(message) <= 513 and frames.read(1) == b"")
                require(encode(decode(message[:-1], 512), 512) + b"\n" == message)
                sys.stdout.buffer.write(message)
                sys.stdout.buffer.flush()
                ready, _, _ = select.select([sys.stdin], [], [], min(16, remaining(stop)))
                require(ready)
                reply = sys.stdin.buffer.readline(REPLY + 2)
                require(reply.endswith(b"\n") and 1 < len(reply) <= REPLY + 1)
                stream.sendall(reply[:-1])
        raise Unavailable("broker_limit")


def main():
    from apps import runtime
    from checks.identities import INDIA, TENANT
    from src.kestrel.deployment import require_runtime

    os.umask(0o077)
    require_runtime(11002)
    require(
        re.fullmatch("kestrel-qa-[0-9a-f]{16}", os.environ.get("KESTREL_QA_PROJECT", ""))
        and os.environ.get("KESTREL_DATA_CLASS") == "synthetic_only"
        and os.environ.get("KESTREL_ENVIRONMENT") == "development"
        and os.environ.get("KESTREL_RUNTIME") == "compose_synthetic"
        and runtime.mode() == "paired-qa"
        and not runtime.SOCKET.exists()
    )
    if sys.argv[1:] == ["attach"]:
        attach()
    else:
        require(sys.argv[1:] == ["worker"])
        from apps.qa_load import owners

        allowed = owners() or ((TENANT, INDIA),)
        asyncio.run(runtime.serve_worker(route=lambda tracer: BrowserRoute(allowed, tracer)))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - never put private worker or stream data in container logs.
        raise SystemExit("Private browser pairing held") from None
