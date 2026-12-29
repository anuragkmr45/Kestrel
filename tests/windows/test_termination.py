"""MAC-K24-002 rehearsal with an isolated CPU child. No live evidence or operator authority."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, replace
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
