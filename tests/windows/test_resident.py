"""Synthetic K21 host and lifecycle invariants. These tests must never attach a GPU."""
import asyncio
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from deploy.windows import (development_cases, fixture, gpu_kit, proposal, resident as host,
                            runtime_worker, worker_pipe)
from deploy.windows.admission import Uncertain
from tests.windows.test_guest_memory import summary


RUN, ID = "b" * 32, "c" * 64


def machine():
    return {"schema": 1, "gpu": [{"free_mib": 20000, "total_mib": 20475, "compute": "8.9",
                                   "model": host.driver_media.SPEC["product"],
                                   "driver": "621.47", "utilization_pct": 0}],
            "available_gib": 15, "free_gib": 240, "wsl": "2.7.10", "desktop_wsl2": True,
            "engine": {"memory_bytes": 15 * 2**30, "os": "linux", "arch": "amd64", "kernel": "guest-WSL2"},
            "driver_cuda": "13.5"}


class Lifecycle(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "evidence").mkdir()

    def test_no_work_without_committed_gates(self):
        with (patch.object(host.pilot_gates, "check", side_effect=ValueError("dependencies")) as gate,
              patch.object(host, "store") as directory, patch.object(host, "docker") as docker):
            with self.assertRaisesRegex(ValueError, "dependencies"):
                host.preflight()
            gate.assert_called_once_with("K21")
            directory.assert_not_called()
            docker.assert_not_called()

    def test_explicit_isolated_launch(self):
        model = self.root / host.stage_model.PIN["revision"]
        model.mkdir()
        work = self.root / "work"
        work.mkdir()
        cmd = host.command(work, model, RUN)
        for arg in ("--rm", "-i", "--network=none", "--read-only", "--pull=never", "--user=65534:65534",
                    "--gpus=device=0", "--env=HF_HUB_OFFLINE=1", "--log-driver=none", "--cap-drop=ALL",
                    "--security-opt=no-new-privileges", "--memory=12g", "--memory-swap=12g",
                    "--label=" + host.LABEL + "=" + RUN, "--name=" + host.NAME, gpu_kit.DIGEST):
            self.assertIn(arg, cmd)
        self.assertEqual([arg for arg in cmd if arg.startswith("--mount=")],
                         [host.checks_image.mount(work, "/work"),
                          host.checks_image.mount(model, "/models/selected")])
        self.assertFalse(any(arg.startswith(("-p", "--publish", "--privileged", "--ipc=host")) for arg in cmd))
        for bad in ((self.root, model, "x"), (fixture.ROOT, model, RUN), (work, work, RUN)):
            with self.assertRaises(ValueError):
                host.command(*bad)

    def test_host_and_device_pressure(self):
        host.check_machine(machine())
        for key, value in (("available_gib", 5.9), ("free_gib", 30), ("driver_cuda", "12.2")):
            with self.assertRaises(ValueError):
                host.check_machine({**machine(), key: value})
        for GPU in (dict(driver="536.96"), dict(free_mib=16500), dict(utilization_pct=1)):
            sample = machine()
            sample["gpu"][0].update(GPU)
            with self.assertRaises(ValueError):
                host.check_machine(sample)
        sample = machine()
        sample["engine"]["memory_bytes"] = 12 * 2**30
        with self.assertRaises(ValueError):
            host.check_machine(sample)

    def test_restart_pair_is_required_and_both_runs_must_match(self):
        now = "2026-01-04T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "missing_device_evidence"):
            host.check_evidence(self.root, machine(), now)
        base = dict(image=gpu_kit.IMAGE, script_sha256=host.checks_image.hash_file(host.qualify_cuda.SMOKE),
                    device=dict(driver="621.47", wsl_device=True, bf16_equal=True, shape=[512, 512],
                                name=host.driver_media.SPEC["product"], compute="8.9", torch_cuda="13.0",
                                total_mib=20475, free_before_mib=18000, operation_ns=1234, peak_tensor_bytes=4000000,
                                vllm="0.33.0", torch="2.14.0+cu130", cuda_api=13050, cuda_runtime=13000))
        before = dict(base, phase="before", boot_utc="2026-01-01T00:00:00Z", observed="2026-01-01T00:02:00Z")
        after = dict(base, phase="after", boot_utc="2026-01-03T00:00:00Z", observed="2026-01-03T00:02:00Z")
        files = [self.root / "evidence" / ("cuda-" + RUN + "-" + phase + ".json") for phase in ("before", "after")]
        for path, row in zip(files, (before, after)):
            path.write_bytes(fixture.encode(row))
        host.check_evidence(self.root, machine(), now)
        for change in (dict(phase="before"), dict(boot_utc=before["boot_utc"]), dict(image="different"),
                       dict(device=dict(base["device"], cuda_api=12000)),
                       dict(device=dict(base["device"], cuda_api=13040)),
                       dict(device=dict(base["device"], wsl_device=False))):
            files[1].write_bytes(fixture.encode({**after, **change}))
            with self.assertRaises(ValueError):
                host.check_evidence(self.root, machine(), now)

    def test_no_concurrent_receipt_or_blind_retry(self):
        self.assertIsNone(host.pending(self.root))
        host.mark(self.root, RUN)
        with self.assertRaises(FileExistsError):
            host.mark(self.root, "d" * 32)
        self.assertEqual(host.pending(self.root), RUN)
        with (patch.object(host, "existing", return_value=ID) as existing,
              patch.object(host.driver_media, "probe") as probe):
            with self.assertRaisesRegex(ValueError, "still_resident"):
                host.recover(self.root)
            probe.assert_not_called()
            existing.return_value = ""
            with self.assertRaisesRegex(ValueError, "no_matching"):
                host.recover(self.root, expected_run="d" * 32)
            probe.return_value = {"idle": False, "installer_active": False}
            with self.assertRaisesRegex(ValueError, "confirm_idle"):
                host.recover(self.root)
            probe.return_value["idle"] = True
            host.recover(self.root)
        self.assertIsNone(host.pending(self.root))
        self.assertEqual(len(list((self.root / "evidence").glob("*-retired.json"))), 1)

    def test_only_stop_expected_labeled_worker_by_immutable_id(self):
        expected = " ".join((ID, "/" + host.NAME, gpu_kit.DIGEST, RUN, "none"))
        with patch.object(host, "docker") as docker:
            for field in (ID, host.NAME, gpu_kit.DIGEST, RUN, "none"):
                docker.reset_mock()
                docker.side_effect = (ID, ID, expected.replace(field, "wrong"))
                with self.assertRaisesRegex(ValueError, "container_identity"):
                    host.retire(RUN)
                self.assertFalse(any(call.args[0] == "stop" for call in docker.call_args_list))
            docker.reset_mock()
            docker.side_effect = (ID, ID, expected, ID, "", "")
            host.retire(RUN)
            docker.assert_any_call("stop", "--time=15", ID)

    def test_container_rename_and_partial_label_views_hold_the_receipt(self):
        host.mark(self.root, RUN)
        for named, tagged in (("", ID), (ID, ""), (ID, ID + "\n" + "d" * 64), (ID, "d" * 64)):
            with patch.object(host, "docker", side_effect=[named, tagged]) as docker:
                with self.assertRaisesRegex(ValueError, "unexpected_container"):
                    host.recover(self.root, stop=True)
                self.assertEqual(docker.call_count, 2)
                self.assertEqual(host.pending(self.root), RUN)

    def test_bound_id_cannot_be_reused_or_substituted_on_recovery(self):
        with self.assertRaisesRegex(ValueError, "wrong_admission"):
            host.bind(self.root, RUN, ID)
        host.mark(self.root, RUN)
        host.bind(self.root, RUN, ID)
        self.assertEqual(host.bound_id(self.root, RUN), ID)
        with self.assertRaises(FileExistsError):
            host.bind(self.root, RUN, "d" * 64)
        with patch.object(host, "existing", return_value="d" * 64), patch.object(host, "docker") as command:
            with self.assertRaisesRegex(ValueError, "replaced_container"):
                host.recover(self.root, stop=True)
            command.assert_not_called()
        host.binding(self.root, RUN).write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "invalid_binding"):
            host.recover(self.root)
        self.assertEqual(host.pending(self.root), RUN)

    def test_actual_device_and_gate_checks_precede_durable_binding(self):
        host.mark(self.root, RUN)
        project = Mock(worker={"deploy": {}}, model=self.root / host.stage_model.PIN["revision"])
        with (patch.object(host, "identity"),
              patch.object(host, "docker", return_value=fixture.encode([dict(Id=ID)])),
              patch.object(host.compose, "validate_running") as verify,
              patch.object(host.pilot_gates, "check") as gate,
              patch.object(host.driver_media, "probe", return_value=machine())):
            for guard in (verify, gate):
                guard.side_effect = ValueError("held")
                with self.assertRaisesRegex(ValueError, "held"):
                    host.check_started(self.root, RUN, project, ID)
                guard.side_effect = None
                self.assertIsNone(host.bound_id(self.root, RUN))
            project.worker = {}
            with self.assertRaisesRegex(ValueError, "device_required"):
                host.check_started(self.root, RUN, project, ID)
            project.worker = {"deploy": {}}
            host.check_started(self.root, RUN, project, ID)
            gate.assert_called_with("K21")
            self.assertEqual(host.bound_id(self.root, RUN), ID)


def readiness():
    return {"status": "ready", "model": proposal.MODEL, "revision": runtime_worker.PIN["revision"],
            "vllm": "0.33.0", "load_ns": 20}


def wire_reply(key):
    response = dict(fixture.FIXTURES["fixture:t4"], source=None, population="all_permitted", dimensions=[])
    stats = {"input_tokens": 400, "output_tokens": 65, "first_ns": 10, "total_ns": 20, "prefill_ns": None,
             "engine_queue_ns": None, "decode_ns": None}
    return dict(id=key, status="ok", stats=stats, completion=proposal.completion(key, response))


class Pipe(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.proc = Mock(returncode=None)
        self.proc.stdin.drain = AsyncMock()
        self.proc.stdin.is_closing.return_value = False
        self.proc.stdout = asyncio.StreamReader()
        self.backend = worker_pipe.Backend(self.proc)
        self.payload = proposal.request(development_cases.exclusion())

    def feed(self, reply):
        self.proc.stdout.feed_data(fixture.encode(reply) + b"\n")

    async def started(self):
        self.feed(readiness())
        await self.backend.start()

    def responder(self, change):
        def send(wire):
            key = fixture.decode(wire)["id"]
            self.feed(change(key))
        self.proc.stdin.write.side_effect = send

    async def test_health_requires_verified_revision_and_live_process(self):
        with self.assertRaises(fixture.Rejected):
            self.backend.health()
        await self.started()
        self.responder(lambda key: dict(id=key, status="ready", revision=runtime_worker.PIN["revision"],
                                       memory=summary()))
        await self.backend.check()
        self.assertEqual(self.backend.health(), {"model": proposal.MODEL, "synthetic": False, "ready": True})
        self.proc.returncode = 1
        with self.assertRaises(fixture.Rejected):
            self.backend.health()

    async def test_wrong_startup_revision_fails_closed(self):
        self.feed(dict(readiness(), revision="different"))
        with self.assertRaises(RuntimeError):
            await self.backend.start()
        self.assertTrue(self.backend.retired)
        self.proc.stdin.close.assert_called_once()

    async def test_boundary_requires_exact_control_and_exact_engine_count(self):
        await self.started()
        with self.assertRaises(fixture.Rejected):
            await self.backend.boundary(self.payload)
        self.proc.stdin.write.assert_called_once()
        self.responder(wire_reply)
        with patch.object(worker_pipe.context_limit, "control"):
            with self.assertRaises(worker_pipe.Uncertain):
                await self.backend.boundary(self.payload)
        self.assertTrue(self.backend.retired)
        self.assertFalse(self.backend.stats)

    async def test_synthetic_full_window_honors_worker_frame(self):
        await self.started()

        def measured(key):
            wire = wire_reply(key)
            wire["stats"]["input_tokens"] = 6144
            return wire

        self.responder(measured)
        with patch.object(worker_pipe.context_limit, "control"):
            await self.backend.boundary(self.payload)
        self.assertEqual(fixture.decode(self.proc.stdin.write.call_args.args[0])["op"], "boundary")
        self.assertEqual(self.backend.stats[0]["input_tokens"], 6144)
        await self.backend.prepare(self.payload)()
        self.assertEqual(fixture.decode(self.proc.stdin.write.call_args.args[0])["op"], "generate")

    async def test_single_exchange_and_no_payload_or_id_in_counters(self):
        await self.started()
        self.responder(wire_reply)
        frame = copy.deepcopy(self.payload)
        reply = await self.backend.prepare(frame)()
        self.backend.validate(frame, reply)
        self.assertEqual(frame, self.payload)
        self.assertEqual(self.proc.stdin.write.call_count, 2)
        metadata, = self.backend.stats
        self.assertEqual(set(metadata), set(runtime_worker.STATS) | {"valid"})
        self.assertTrue(metadata["valid"])
        with self.assertRaises(fixture.Rejected):
            self.backend.prepare(proposal.request(development_cases.context("edit_draft")))
        self.assertEqual(self.proc.stdin.write.call_count, 2)

    async def test_mismatch_retires_and_never_reissues(self):
        await self.started()
        self.responder(lambda key: wire_reply("0" * 32))
        with self.assertRaises(Uncertain):
            await self.backend.prepare(self.payload)()
        self.assertTrue(self.backend.retired)
        with self.assertRaises(fixture.Rejected):
            self.backend.prepare(self.payload)
        self.assertEqual(self.proc.stdin.write.call_count, 2)

    async def test_retirement_discards_a_late_valid_frame(self):
        await self.started()

        def late(key):
            self.backend.withdraw()
            return wire_reply(key)

        self.responder(late)
        with self.assertRaises(Uncertain):
            await self.backend.prepare(self.payload)()
        self.assertTrue(self.backend.retired)
        self.assertFalse(self.backend.stats)
        self.assertEqual(self.proc.stdin.write.call_count, 2)

    async def test_cancellation_closes_input_before_recovery(self):
        await self.started()
        issued = asyncio.Event()
        self.proc.stdin.write.side_effect = lambda data: issued.set()
        task = asyncio.create_task(self.backend.prepare(self.payload)())
        await asyncio.wait_for(issued.wait(), 1)
        task.cancel()
        with self.assertRaises(Uncertain):
            await task
        self.proc.stdin.close.assert_called_once()
        self.assertTrue(self.backend.retired)

    async def test_internal_rejection_disposition_is_never_an_http_error_detail(self):
        await self.started()
        self.responder(lambda key: dict(id=key, status="invalid_period_end", stats=wire_reply(key)["stats"]))
        with self.assertRaisesRegex(fixture.Rejected, "^unavailable$"):
            await self.backend.prepare(self.payload)()
        self.assertEqual(self.backend.last_refusal, "invalid_period_end")
        self.assertEqual(self.backend.invalid_outputs, 1)
        self.responder(lambda key: dict(id=key, status="invalid_unknown", stats=wire_reply(key)["stats"]))
        with self.assertRaises(Uncertain):
            await self.backend.prepare(self.payload)()
        self.assertTrue(self.backend.retired)
        self.assertEqual(self.backend.last_refusal, "invalid_period_end")

    async def test_known_invalid_input_and_model_output_are_bounded(self):
        await self.started()
        self.responder(lambda key: dict(id=key, status="invalid_input"))
        with self.assertRaisesRegex(fixture.Rejected, "input_budget"):
            await self.backend.prepare(self.payload)()
        self.responder(lambda key: dict(id=key, status="invalid_output", stats=wire_reply(key)["stats"]))
        with self.assertRaisesRegex(fixture.Rejected, "unavailable"):
            await self.backend.prepare(self.payload)()
        self.assertFalse(self.backend.retired)
        self.assertEqual((self.backend.invalid_inputs, self.backend.invalid_outputs), (1, 1))
        self.assertFalse(self.backend.stats[0]["valid"])
