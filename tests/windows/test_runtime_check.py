"""Compatibility diagnostics never run a model or grant permission to start a service."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import gpu_kit, resident, runtime_check as rc, runtime_probe as rp, runtime_worker as worker

HOST = {"gpu": [{"total_mib": 20475}]}
DEVICE = dict(collective="one_rank", kernel="bf16_rms_norm", kernel_equal=True, operation_ns=500000,
              free_mib=19200, total_mib=20474, peak_allocated_bytes=20000)
SAMPLE = dict(rc.COMMON, device=DEVICE)


class Compatibility(unittest.TestCase):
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
