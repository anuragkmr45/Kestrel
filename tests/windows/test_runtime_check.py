"""Compatibility diagnostics never run a model or grant permission to start a service."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import (gpu_kit, resident, runtime_check as rc, runtime_probe as rp, runtime_worker as worker,
                            stage_model)

HOST = {"gpu": [{"total_mib": 20475}]}
DEVICE = dict(collective="one_rank", kernel="bf16_rms_norm", kernel_equal=True, operation_ns=500000,
              free_mib=19200, total_mib=20474, peak_allocated_bytes=20000)
SAMPLE = dict(rc.COMMON, device=DEVICE)


class Compatibility(unittest.TestCase):
    def test_attention_mounts_only_synthetic_control_and_environment_probe(self):
        for device, fp8 in ((False, False), (True, True)):
            with self.assertRaisesRegex(ValueError, "invalid_mode"):
                rc.command("test", device, fp8=fp8, attention="flash")
        cmd = rc.command("test", True, attention="flash")
        self.assertEqual([v for v in cmd if v.startswith("--mount=")],
                         [rc.kit.mount(rc.PROBE, "/probe.py"), rc.kit.mount(rc.ATTENTION, "/attention.py")])
        self.assertEqual(cmd[-5:], [gpu_kit.DIGEST, "-I", "-B", "/attention.py", "--device"])
        self.assertTrue({"--read-only", "--pull=never", "--network=none", "--log-driver=none", "--cap-drop=ALL",
                         "--gpus=device=0", "--memory=5g", "--memory-swap=5g", "--cpus=2"} <= set(cmd))

    def test_attention_report_checks_all_fields_and_guards(self):
        row = dict(fa=2, prefill=528, decode=1, cache_exact=True, guard_intact=True,
                   weights=False, engine_started=False, prefill_error=1 / 128, decode_error=0.,
                   operation_ns=1500000, free_mib=19200, total_mib=20474, peak_allocated_bytes=10**7)
        self.assertEqual(rc.validate_attention(row, HOST), row)
        for change in (dict(fa=3), dict(prefill=527), dict(decode=True), dict(guard_intact=False),
                       dict(weights=True), dict(engine_started=0), dict(cache_exact=False), dict(operation_ns=0),
                       dict(prefill_error=0.00782), dict(decode_error=float("nan")), dict(prefill_error=-.001),
                       dict(decode_error=True), dict(free_mib=12), dict(total_mib=20200), dict(extra=True),
                       dict(peak_allocated_bytes=2**20), dict(peak_allocated_bytes=2**30)):
            with self.subTest(keys=list(change)), self.assertRaises(ValueError):
                rc.validate_attention({**row, **change}, HOST)
        with self.assertRaises(ValueError):
            rc.validate_attention({k: v for k, v in row.items() if k != "decode_error"}, HOST)

    def test_recurrent_must_recover_a_nonzero_decode_from_history_alone(self):
        cmd = rc.command("test", True, attention="gdn")
        self.assertEqual(cmd[:-1], rc.command("test", True, attention="flash")[:-1])
        self.assertEqual(cmd[-1], "--recurrent")
        for mode, device, fp8 in (("gdn", False, False), ("gdn", True, True), ("other", True, False)):
            with self.assertRaisesRegex(ValueError, "invalid_mode"):
                rc.command("test", device, attention=mode, fp8=fp8)
        row = dict(backend="triton_gdn", prefill=65, decode=1, conv_exact=True, guard_intact=True, zero_value=True,
                   weights=False, engine_started=False, prefill_error=1/1024, decode_error=0., conv_error=1/128,
                   state_before_error=1/256, state_after_error=1/256, decode_signal=.005, operation_ns=5*10**9,
                   free_mib=19200, total_mib=20474, peak_allocated_bytes=10**7,
                   cold_peak_bytes=267 * 2**20, cold_other_bytes=12 * 2**20, tuning_cycles=2, cold_ns=41*10**9)
        self.assertEqual(rc.validate_attention(row, HOST, "gdn"), row)
        for mode in ("flash", "new"):
            with self.assertRaises(ValueError):
                rc.validate_attention(row, HOST, mode)
        for change in (dict(prefill=64), dict(backend="unknown"), dict(guard_intact=False), dict(conv_exact=1),
                       dict(zero_value=False), dict(conv_error=.008), dict(prefill_error=.001), dict(decode_error=.001),
                       dict(state_before_error=.004), dict(state_after_error=.004), dict(decode_signal=1/256),
                       dict(decode_signal=float("inf")), dict(state_before_error=float("nan")),
                       dict(engine_started=True), dict(peak_allocated_bytes=4000000), dict(operation_ns=61*10**9),
                       dict(cold_peak_bytes=289*2**20), dict(cold_peak_bytes=256*2**20), dict(cold_ns=61*10**9),
                       dict(cold_other_bytes=33*2**20), dict(tuning_cycles=0), dict(peak_allocated_bytes=33*2**20)):
            with self.subTest(keys=list(change)), self.assertRaises(ValueError):
                rc.validate_attention({**row, **change}, HOST, "gdn")

    def test_first_use_buffer_requires_matching_source_size_and_release(self):
        probe = rc.attention_probe
        origin = dict(name="get_empty_cache_for_benchmark", filename="/lib/triton/backends/nvidia/driver.py")
        small = dict(addr=2, action="alloc", size=16)
        create = dict(addr=3, action="alloc", size=probe.SCRATCH, frames=[origin])
        free = dict(addr=3, action="free_completed", size=probe.SCRATCH)
        done = dict(small, action="free_completed")
        self.assertEqual(probe.tuning_buffers([small, create, free, create, free, done]), (2, 16))
        for extra in ([], [create], [free], [create, create, free], [create, dict(free, size=1)],
                      [create, dict(free, addr=4)], [create, dict(free, action="free_requested")],
                      [dict(create, frames=[dict(origin, name="other")]), free],
                      [dict(create, frames=[dict(origin, filename="unverified")]), free],
                      [dict(create, size=probe.SCRATCH-1), dict(free, size=probe.SCRATCH-1)],
                      [create, free, {"action": "oom"}], [create, free, dict(small, addr=4, size=33*2**20)],
                      [create, free] * (probe.EVENT_LIMIT // 2)):
            with self.assertRaises(ValueError):
                probe.tuning_buffers([small, *extra, done])

    def test_attention_requires_explicit_device_and_k19(self):
        with (patch.object(rc.runtime_log, "measure"),
              patch.object(rc.compose, "device_preflight", side_effect=ValueError("dependencies")) as gate,
              patch.object(rc, "execute") as run):
            with self.assertRaisesRegex(ValueError, "device_required"):
                rc.attention_check(False)
            gate.assert_not_called()
            with self.assertRaisesRegex(ValueError, "dependencies"):
                rc.attention_check(True)
            run.assert_not_called()
        with (patch.object(rc.pilot_gates, "check", side_effect=ValueError("hold")) as gate,
              patch.object(rc.gpu_kit, "inspect_local") as inspect, self.assertRaisesRegex(ValueError, "hold")):
            rc.execute(HOST, attention="flash")
        gate.assert_called_once_with("K19")
        inspect.assert_not_called()

    def test_attention_binds_profile_boot_and_idle_worker_without_writing_a_receipt(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(rc.runtime_log, "measure"),
              patch.object(rc.compose, "device_preflight", return_value=(HOST, "boot")),
              patch.object(resident, "check_machine"), patch.object(resident, "store", return_value=Path(tmp).resolve()),
              patch.object(rc.kit, "require_local"), patch.object(resident, "pending", return_value=False) as held,
              patch.object(resident, "existing", return_value=False), patch.object(stage_model, "verify_file") as verify,
              patch.object(rc.driver_media, "probe"), patch.object(rc.qualify_cuda, "check_stability",
              return_value="boot") as boot, patch.object(rc, "execute", return_value="control") as run):
            folder = Path(tmp).resolve() / "models" / stage_model.PIN["revision"]
            folder.mkdir(parents=True)
            target = folder / "config.json"
            for heads in (8, 16):
                target.write_text(json.dumps({"text_config": dict(num_attention_heads=heads, num_key_value_heads=4,
                                                                   head_dim=256)}))
                if heads == 8:
                    with self.assertRaisesRegex(ValueError, "attention_dimensions"):
                        rc.attention_check(True)
                    run.assert_not_called()
            held.return_value = True
            with self.assertRaisesRegex(ValueError, "resident"):
                rc.attention_check(True)
            run.assert_not_called()
            held.return_value = False
            self.assertEqual(rc.attention_check(True), "control")
            run.assert_called_once_with(HOST, attention="flash")
            verify.assert_called_with(target, stage_model.expected_files()["config.json"])
            previous = target.read_bytes()
            for dtype in ("bfloat16", "float32"):
                profile = dict(linear_num_key_heads=16, linear_num_value_heads=32, linear_key_head_dim=128,
                               linear_value_head_dim=128, linear_conv_kernel_dim=4, mamba_ssm_dtype=dtype,
                               hidden_act="silu")
                target.write_text(json.dumps({"text_config": profile}))
                if dtype == "bfloat16":
                    with self.assertRaisesRegex(ValueError, "recurrent_dimensions"):
                        rc.attention_check(True, "gdn")
                    self.assertEqual(run.call_count, 1)
            self.assertEqual(rc.attention_check(True, "gdn"), "control")
            run.assert_called_with(HOST, attention="gdn")
            target.write_bytes(previous)
            boot.return_value = "later"
            with self.assertRaisesRegex(ValueError, "probe_changed"):
                rc.attention_check(True)
            self.assertFalse((Path(tmp) / "evidence").exists())

    def test_fixed_offline_command(self):
        for device in (False, True):
            cmd = rc.command("test", device)
            self.assertEqual(cmd.count(rc.gpu_kit.DIGEST), 1)
            self.assertEqual(cmd[-1], "--device" if device else "--cpu")
            self.assertFalse(any("models/" in v or "docker.sock" in v or v.startswith("--publish") for v in cmd))
            self.assertEqual(["--gpus=device=0"] if device else [], [v for v in cmd if v.startswith("--gpus")])
            self.assertIn("--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m", cmd)
            self.assertEqual("--env=TRITON_CACHE_DIR=/run/kestrel-cache/triton" in cmd, device)
            mounts = [v for v in cmd if v.startswith("--mount=")]
            self.assertEqual(mounts, [rc.kit.mount(rc.PROBE, "/probe.py")])
            for flag in ("--read-only", "--pull=never", "--network=none", "--log-driver=none", "--cap-drop=ALL",
                         "--security-opt=no-new-privileges", "--memory=5g", "--memory-swap=5g", "--user=65534:65534"):
                self.assertIn(flag, cmd)

    def test_no_gpu_or_docker_before_gates(self):
        with (patch.object(rc.compose, "device_preflight", side_effect=ValueError("dependencies")),
              patch.object(rc, "execute") as run, self.assertRaisesRegex(ValueError, "dependencies")):
            rc.device_check()
        run.assert_not_called()

    def test_fail_closed_on_dependency_drift_or_unexpected_exporter(self):
        used = rp.ROOTS | {str(i) for i in range(199 - len(rp.ROOTS))}
        names = used | {rp.EXPORTER} | {"other" + str(i) for i in range(77)}
        active, all_issues = {rp.NCCL}, {rp.NCCL, rp.OTEL}
        rp.validate_closure(used, active, names, all_issues)
        for args in (((used - {"1"}) | {rp.EXPORTER}, active, names, all_issues),
                     (used, all_issues, names, all_issues), (used, active, names, all_issues | {("unknown",)}),
                     (used, active, names, active), (used, set(), names, all_issues)):
            with self.assertRaisesRegex(ValueError, "dependency_drift"):
                rp.validate_closure(*args)

    def test_worker_rejects_missing_or_redirected_export_settings(self):
        self.assertEqual(rp.DISABLED, worker.NO_EXPORT)
        worker.check_telemetry(worker.NO_EXPORT, {})
        for k, v in worker.NO_EXPORT.items():
            self.assertIn("--env=" + k + "=" + v, resident.LIMITS)
        for env, modules in (({}, {}), (dict(worker.NO_EXPORT, OTEL_TRACES_EXPORTER="otlp"), {}),
                             (dict(worker.NO_EXPORT, OTEL_EXPORTER_OTLP_ENDPOINT="external"), {}),
                             (worker.NO_EXPORT, {"opentelemetry.exporter.otlp.common.trace": None})):
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                worker.check_telemetry(env, modules)

    def test_output_types_and_headroom(self):
        rc.validate(SAMPLE, HOST)
        rc.validate(dict(rc.COMMON, device=None))
        for change in (dict(kernel_equal=1), dict(kernel="other"), dict(free_mib=100), dict(total_mib=20480),
                       dict(operation_ns=True), dict(operation_ns=61 * 10**9), dict(collective="world"),
                       dict(raw="unknown"), dict(peak_allocated_bytes=2**30)):
            with self.assertRaises(ValueError):
                rc.validate(dict(SAMPLE, device={**DEVICE, **change}), HOST)
        for change in (dict(raw="data"), dict(weights=True), dict(external_export=0), dict(device=None),
                       dict(in_memory_spans=1), dict(pip_conflicts=0), dict(nccl_runtime=23007)):
            with self.assertRaises(ValueError):
                rc.validate({**SAMPLE, **change}, HOST)
        with self.assertRaisesRegex(ValueError, "unexpected_device"):
            rc.validate(SAMPLE)

    def test_timeout_stops_only_own_verified_container(self):
        with (patch.object(gpu_kit, "inspect_local"), patch.object(rc.subprocess, "run",
              side_effect=subprocess.TimeoutExpired(["docker"], 150)), patch.object(rc, "stop_own") as stop):
            with self.assertRaises(subprocess.TimeoutExpired):
                rc.execute(None)
            self.assertRegex(stop.call_args.args[0], "^kestrel-runtime-[0-9a-f]{32}$")
        ident, name = "a" * 64, "test"
        for owner in (name, "other"):
            row = {"Config": {"Image": gpu_kit.DIGEST, "Labels": {rc.LABEL: owner}}, "Id": ident, "Name": "/" + name}
            with patch.object(rc.kit, "docker", side_effect=[ident, json.dumps([row]), ""]) as docker:
                if name == owner:
                    rc.stop_own(name)
                    docker.assert_called_with("stop", "--time=10", ident, capture=True, timeout=20)
                else:
                    with self.assertRaisesRegex(ValueError, "container_identity"):
                        rc.stop_own(name)
                    self.assertEqual(docker.call_count, 2)

    def test_runtime_evidence_is_separate_and_bound_to_image_script_and_boot(self):
        boot = "2025-01-04T01:00:00Z"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "evidence").mkdir()
            self.assertIsNone(rc.current(root, HOST, boot))
            file = root / "evidence" / "runtime-compat-control.json"
            receipt = dict(image=gpu_kit.DIGEST, script_sha256=rc.kit.hash_file(rc.PROBE), boot_utc=boot,
                           observed=datetime.now(timezone.utc).isoformat(), result=SAMPLE)
            file.write_text(json.dumps(receipt))
            self.assertEqual(rc.current(root, HOST, boot), SAMPLE)
            for change in (dict(image="other"), dict(script_sha256="changed"), dict(boot_utc="earlier")):
                file.write_text(json.dumps({**receipt, **change}))
                self.assertIsNone(rc.current(root, HOST, boot))
            for change in (dict(observed="2024-01-01T00:00:00Z"), dict(extra=0), dict(result={})):
                file.write_text(json.dumps({**receipt, **change}))
                with self.assertRaises(ValueError):
                    rc.current(root, HOST, boot)
