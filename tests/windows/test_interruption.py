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


class Channel:
    def __init__(self):
        self.incoming = asyncio.Queue()
        self.outgoing = asyncio.Queue()
        self.address = None

    def emit(self, raw):
        self.outgoing.put_nowait(fixture.decode(raw, 2048))

    async def receive(self, fields, limit):
        async with asyncio.timeout_at(limit):
            return await self.incoming.get()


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

    def staged(self):
        return drill.ProbeFirst(self.window, self.backend, self.peaks, self.control)

    def request_bytes(self, **changes):
        return fixture.encode(drill.asdict(self.res) | changes)

    def supervised(self, channel, backend, previous=None):
        from deploy.windows import interruption_trial as trial
        initial = self.window.settings, self.folder, self.window.expected
        backend.startup_ns = 30000
        self.peaks.samples = 2

        @asynccontextmanager
        async def watch(*args, **kwargs):
            yield self.peaks

        @asynccontextmanager
        async def worker(observer):
            observer.worker = backend
            try:
                yield backend
            finally:
                backend.withdraw()

        listen = gateway.Gateway._listen

        @asynccontextmanager
        async def listening(service, *args):
            async with listen(service, *args) as address:
                channel.address = address
                yield address

        async def invoke():
            with (patch.object(trial, "settings", return_value=initial),
                  patch.object(trial.qualification_case, "read", return_value=self.control),
                  patch.object(metrics, "monitor", watch), patch.object(trial.resident, "resident", worker),
                  patch.object(gateway.Gateway, "_listen", listening)):
                return await trial.run(channel, previous=previous)

        return asyncio.create_task(invoke())

    async def test_controlled_original_closes_and_distinct_replacement_never_generates(self):
        from deploy.windows import termination_record as wire
        channel = Channel()

        async def pipe(packet):
            if packet["op"] == "health":
                return await self.worker.exchange(packet)
            self.assertEqual(packet["op"], "interrupt")
            return dict(id=packet["id"], status="interrupted", input_tokens=400, first_ns=1, settled_ns=2)

        self.backend.exchange = pipe
        async with asyncio.timeout(6):
            original = self.supervised(channel, self.backend)
            self.assertTrue((await channel.outgoing.get())["ready"])
            self.assertEqual((await self.send(channel.address, probe=True)).status, 200)
            channel.incoming.put_nowait(self.request_bytes() + b"\n")
            approval = await channel.outgoing.get()
            self.assertEqual(approval["binding"], approval["reserved"])
            channel.incoming.put_nowait(wire.frame(dict(command=approval["command"])))
            self.assertEqual(await channel.outgoing.get(), {"confirmed": True})
            with self.assertRaisesRegex(loopback_client.Discard, "partial|transport"):
                await self.send(channel.address)
            result = await original
            self.assertTrue(result["retired"] and self.backend.retired)
            row = await channel.outgoing.get()
            self.assertEqual((row["command"], row["active"], row["queued"]), (approval["command"], 0, 0))
            self.assertEqual(fixture.decode(self.record("span").read_bytes())["outcome"], "cancelled")
            self.assertEqual((result["admissions"], result["replies"], result["cancelled"]), (1, 0, 1))

            witness = Channel()
            other = await self.simulation()
            other.backend.run_id = uuid4().hex
            prior = (self.res.worker, self.res.correlation, self.res.attempt, row["command"])
            replacement = self.supervised(witness, other.backend, prior)
            ready = await witness.outgoing.get()
            self.assertTrue(ready["ready"])
            key = str(uuid4())
            self.assertEqual((await self.send(witness.address, probe=True, key=key)).status, 200)
            peer = await witness.outgoing.get()
            self.assertEqual(peer["correlation"], key)
            self.assertEqual(peer["dispatches"], 0)
            self.assertEqual(peer["replacement"], ready["run_id"])
            witness.incoming.put_nowait(wire.frame(dict(closed=True)))
            outcome = await replacement
            self.assertTrue(outcome["retired"])
            self.assertEqual(outcome["admissions"], 0)
            self.assertNotIn("generate", other.calls)
            self.assertNotIn("interrupt", other.calls)

    async def test_foreign_or_omitted_confirm_never_releases_supervised_generation(self):
        from deploy.windows import termination_record as wire
        channel = Channel()
        async with asyncio.timeout(5):
            original = self.supervised(channel, self.backend)
            self.assertTrue((await channel.outgoing.get())["ready"])
            self.assertEqual((await self.send(channel.address, probe=True)).status, 200)
            channel.incoming.put_nowait(self.request_bytes() + b"\n")
            await channel.outgoing.get()
            channel.incoming.put_nowait(wire.frame(dict(command=str(uuid4()))))
            with self.assertRaisesRegex(ValueError, "wrong_command"):
                await original
        self.assertTrue(self.backend.retired)
        self.assertFalse(list(self.folder.glob("dispatch-*.json")))
        self.assertEqual(self.worker.calls, ["start", "health"])

    async def test_probe_then_operator_then_single_dispatch(self):
        service = self.staged()
        original = self.backend.exchange
        commands = []

        async def pipe(packet):
            if packet["op"] == "generate":
                commands.append(packet["id"])
                self.assertEqual(self.record("dispatch").read_bytes(), self.record("reserved").read_bytes())
            return await original(packet)

        self.backend.exchange = pipe
        with self.assertRaises(fixture.Rejected):
            self.backend.prepare(self.control)
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            records = await service.prebind(self.request_bytes(), monotonic() + 8)
            self.assertEqual(records, (self.record("binding").read_bytes(), self.record("reserved").read_bytes()))
            self.assertEqual(records[0], fixture.encode(self.res.bind(self.run, service.binding.command)))
            self.assertEqual(records[0], records[1])
            self.assertFalse(service.confirmed)
            self.assertFalse(commands)
            service.confirm(drill.external_id(service.binding.command))
            self.assertEqual((await self.send(addr)).status, 200)
            self.assertEqual((await self.send(addr)).status, 503)
        self.assertEqual(commands, [service.binding.command])
        self.assertEqual(service.gate.dispatched, 1)
        self.assertTrue(service.validated)

    async def test_operator_cannot_prebind_before_probe(self):
        service = self.staged()
        with self.assertRaisesRegex(ValueError, "probe_required"):
            await service.prebind(self.request_bytes(), monotonic() + 8)
        self.assertTrue(self.backend.retired)
        self.assertFalse(list(self.folder.glob("binding-*.json")))

    async def test_probe_cannot_grant_admission_without_independent_confirmation(self):
        service = self.staged()
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            await service.prebind(self.request_bytes(), monotonic() + 8)
            self.assertEqual((await self.send(addr)).status, 503)
            with self.assertRaises(ValueError):
                service.confirm(drill.external_id(service.binding.command))
        self.assertTrue(self.record("binding").exists())
        self.assertFalse(list(self.folder.glob("dispatch-*.json")))
        self.assertNotIn("generate", self.worker.calls)

    async def test_operator_requires_the_original_probe_and_exact_five_fields(self):
        service = self.staged()
        for body in (self.request_bytes(ordinal=1), self.request_bytes(ordinal=True), self.request_bytes(extra=True),
                     self.request_bytes() + b" ", b"x" * 513,
                     fixture.encode(dict(reversed(list(drill.asdict(self.res).items()))))):
            with self.assertRaises(ValueError):
                drill.Reservation.from_operator(body)
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            with self.assertRaisesRegex(ValueError, "probe_changed"):
                await service.prebind(self.request_bytes(correlation=str(uuid4())), monotonic() + 8)
        self.assertFalse(list(self.folder.glob("reserved-*.json")))
        self.assertTrue(self.backend.retired)

    async def test_independent_command_mismatch_blocks_post(self):
        service = self.staged()
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            await service.prebind(self.request_bytes(), monotonic() + 8)
            with self.assertRaisesRegex(ValueError, "wrong_command"):
                service.confirm(str(uuid4()))
        self.assertTrue(self.backend.retired)
        self.assertTrue(self.record("reserved").exists())
        self.assertNotIn("generate", self.worker.calls)

    async def test_expired_operator_ack_is_a_hold_not_an_implicit_extension(self):
        service = self.staged()
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            await service.prebind(self.request_bytes(), monotonic() + 8)
            with patch.object(drill, "monotonic", return_value=service.cutoff), self.assertRaises(ValueError):
                service.confirm(drill.external_id(service.binding.command))
        self.assertTrue(self.backend.retired)
        self.assertNotIn("generate", self.worker.calls)

    async def test_premature_post_permanently_holds_the_original(self):
        service = self.staged()
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr)).status, 503)
            with self.assertRaises(ValueError):
                await service.prebind(self.request_bytes(), monotonic() + 8)
        self.assertFalse(list(self.folder.glob("binding-*.json")))
        self.assertTrue(self.backend.retired)
        self.assertNotIn("generate", self.worker.calls)

    async def test_post_confirmation_tamper_withdraws_before_dispatch(self):
        service = self.staged()
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            await service.prebind(self.request_bytes(), monotonic() + 8)
            service.confirm(drill.external_id(service.binding.command))
            self.record("binding").write_bytes(b"{}")
            self.assertEqual((await self.send(addr)).status, 503)
        self.assertTrue(self.backend.retired)
        self.assertFalse(list(self.folder.glob("dispatch-*.json")))
        self.assertNotIn("generate", self.worker.calls)

    async def test_duplicate_operator_exchange_preserves_original_records_and_withdraws(self):
        service = self.staged()
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            originals = await service.prebind(self.request_bytes(), monotonic() + 8)
            with self.assertRaisesRegex(ValueError, "already_claimed"):
                await service.prebind(self.request_bytes(), monotonic() + 8)
        self.assertTrue(self.backend.retired)
        self.assertEqual(originals, (self.record("binding").read_bytes(), self.record("reserved").read_bytes()))
        self.assertNotIn("generate", self.worker.calls)

    async def test_replaced_reservation_cannot_be_acknowledged(self):
        service = self.staged()
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            await service.prebind(self.request_bytes(), monotonic() + 8)
            path = self.record("reserved")
            alternate = self.folder / "replacement"
            alternate.write_bytes(path.read_bytes())
            alternate.replace(path)
            with self.assertRaisesRegex(ValueError, "binding_replaced"):
                service.confirm(drill.external_id(service.binding.command))
        self.assertTrue(self.backend.retired)
        self.assertNotIn("generate", self.worker.calls)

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

    async def test_single_interrupt_sends_no_reply_and_rechecks_the_dispatch_marker(self):
        service = drill.InterruptedTrial(self.window, self.backend, self.peaks, self.control)
        commands = []

        async def pipe(packet):
            commands.append(packet["op"])
            self.assertEqual(self.record("dispatch").read_bytes(), self.record("binding").read_bytes())
            self.assertEqual(packet["id"], service.binding.command)
            return dict(id=packet["id"], status="interrupted", input_tokens=400, first_ns=1, settled_ns=2)

        self.backend.exchange = pipe
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            await service.prebind(self.request_bytes(), monotonic() + 8)
            service.confirm(drill.external_id(service.binding.command))
            with self.assertRaisesRegex(loopback_client.Discard, "partial|transport"):
                await self.send(addr)
        evidence = service.drained()
        self.assertEqual(commands, ["interrupt"])
        self.assertTrue(evidence["covered"])
        self.assertEqual(evidence["outcomes"], {"ok": 1, "cancelled": 1})
        self.assertEqual(service.timing, (1, 2))
        self.assertFalse(self.backend.started)
        self.assertFalse(self.backend.stats)
        self.assertFalse(service.gate.ready)
        marker = self.record("dispatch")
        saved = marker.with_suffix(".old")
        marker.rename(saved)
        marker.write_bytes(saved.read_bytes())
        with self.assertRaisesRegex(ValueError, "binding_replaced"):
            service.drained()
        marker.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "binding_changed"):
            service.drained()

    async def test_interruption_does_not_accept_a_completed_answer_or_release_a_lost_claim(self):
        service = drill.InterruptedTrial(self.window, self.backend, self.peaks, self.control)
        # The existing simulated backend always completes a normal proposal.
        with self.assertRaises(admission.Uncertain):
            async with service.loopback(self.server) as addr:
                self.assertEqual((await self.send(addr, probe=True)).status, 200)
                await service.prebind(self.request_bytes(), monotonic() + 8)
                service.confirm(drill.external_id(service.binding.command))
                self.assertEqual((await self.send(addr)).status, 503)
        self.assertTrue(service.gate.uncertain)
        self.assertTrue(self.backend.retired)
        self.assertIsNone(service.timing)
        self.assertTrue(self.record("dispatch").exists())
        with self.assertRaises(ValueError):
            service.drained()

    async def test_replacement_accepts_only_one_authenticated_health_probe(self):
        old = drill.external_id(uuid4().hex)
        service = drill.ProbeOnly(self.window, self.backend, self.peaks, self.control, old)
        async with service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, probe=True)).status, 200)
            self.assertEqual((await self.send(addr, key=str(uuid4()), probe=True)).status, 503)
        self.assertEqual(service.responses, 1)
        self.assertFalse(service.gate.ready)
        self.assertEqual(service.gate.dispatched, 0)

    async def test_disconnect_retires_actual_child_and_replacement_has_probes_only(self):
        await self.interrupted(False)

    async def test_probe_then_commit_then_disconnect_retires_child_and_blocks_replacement(self):
        await self.interrupted(True)

    async def interrupted(self, probe_first):
        async with asyncio.timeout(10), stalled(self.run) as backend:
            if probe_first:
                service = drill.ProbeFirst(self.window, backend, self.peaks, self.control)
            else:
                binding = self.reserve(backend)
                service = self.gateway(backend, binding)
            with self.assertRaises(admission.Uncertain):
                async with service.loopback(self.server) as addr:
                    self.assertEqual((await self.send(addr, probe=True)).status, 200)
                    if probe_first:
                        records = await service.prebind(self.request_bytes(), monotonic() + 8)
                        binding = service.binding
                        self.assertEqual(records[0], records[1])
                        service.confirm(drill.external_id(binding.command))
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
