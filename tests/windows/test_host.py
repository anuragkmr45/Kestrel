import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import checks_image as kit
from deploy.windows.readiness import evaluate


def host():
    return {"schema": 1, "desktop_wsl2": True, "wsl": "2.7.10.0",
            "engine": {"os": "linux", "arch": "x86_64", "kernel": "linux-WSL2", "memory_bytes": 2**34},
            "free_gib": 180, "available_gib": 12, "driver_cuda": "13.0",
            "gpu": [{"driver": "580.01", "compute": "8.9",
                     "total_mib": 20475, "free_mib": 16380}]}


class Readiness(unittest.TestCase):
    def test_only_static(self):
        report = evaluate(host())
        self.assertFalse(report["qualified"])
        self.assertEqual(report["static_blockers"], [])
        self.assertEqual(report["planned_gpu_mib"], 16380)

    def test_blockers(self):
        for key, value, code in [
            ("engine", None, "engine_unverified"), ("desktop_wsl2", False, "wsl2_missing"),
            ("driver_cuda", "12.2", "cuda_api_below_image_or_unknown"),
            ("available_gib", float("nan"), "host_memory_unknown"),
            ("free_gib", 179.99, "review_storage_budget"),
            ("gpu", [], "need_single_visible_gpu"),
        ]:
            with self.subTest(key=key):
                self.assertIn(code, evaluate(host() | {key: value})["static_blockers"])
        with self.assertRaises(ValueError):
            evaluate({"schema": 2})

    def test_driver_and_vram(self):
        h = host()
        h["gpu"][0].update(driver="536.96", compute="8.6", free_mib=16379)
        self.assertEqual(evaluate(h)["static_blockers"],
                         ["driver_below_floor_or_unknown", "insufficient_free_vram"])
        self.assertIn("compute_capability", evaluate(h, "challenger")["static_blockers"])
        h["gpu"][0].update(driver="?", free_mib=True)
        self.assertIn("vram_unknown", evaluate(h)["static_blockers"])

    @unittest.skipUnless(os.name == "nt", "local Windows instrumentation")
    def test_inventory_does_not_contact_remote_context(self):
        env = os.environ | {"DOCKER_HOST": "tcp://invalid.invalid:1234"}
        commands = [[sys.executable, "-B", "-m", "deploy.windows.windows_probe"]]
        policy = subprocess.check_output(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                                         "Get-ExecutionPolicy"], timeout=10).strip()
        if policy in (b"RemoteSigned", b"Unrestricted", b"Bypass"):
            commands.append(["powershell.exe", "-NoProfile", "-File", str(kit.HERE / "Get-KestrelHost.ps1")])
        for cmd in commands:
            raw = subprocess.check_output(cmd, env=env, timeout=65)
            report = json.loads(raw)
            self.assertIsNone(report["engine"])
            self.assertNotIn(os.environ["COMPUTERNAME"].lower(), raw.decode().lower())
            self.assertNotIn(os.environ["USERPROFILE"].lower(), raw.decode().lower())


class PortableChecks(unittest.TestCase):
    def test_lock_and_stage_inputs(self):
        self.assertGreater(len(kit.wheel_pins()), 3)
        with tempfile.TemporaryDirectory() as td:
            staged = Path(td)
            kit.copy_inputs(staged)
            self.assertTrue((staged / "checks/verify.py").is_file())
            for forbidden in (".git", ".private", "evidence", "models", ".env"):
                self.assertFalse((staged / forbidden).exists())

    def test_wheel_damage_or_omission(self):
        with tempfile.TemporaryDirectory() as td, patch.object(kit, "wheel_pins") as pins:
            root = Path(td)
            wheel = root / "sample-1-py3-none-any.whl"
            wheel.write_bytes(b"test content")
            pins.return_value = {wheel.name: kit.hash_file(wheel)}
            kit.verify_wheels(root)
            wheel.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "Unverified"):
                kit.verify_wheels(root)
            wheel.unlink()
            with self.assertRaisesRegex(ValueError, "Missing"):
                kit.verify_wheels(root)
            shutil.copyfile(kit.LOCK, root / "unknown")
            with self.assertRaises(ValueError):
                kit.verify_wheels(root)

    def test_remote_refusal(self):
        with patch.dict(os.environ, {"DOCKER_HOST": "tcp://invalid.invalid:1234"}), patch.object(kit, "docker") as cli:
            with self.assertRaises(ValueError):
                kit.require_local()
            cli.assert_not_called()
        with patch.dict(os.environ, {}, clear=True), patch.object(kit, "docker", return_value="ssh://remote"):
            with self.assertRaises(ValueError):
                kit.require_local()

    def test_container_isolation(self):
        with patch.object(kit, "docker") as cli:
            kit.test()
            for call in cli.call_args_list:
                for flag in ("--network=none", "--read-only", "--cap-drop=ALL",
                             "--pull=never", "--user=65534:65534"):
                    self.assertIn(flag, call.args)
                binds = [a for a in call.args if a.startswith("--mount=")]
                self.assertEqual(len(binds), 1)
                self.assertTrue(binds[0].endswith("target=/work,readonly"))
