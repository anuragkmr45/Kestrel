"""MAC-K24-002/003 CPU rehearsal and wire checks. No live evidence or operator authority."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import os
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
from uuid import UUID, uuid4

from deploy.windows import fixture, gateway, loopback_client, r08_probe, stage_model, trace

# Only a synthetic command ID crosses the pipe. The child remains alive until the parent closes input.
WORK = """
import sys
from uuid import uuid4
print(uuid4().hex, flush=True)
command = sys.stdin.buffer.readline(34)
if command:
    sys.stdout.buffer.write(command)
    sys.stdout.buffer.flush()
    if sys.stdin.buffer.readline(1):
        raise SystemExit(2)
"""


def external_id(internal):
    value = UUID(internal)
    if value.version != 4 or value.hex != internal:
        raise ValueError("invalid_test_id")
    return str(value)


@dataclass(frozen=True, repr=False)
class Reservation:
    """Private synthetic fields only. Lease, tenant and turn stay on the Mac."""
    attempt: str
    correlation: str
    ordinal: int
    worker: str
    revision: str

    def bind(self, current_run, command):
        for key in (self.attempt, self.correlation, self.worker):
            trace.correlation(key)
        if (type(self.ordinal) is not int or not 1 <= self.ordinal <= 6
                or self.worker != external_id(current_run) or self.revision != stage_model.PIN["revision"]
                or len({self.attempt, self.correlation, self.worker, external_id(command)}) != 4):
            raise ValueError("unbound_admission")
        return dict(asdict(self), command=external_id(command))


IDENTIFIERS = ("challenge", "correlation", "original", "command", "replacement", "proof")
FENCES = ("process_exited", "container_absent", "no_survivor", "device_idle", "route_disabled", "sender_fenced")
TIMES = ("admitted_at", "withdrawn_at", "drained_at", "stopped_at", "idle_at", "restarted_at", "checked_at")
SHAPE = set(IDENTIFIERS + FENCES + TIMES + ("model_revision", "transport", "admissions", "active", "queued"))


class RetirementShape(unittest.TestCase):
    """Private shape compatibility only. Fixed past dates, no operator, no real proof."""

    def setUp(self):
        run = uuid4().hex
        reservation = Reservation(str(uuid4()), str(uuid4()), 2, external_id(run), stage_model.PIN["revision"])
        self.binding = reservation.bind(run, uuid4().hex)
        self.start = datetime(2000, 1, 1, tzinfo=UTC)
        stamps = {field: (self.start + timedelta(seconds=i)).isoformat() for i, field in enumerate(TIMES)}
        self.doc = {
            "challenge": self.binding["attempt"], "correlation": self.binding["correlation"],
            "original": self.binding["worker"], "command": self.binding["command"],
            "replacement": external_id(uuid4().hex), "proof": str(uuid4()),
            "model_revision": self.binding["revision"], "transport": self.binding["ordinal"],
            "admissions": 1, "active": 0, "queued": 0, **dict.fromkeys(FENCES, True), **stamps,
        }

    def check_wire(self, raw):
        doc = fixture.decode(raw, 4096)
        if set(doc) != SHAPE or len({trace.correlation(doc[k]) for k in IDENTIFIERS}) != 6:
            raise ValueError("fields")
        if any(doc[k] is not True for k in FENCES):
            raise ValueError("incomplete")
        if (any(type(doc[k]) is not int for k in ("transport", "admissions", "active", "queued"))
                or not 1 <= doc["transport"] <= 6 or (doc["admissions"], doc["active"], doc["queued"]) != (1, 0, 0)):
            raise ValueError("counters")
        bound = dict(attempt=doc["challenge"], correlation=doc["correlation"], worker=doc["original"],
                     command=doc["command"], ordinal=doc["transport"], revision=doc["model_revision"])
        if bound != self.binding:
            raise ValueError("binding")
        if any(type(doc[k]) is not str for k in TIMES):
            raise ValueError("time")
        times = [datetime.fromisoformat(doc[k]) for k in TIMES]
        if (any(t.utcoffset() != timedelta() for t in times)
                or times != sorted(times) or times[4] >= times[5]):
            raise ValueError("timeline")
        return times

    def test_private_mapping_and_exact_bytes(self):
        raw = fixture.encode(self.doc)
        checked = self.check_wire(raw)
        self.assertEqual(len(checked), 7)
        self.assertEqual(len(SHAPE), 24)
        padded = raw.ljust(4096)
        self.assertEqual(self.check_wire(padded), checked)
        self.assertFalse(sha256(raw).digest() == sha256(padded).digest())
        for invalid in (padded + b" ", b'{"active":0,' + raw[1:], raw + b"\xff", raw + raw):
            with self.assertRaises(ValueError):
                self.check_wire(invalid)
        for key in SHAPE:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                self.check_wire(fixture.encode({k: v for k, v in self.doc.items() if k != key}))

    def test_ambiguity_and_rebinding_are_held(self):
        for key in IDENTIFIERS:
            for bad in (self.doc["proof" if key != "proof" else "command"], uuid4().hex, str(UUID(int=0))):
                with self.subTest(identifier=key), self.assertRaises(ValueError):
                    self.check_wire(fixture.encode(self.doc | {key: bad}))
        for key in FENCES:
            for bad in (False, 1):
                with self.subTest(fence=key), self.assertRaises(ValueError):
                    self.check_wire(fixture.encode(self.doc | {key: bad}))
        for field in ("original", "challenge", "correlation", "command"):
            with self.subTest(unbound=field), self.assertRaises(ValueError):
                self.check_wire(fixture.encode(self.doc | {field: str(uuid4())}))
        for change in (dict(transport=1), dict(transport=True), dict(transport=7), dict(admissions=True),
                       dict(admissions=2), dict(active=False), dict(queued=1), dict(active=1),
                       dict(model_revision="0" * 40), dict(issuer="self"), dict(clock_verified=True),
                       dict(checked_at=1), dict(checked_at="2000-01-01T00:00:06"),
                       dict(idle_at=self.doc["restarted_at"])):
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                self.check_wire(fixture.encode(self.doc | change))
        for left, right in zip(TIMES, TIMES[1:]):
            with self.subTest(inversion=left), self.assertRaises(ValueError):
                self.check_wire(fixture.encode(self.doc | {left: self.doc[right], right: self.doc[left]}))

    def test_freshness_at_settlement(self):
        # Separate synthetic operator clock and probe. The receipt cannot assert either.
        *_, restarted, checked = self.check_wire(fixture.encode(self.doc))
        second = timedelta(seconds=1)
        probe = checked - second / 2
        expires = checked + 60 * second

        def fresh(now, seen=probe, until=expires, clocks_agree=True):
            return (clocks_agree is True and restarted <= seen <= now and checked <= now
                    and now < min(until, min(seen, checked) + 30 * second))

        self.assertTrue(fresh(checked))
        self.assertFalse(fresh(checked, clocks_agree=None))
        self.assertFalse(fresh(checked, clocks_agree=False))
        self.assertFalse(fresh(checked, seen=restarted - second))
        self.assertFalse(fresh(checked, seen=checked + second))
        self.assertFalse(fresh(checked - second / 4))
        self.assertFalse(fresh(probe + 30 * second))
        self.assertFalse(fresh(checked + 30 * second, seen=checked + second))
        self.assertFalse(fresh(checked, until=checked))


@asynccontextmanager
async def cpu_worker():
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-B", "-S", "-u", "-c", WORK, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=128)
    try:
        run = (await asyncio.wait_for(process.stdout.readline(), 5)).strip().decode("ascii")
        if UUID(run).version != 4 or UUID(run).hex != run:
            raise RuntimeError("unexpected_test_worker")
        yield process, run
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 3)
        except TimeoutError:
            # This handle belongs solely to the test child created above.
            process.kill()
            await asyncio.wait_for(process.wait(), 3)
            raise


class Interrupted(gateway.Synthetic):
    def __init__(self, process, run, path, reservation):
        self.process, self.run, self.path = process, run, path
        self.reservation = reservation
        self.command = uuid4().hex
        self.started = asyncio.Event()
        self.disconnect = asyncio.Event()
        self.release = asyncio.Event()

    def health(self):
        if self.process.returncode is not None:
            raise fixture.Rejected("unavailable", 503)
        return super().health()

    def prepare(self, payload):
        super().prepare(payload)
        # Called after authentication and validation, before the service enters the gate.
        # The new-file check refuses a duplicate even if a process has lost its memory.
        record = self.reservation.bind(self.run, self.command)
        try:
            with self.path.open("xb") as target:
                target.write(fixture.encode(record))
                target.flush()
                os.fsync(target.fileno())
        except FileExistsError:
            raise fixture.Rejected("unavailable", 503) from None

        async def work():
            if fixture.decode(self.path.read_bytes(), 512) != record:
                raise RuntimeError("missing_binding")
            wire = self.command.encode("ascii") + b"\n"
            self.process.stdin.write(wire)
            await self.process.stdin.drain()
            if await self.process.stdout.readline() != wire:
                raise RuntimeError("worker_mismatch")
            self.started.set()
            try:
                await self.process.wait()
            except asyncio.CancelledError:
                self.disconnect.set()
                await self.release.wait()
                self.process.stdin.close()
                await asyncio.wait_for(self.process.wait(), 3)
                raise
            raise RuntimeError("unexpected_exit")

        return work


class OneAdmission(gateway.Gateway):
    """The fixture pre-binds one authenticated execution without changing any request header."""

    async def execute(self, request, reader, deadline):
        if request.route.startswith("POST") and request.key != self.backend.reservation.correlation:
            raise fixture.Rejected("unavailable", 503)
        return await super().execute(request, reader, deadline)


class Termination(unittest.IsolatedAsyncioTestCase):
    def test_worker_command_and_attempt_mapping(self):
        run, command = uuid4().hex, uuid4().hex
        original = Reservation(str(uuid4()), str(uuid4()), 1, external_id(run), stage_model.PIN["revision"])
        for ordinal in range(1, 7):
            record = replace(original, ordinal=ordinal).bind(run, command)
            self.assertEqual(set(record), {"attempt", "correlation", "ordinal", "worker", "revision", "command"})
            self.assertTrue(UUID(record["worker"]).hex == run and UUID(record["command"]).hex == command)
        for field in (dict(ordinal=True), dict(ordinal=0), dict(ordinal=7), dict(ordinal=1.0),
                      dict(attempt=original.correlation), dict(correlation=uuid4().hex),
                      dict(worker=str(uuid4())), dict(revision="unverified")):
            with self.assertRaises(ValueError):
                replace(original, **field).bind(run, command)
        for value in (original.attempt, run, "0" * 32, "invalid"):
            with self.assertRaises(ValueError):
                original.bind(run, value)

    async def test_health_and_lost_connection_are_insufficient_for_retirement(self):
        server, tls = await asyncio.to_thread(r08_probe.credentials)
        token = secrets.token_hex(32)
        correlation = str(uuid4())
        with tempfile.TemporaryDirectory(prefix="kestrel-trial-") as tmp:
            path = Path(tmp) / "case.json"
            self.assertFalse(path.resolve().is_relative_to(fixture.ROOT))
            async with asyncio.timeout(15), cpu_worker() as (old, run):
                reservation = Reservation(str(uuid4()), correlation, 2, external_id(run), stage_model.PIN["revision"])
                backend = Interrupted(old, run, path, reservation)
                service = OneAdmission(gateway.ServiceIdentity(token), backend, waiting=0)
                async with service.loopback(server) as address:
                    denied = await loopback_client.exchange(address, tls, secrets.token_hex(32),
                                                            fixture.request(), key=correlation)
                    self.assertEqual((denied.status, service.gate.dispatched, path.exists()), (401, 0, False))
                    wrong = await loopback_client.exchange(address, tls, token, fixture.request())
                    self.assertEqual((wrong.status, service.gate.dispatched, path.exists()), (503, 0, False))
                    client = asyncio.create_task(loopback_client.exchange(
                        address, tls, token, fixture.request(), key=correlation))
                    try:
                        await asyncio.wait_for(backend.started.wait(), 2)
                        client.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await client
                        await asyncio.wait_for(backend.disconnect.wait(), 2)
                        observed = fixture.decode(path.read_bytes(), 512)
                        self.assertTrue(observed == reservation.bind(run, backend.command))
                        # A new in-memory adapter must respect the persisted slot without a second call.
                        replay = Interrupted(old, run, path, reservation)
                        with self.assertRaisesRegex(fixture.Rejected, "unavailable"):
                            replay.prepare(fixture.request())
                        probe = await loopback_client.exchange(address, tls, token)
                        self.assertTrue(probe.echoed and probe.status == 200)
                        self.assertIsNone(old.returncode)
                        self.assertEqual(service.gate.active, 1)
                        with self.assertRaisesRegex(RuntimeError, "cannot_reconcile"):
                            service.gate.reconciled()
                        service.gate.available(False)
                        held = await loopback_client.exchange(address, tls, token)
                        self.assertEqual(held.status, 503)
                    finally:
                        backend.release.set()
                        client.cancel()
                        await asyncio.gather(client, return_exceptions=True)
                    self.assertEqual(await asyncio.wait_for(old.wait(), 3), 0)
                    while service.gate.active or service.connections:
                        await asyncio.sleep(0.001)
                    self.assertEqual((service.gate.dispatched, service.gate.depth), (1, 0))
                    matches = [s for s in service.traces.export() if s["correlation_id"] == correlation]
                    self.assertEqual([(s["stage"], s["outcome"]) for s in matches], [("execute", "cancelled")])
                    self.assertEqual(service.traces.evicted, 0)

            # Replace only after observing exit and closing the original listener.
            async with asyncio.timeout(10), cpu_worker() as (new, replacement):
                self.assertTrue(replacement != run and old.returncode == 0)
                current = Interrupted(new, replacement, path, reservation)
                fresh = OneAdmission(gateway.ServiceIdentity(token), current, waiting=0)
                async with fresh.loopback(server) as address:
                    probe = await loopback_client.exchange(address, tls, token)
                    self.assertTrue(probe.echoed and probe.status == 200)
                    self.assertEqual(fixture.decode(probe.body), current.health())
                    self.assertTrue(fixture.decode(path.read_bytes(), 512) == observed)
                    self.assertEqual((fresh.gate.active, fresh.gate.depth, fresh.gate.dispatched), (0, 0, 0))
            self.assertEqual(new.returncode, 0)
