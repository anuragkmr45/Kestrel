import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import qualify_cuda as cuda


def device():
    return {"wsl_device": True, "driver": "621.47", "name": cuda.driver_media.SPEC["product"],
            "compute": "8.9", "bf16_equal": True, "shape": [512, 512], "torch": "2.12.0+cu130",
            "torch_cuda": "13.0", "vllm": "0.33.0", "cuda_api": 13050, "cuda_runtime": 13000,
            "total_mib": 20475, "free_before_mib": 18200, "peak_tensor_bytes": 4096000,
            "operation_ns": 12000000}


def inventory():
    sample = device()
    return {"schema": 1, "desktop_wsl2": True, "wsl": "2.7", "free_gib": 200, "driver_cuda": "13.5",
            "available_gib": 10, "engine": {"kernel": "WSL2", "arch": "amd64", "os": "linux", "memory_bytes": 2**34},
            "gpu": [{"model": sample["name"], "compute": sample["compute"], "driver": sample["driver"],
                     "total_mib": sample["total_mib"], "free_mib": sample["free_before_mib"],
                     "utilization_pct": 0}]}


def healthy():
    return {"adapter_healthy": True, "display_healthy": True, "display_faults": 0, "hardware_errors": 0,
            "boot_utc": "2026-01-01T00:00:00Z"}


class DeviceQualification(unittest.TestCase):
    def test_correct_shape_and_unknown_keys_not_exported(self):
        report = cuda.validate_device(device() | {"detail": "private"}, inventory())
        self.assertNotIn("detail", report)
        for key, value in (("wsl_device", 1), ("compute", "8.6"), ("driver", "536.96"),
                           ("torch_cuda", "12.9"), ("cuda_api", 12020), ("cuda_runtime", 13010),
                           ("vllm", "0.32.0"), ("free_before_mib", 200), ("total_mib", 4096),
                           ("operation_ns", True), ("bf16_equal", False), ("peak_tensor_bytes", 0)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                cuda.validate_device(device() | {key: value}, inventory())

    def test_disallows_replay_and_requires_similar_environment(self):
        first = {"phase": "before", "image": cuda.gpu_kit.IMAGE,
                 "script_sha256": cuda.engine.hash_file(cuda.SMOKE), "boot_utc": healthy()["boot_utc"],
                 "device": device()}
        with self.assertRaisesRegex(ValueError, "restart_required"):
            cuda.check_pair(first, first["boot_utc"])
        later = "2026-01-01T01:00:00Z"
        cuda.check_pair(first, later)
        for key in ("phase", "image", "script_sha256"):
            with self.assertRaisesRegex(ValueError, "unmatched"):
                cuda.check_pair(first | {key: "different"}, later)
        for changes in ({"display_faults": 1}, {"hardware_errors": 1}, {"display_healthy": False}):
            with self.assertRaises(ValueError):
                cuda.check_stability(healthy() | changes)

    def test_container_is_private_and_has_no_model(self):
        with (patch.object(cuda.gpu_kit, "inspect_local") as local,
              patch.object(subprocess, "run") as run):
            run.return_value.stdout = json.dumps(device()).encode()
            self.assertEqual(cuda.run_device(), device())
            local.assert_called_once()
        args, = run.call_args.args
        for option in ("--rm", "--pull=never", "--read-only", "--network=none", "--gpus=device=0",
                       "--user=65534:65534", "--memory=4g", "--entrypoint=python3", cuda.gpu_kit.DIGEST):
            self.assertIn(option, args)
        mounts = [item for item in args if item.startswith("--mount=")]
        self.assertEqual(mounts, [cuda.engine.mount(cuda.SMOKE, "/probe.py")])
        self.assertEqual(run.call_args.kwargs["timeout"], 180)

    def test_probe_timeout_cannot_stop_an_unrelated_container(self):
        other = {"Config": {"Labels": {"org.kestrel.smoke": "different"}}}
        with (patch.object(cuda.gpu_kit, "inspect_local"),
              patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired(["docker"], 180)),
              patch.object(cuda.engine, "docker", return_value=json.dumps([other])) as command,
              self.assertRaisesRegex(ValueError, "container_identity")):
            cuda.run_device()
        self.assertEqual(command.call_count, 1)
        self.assertEqual(command.call_args.args[:2], ("container", "inspect"))

    def test_two_phase_records_only_after_checks(self):
        state = healthy()
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(cuda.pilot_gates, "check") as gate,
              patch.object(cuda.driver_media, "check"),
              patch.object(cuda.driver_media, "probe", side_effect=lambda script:
                           inventory() if "Host" in script else copy.deepcopy(state)),
              patch.object(cuda, "run_device", return_value=device()) as run):
            store = Path(folder).resolve()
            (store / "evidence").mkdir()
            first = cuda.qualify(store)
            self.assertFalse(first["restart_observed"])
            with self.assertRaisesRegex(ValueError, "manual_restart"):
                cuda.qualify(store, first["pair"])
            self.assertEqual(run.call_count, 1)
            state["boot_utc"] = "2026-01-01T01:00:00Z"
            self.assertTrue(cuda.qualify(store, first["pair"])["restart_observed"])
            with self.assertRaisesRegex(ValueError, "prior_result"):
                cuda.qualify(store, first["pair"])
            self.assertEqual(run.call_count, 2)
            gate.assert_called_with("K19")
            self.assertEqual(len(list((store / "evidence").glob("*.json"))), 2)

    def test_early_stop_before_device_on_blocker(self):
        with (patch.object(cuda.pilot_gates, "check", side_effect=ValueError("hold")),
              patch.object(cuda, "run_device") as run, self.assertRaisesRegex(ValueError, "hold")):
            cuda.qualify(Path("."))
        run.assert_not_called()
