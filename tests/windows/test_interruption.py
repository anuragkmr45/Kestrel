"""Authenticated command binding to a local CPU pipe. No network beyond loopback and no settlement."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from pathlib import Path
import secrets
import sys
import tempfile
from time import monotonic
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from deploy.windows import (admission, context_limit, development_cases, fixture, gateway, identity_store,
                            interruption as drill, live_endpoint, loopback_client, metrics, private_endpoint,
                            proposal, r08_probe, stage_model, worker_pipe)
from tests.windows.test_model_service import Simulated


CHILD = """
import json, sys
model, revision, version = sys.argv[1:]
def emit(**data):
    print(json.dumps(data), flush=True)
if json.loads(sys.stdin.buffer.readline(100)) != {"op": "start"}:
    raise SystemExit(2)
emit(status="ready", model=model, revision=revision, vllm=version, load_ns=1000)
samples = 0
while raw := sys.stdin.buffer.readline(66049):
    packet = json.loads(raw)
    if packet["op"] == "health":
        samples += 1
        emit(status="ready", id=packet["id"], revision=revision,
             memory=dict(samples=samples, limit_mib=12288, peak_charged_mib=201, peak_working_mib=200,
                         min_available_mib=8000))
    elif packet["op"] == "generate":
        print(packet["id"], file=sys.stderr, flush=True)
        if sys.stdin.buffer.read(1):
            raise SystemExit(3)
        break
    else:
        raise SystemExit(4)
"""


@asynccontextmanager
async def stalled(run):
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-B", "-I", "-S", "-c", CHILD, proposal.MODEL, stage_model.PIN["revision"],
        worker_pipe.runtime_worker.VERSIONS["vllm"], stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    backend = worker_pipe.Backend(process)
    try:
        await backend.start()
        backend.run_id = run
        yield backend
    finally:
        backend.withdraw()
        if process.returncode is None:
            try:
                await asyncio.wait_for(process.wait(), timeout=3)
            except TimeoutError:
                process.kill()
                await process.wait()
                raise


class BindingControls(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.client = r08_probe.credentials()

    async def asyncSetUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.assertFalse(self.folder.is_relative_to(fixture.ROOT))
        for item in identity_store.MODEL_FILES:
            (self.folder / item).write_bytes(b"test only")
        self.token = secrets.token_hex(32)
        identity = gateway.ServiceIdentity(self.token)
        settings = private_endpoint.Settings("127.0.0.1", "127.0.0.1", 0, identity,
                                             datetime.now(timezone.utc) + timedelta(minutes=4), self.server)
        self.window = live_endpoint.Window(settings, self.folder, private_endpoint.stamp(self.folder, model=True),
                                           monotonic() + 30)
        self.peaks = metrics.ResourcePeaks()
        self.control = proposal.request(development_cases.exclusion())
        self.enterContext(patch.object(context_limit, "REQUEST_SHA256",
                                       sha256(fixture.encode(self.control) + b"\n").hexdigest()))
        self.run = uuid4().hex
        self.res = drill.Reservation(str(uuid4()), str(uuid4()), 2, drill.external_id(self.run),
                                     stage_model.PIN["revision"])
        self.request = gateway.Request("POST /v1/chat/completions", self.res.correlation,
                                       len(fixture.encode(self.control)), identity.epoch)
        self.worker = await self.simulation()
        self.backend = self.worker.backend

    async def simulation(self):
        worker = Simulated()
        await worker.backend.start()
        worker.backend.run_id = self.run
        return worker

    def reserve(self, backend):
        return drill.Binding.dedicate(self.folder, backend, self.res)

    def gateway(self, backend, binding):
        return drill.OneCommand(self.window, backend, self.peaks, self.control, binding)

    async def send(self, addr, *, key=None, token=None, probe=False):
        return await loopback_client.exchange(addr, self.client, token or self.token,
                                              None if probe else self.control, key=key or self.res.correlation)

    def record(self, kind):
        record, = self.folder.glob(kind + "-*.json")
        return record

    async def test_durable_binding_before_send_and_no_admission_for_wrong_identity_or_key(self):
        binding = self.reserve(self.backend)
        expected = self.res.bind(self.run, binding.command)
        self.assertEqual(fixture.decode(self.record("binding").read_bytes()), expected)
        self.assertEqual(self.record("reserved").read_bytes(), self.record("binding").read_bytes())
        service = self.gateway(self.backend, binding)
        original = self.backend.exchange
        observed = []

        async def verify(packet):
            if packet["op"] == "generate":
                self.assertEqual(fixture.decode(self.record("dispatch").read_bytes()), expected)
                observed.append(packet["id"])
            return await original(packet)

        self.backend.exchange = verify
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            self.assertEqual((await self.send(addr, token=secrets.token_hex(32))).status, 401)
            self.assertEqual((await self.send(addr, key=str(uuid4()))).status, 503)
            self.assertEqual(service.gate.dispatched, 0)
            self.assertFalse(list(self.folder.glob("dispatch-*.json")))
            self.assertEqual((await self.send(addr)).status, 200)
            self.assertEqual((await self.send(addr)).status, 503)
        self.assertEqual(observed, [binding.command])
        self.assertEqual(service.gate.dispatched, 1)
        self.assertEqual(self.worker.calls, ["start", "generate"])
        self.assertNotIn(self.res.attempt, repr(binding))
        self.assertNotIn(self.res.correlation, str(service.report()))

    async def test_changed_record_retires_before_any_work(self):
        binding = self.reserve(self.backend)
        self.record("reserved").write_bytes(b"{}")
        service = self.gateway(self.backend, binding)
        operation = service.prepare(self.request, self.control, asyncio.get_running_loop().time() + 5)
        with self.assertRaises(admission.Uncertain):
            await operation()
        self.assertTrue(self.backend.retired)
        self.assertEqual(self.worker.calls, ["start"])
        self.assertFalse(list(self.folder.glob("dispatch-*.json")))

    async def test_write_failure_preserves_partial_evidence_without_dispatch(self):
        binding = self.reserve(self.backend)
        service = self.gateway(self.backend, binding)
        deadline = asyncio.get_running_loop().time() + 5
        operation = service.prepare(self.request, self.control, deadline)
        with patch.object(drill.private_record.os, "fsync", side_effect=OSError("failed")):
            with self.assertRaises(admission.Uncertain):
                await operation()
        self.assertTrue(self.backend.retired)
        self.assertEqual(self.worker.calls, ["start"])
        self.assertTrue(self.record("dispatch").exists())
        with self.assertRaises(FileExistsError):
            binding.commit(self.run)

    async def test_expiry_after_flush_cannot_send(self):
        binding = self.reserve(self.backend)
        service = self.gateway(self.backend, binding)
        operation = service.prepare(self.request, self.control, asyncio.get_running_loop().time() - 1)
        with self.assertRaises(admission.Uncertain):
            await operation()
        self.assertTrue(self.backend.retired)
        self.assertEqual(self.worker.calls, ["start"])
        self.assertTrue(self.record("dispatch").exists())

    async def interrupted_commit(self, fault):
        binding = self.reserve(self.backend)
        service = self.gateway(self.backend, binding)
        operation = service.prepare(self.request, self.control, asyncio.get_running_loop().time() + 5)
        record = drill.private_record.record
        injected = []

        def after_write(folder, kind, run, value):
            path = record(folder, kind, run, value)
            fault()
            injected.append(kind)
            return path

        with patch.object(drill.private_record, "record", after_write):
            with self.assertRaises(admission.Uncertain):
                await operation()
        self.assertEqual(injected, ["dispatch"])
        self.assertTrue(self.backend.retired)
        self.assertEqual(self.worker.calls, ["start"])
        self.assertTrue(self.record("dispatch").exists())
        self.assertEqual(self.backend.unavailable, 1)
        self.assertFalse(self.backend.stats)

    async def test_changed_reservation_during_dispatch_flush_cannot_send(self):
        def change():
            path = self.record("reserved")
            raw = path.read_bytes()
            data = fixture.decode(raw)
            data["command"] = str(uuid4())
            replacement = fixture.encode(data)
            self.assertEqual(len(raw), len(replacement))
            path.write_bytes(replacement)

        await self.interrupted_commit(change)

    async def test_replaced_binding_with_same_bytes_during_flush_cannot_send(self):
        def change():
            path = self.record("binding")
            snapshot = path.read_bytes()
            path.rename(self.folder / "previous")
            path.write_bytes(snapshot)

        await self.interrupted_commit(change)

    async def test_changed_dispatch_marker_before_resumption_cannot_send(self):
        await self.interrupted_commit(lambda: self.record("dispatch").write_bytes(b"{}"))

    async def test_rotation_after_flush_keeps_an_unknown_record_and_zero_calls(self):
        binding = self.reserve(self.backend)
        service = self.gateway(self.backend, binding)
        operation = service.prepare(self.request, self.control, asyncio.get_running_loop().time() + 5)
        service.identity.rotate(secrets.token_hex(32))
        with self.assertRaises(admission.Uncertain):
            await operation()
        self.assertTrue(self.backend.retired)
        self.assertTrue(self.record("dispatch").exists())
        self.assertEqual(self.worker.calls, ["start"])

    async def test_no_substitution_after_reservation(self):
        binding = self.reserve(self.backend)
        with self.assertRaises(fixture.Rejected):
            self.backend.prepare(self.control)
        with self.assertRaises(RuntimeError):
            await self.backend.boundary(self.control)
        with self.assertRaises(RuntimeError):
            self.reserve(self.backend)
        with self.assertRaisesRegex(ValueError, "unbound"):
            replace(binding.reservation, worker=str(uuid4())).bind(self.run, binding.command)
        for request in (replace(self.request, length=1), replace(self.request, route="GET /health"),
                        replace(self.request, key=str(uuid4()))):
            with self.assertRaises(fixture.Rejected):
                binding.match(self.run, request, self.control)
        with self.assertRaises(fixture.Rejected):
            binding.match(self.run, self.request, dict(self.control, max_tokens=1))
        await self.backend.check()
        self.assertEqual(self.worker.calls, ["start", "health"])

    async def test_challenge_and_run_cannot_be_reserved_twice_even_after_recreation(self):
        self.reserve(self.backend)
        twin = await self.simulation()
        with self.assertRaises(FileExistsError):
            self.reserve(twin.backend)
        self.assertTrue(twin.backend.retired)
        other = await self.simulation()
        second = replace(self.res, attempt=str(uuid4()))
        with self.assertRaises(FileExistsError):
            drill.Binding.dedicate(self.folder, other.backend, second)
        self.assertTrue(other.backend.retired)
        self.assertEqual(len(list(self.folder.glob("binding-*.json"))), 2)
        self.assertFalse(list(self.folder.glob("dispatch-*.json")))

    async def test_disconnect_retires_actual_child_and_replacement_has_probes_only(self):
        async with asyncio.timeout(10), stalled(self.run) as backend:
            binding = self.reserve(backend)
            service = self.gateway(backend, binding)
            with self.assertRaises(admission.Uncertain):
                async with service.loopback(self.server) as addr:
                    self.assertEqual((await self.send(addr, probe=True)).status, 200)
                    request = asyncio.create_task(self.send(addr))
                    try:
                        packet = await asyncio.wait_for(backend.process.stderr.readline(), 3)
                        self.assertTrue(packet.decode().strip() == binding.command)
                        rec = fixture.decode(self.record("dispatch").read_bytes())
                        self.assertTrue(UUID(rec["command"]).hex == binding.command)
                        self.assertEqual(service.gate.active, 1)
                    finally:
                        request.cancel()
                        await asyncio.gather(request, return_exceptions=True)
                    self.assertEqual(await asyncio.wait_for(backend.process.wait(), 3), 0)
                    while service.gate.active:
                        await asyncio.sleep(0.01)
                    self.assertTrue(backend.retired)
                    self.assertFalse(service.gate.ready)
                    self.assertEqual(service.gate.dispatched, 1)
                    self.assertEqual(service.responses, 1)  # only the authenticated health check
        with self.assertRaisesRegex(ValueError, "replacement_required"):
            drill.ProbeOnly(self.window, self.backend, self.peaks, self.control, self.res.worker)
        self.backend.run_id = uuid4().hex
        replacement = drill.ProbeOnly(self.window, self.backend, self.peaks, self.control, self.res.worker)
        async with replacement.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            self.assertEqual((await self.send(addr)).status, 503)
        self.assertEqual(replacement.gate.dispatched, 0)
        self.assertEqual(self.worker.calls, ["start"])
        self.assertTrue(self.record("dispatch").exists())
