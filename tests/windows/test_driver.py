import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import driver_media as driver


def snapshot(upgraded=False):
    pin = driver.SPEC["release" if upgraded else "rollback"]
    state = {"signatures": dict.fromkeys(driver.SIGNATURES, True), "amd64": True, "build": "26300",
             "device_healthy": True, "display_signed": True, "display_version": pin["windows_version"],
             "matches_all_inf": True, "reboot_pending": False, "installer_active": False, "idle": True}
    host = {"os": "Microsoft Windows 11 Home", "build": "26300", "schema": 1, "desktop_wsl2": True,
            "wsl": "2.7.10.0", "engine": {"os": "linux", "arch": "amd64", "kernel": "WSL2", "memory_bytes": 2**34},
            "free_gib": 240, "available_gib": 10, "driver_cuda": "13.5" if upgraded else "12.2",
            "gpu": [{"driver": pin["version"], "compute": "8.9", "model": driver.SPEC["product"],
                     "utilization_pct": 0, "total_mib": 20475, "free_mib": 20186}]}
    return state, host


class DriverCheck(unittest.TestCase):
    def test_prerequisites_do_not_claim_qualification(self):
        for upgraded in (False, True):
            state, host = snapshot(upgraded)
            self.assertEqual(driver.inspect_state(state, host, upgraded)["qualification"], "pending")
            with self.assertRaisesRegex(ValueError, "unexpected_display_driver"):
                driver.inspect_state(state, host, not upgraded)

    def test_rejects_unsafe_maintenance_and_mismatches(self):
        state, host = snapshot()
        for name in ("amd64", "device_healthy", "display_signed", "matches_all_inf", "idle",
                     "reboot_pending", "installer_active"):
            with self.subTest(field=name), self.assertRaises(ValueError):
                driver.inspect_state(state | {name: not state[name]}, host)
        for key in driver.SIGNATURES:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "publisher"):
                driver.inspect_state(state | {"signatures": state["signatures"] | {key: False}}, host)
        for key, val in (("free_gib", 10), ("os", "unknown"), ("gpu", []), ("available_gib", 2)):
            with self.subTest(field=key), self.assertRaises(ValueError):
                driver.inspect_state(state, host | {key: val})
        host["gpu"][0]["utilization_pct"] = 11
        with self.assertRaisesRegex(ValueError, "gpu_in_use"):
            driver.inspect_state(state, host)
        state, host = snapshot(True)
        with self.assertRaisesRegex(ValueError, "capacity"):
            driver.inspect_state(state, host | {"driver_cuda": "12.2"}, after=True)

    def test_driver_trees_detect_changes_and_additions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            file = root / "setup.cfg"
            file.write_bytes(b"one")
            rows = {"setup.cfg": {"bytes": 3, "sha256": hashlib.sha256(b"one").hexdigest()}}
            pin = hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            self.assertEqual(driver.verify_tree(root, 1, pin), rows)
            file.write_bytes(b"two")
            with self.assertRaisesRegex(ValueError, "driver_tree"):
                driver.verify_tree(root, 1, pin)
            (root / "extra.dll").touch()
            with self.assertRaisesRegex(ValueError, "unexpected_driver_file"):
                driver.verify_tree(root, 1, pin)

    def test_failed_prerequisites_block_preflight(self):
        with (patch.object(driver, "store_root"), patch.object(driver, "verify_packages") as verify,
              patch.object(driver.pilot_gates, "check", side_effect=ValueError("not_eligible")) as gate,
              patch.object(driver.gpu_kit, "inspect_local") as image, self.assertRaisesRegex(ValueError, "eligible")):
            driver.check("install-check", Path("."))
        gate.assert_called_once_with("K19")
        verify.assert_not_called()
        image.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows installation safeguards")
    def test_setup_script_syntax_and_interactive_scope(self):
        script = driver.HERE / "Start-KestrelDriverSetup.ps1"
        command = (
            "$errors=$null; Get-ChildItem -Path deploy/windows -Filter '*.ps1' | ForEach-Object {"
            "[void][Management.Automation.Language.Parser]::ParseFile($_.FullName,[ref]$null,[ref]$errors);"
            "if ($errors.Count) {exit 1}}")
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                       cwd=driver.checks_image.ROOT, timeout=20, check=True)
        content = script.read_text(encoding="utf8")
        self.assertIn("if (-not $Install) { return }", content)
        self.assertIn("-Verb RunAs", content)
        self.assertIn("-ArgumentList '-n','Display.Driver'", content)
        self.assertNotRegex(content.lower(), r"restart-computer|shutdown\.exe|'-(s|noeula|clean|k)'")
