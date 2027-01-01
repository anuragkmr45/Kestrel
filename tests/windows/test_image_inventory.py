"""No real images, telemetry or package changes required for offline inventory controls."""
from email.message import Message
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import image_inventory as inv, inventory_guest as guest


def sample(pip=0):
    rows = dict(system=[dict(copyright=None)], packages=[
        dict(name=n, license="review", notices=["a" * 64]) for n in ("lib-one", "LIB_ONE")],
        os="test", release="1", python="3.12.16", pip_exit=pip,
        pip_output=sorted(inv.runtime_probe.PIP_FINDINGS) if pip else ["No broken requirements found."])
    return json.dumps(rows).encode("utf8")


class Inventory(unittest.TestCase):
    def test_no_image_implicitly_loads_models_or_contacts_registry(self):
        for label, (image, digest) in inv.LOCK.items():
            cmd = inv.command(label)
            self.assertEqual(len(digest), 64)
            self.assertEqual(cmd.count(image), 1)
            self.assertEqual([v for v in cmd if v.startswith("--mount=")], [inv.kit.mount(inv.SCRIPT, "/inventory.py")])
            self.assertFalse(any(v.startswith(("--publish", "--gpus", "--privileged")) for v in cmd))
            for flag in ("--read-only", "--network=none", "--pull=never", "--platform=linux/amd64",
                         "--user=65534:65534", "--cap-drop=ALL", "--log-driver=none"):
                self.assertIn(flag, cmd)

    def test_notice_hash_and_license_are_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "NOTICE"
            self.assertIsNone(guest.notice(file))
            file.write_bytes(b"example")
            self.assertEqual(guest.notice(file), sha256(b"example").hexdigest())
        for license_id in ("MIT", "Apache-2.0", "BSD-3-Clause AND MIT"):
            info = Message()
            info["License-Expression"] = license_id
            self.assertEqual(guest.license_id(info), license_id)
        for value in ("https://example.invalid", "UNKNOWN", "x" * 120, "developer@example.invalid"):
            info = Message()
            info["License"] = value
            self.assertEqual(guest.license_id(info), "review")

    def test_distinguishes_effective_names_and_does_not_hide_findings(self):
        for label, exit_code in (("base", 0), ("runtime", 1)):
            raw = sample(exit_code)
            with patch.dict(inv.LOCK, {label: ("image", sha256(raw).hexdigest())}):
                view = inv.summarize(label, raw)
                self.assertEqual((view["distributions"], view["unique_names"]), (2, 1))
                self.assertEqual((view["system_notices"], view["license_review"], view["pip_exit"]), (0, 2, exit_code))
                with self.assertRaisesRegex(ValueError, "inventory_drift"):
                    inv.summarize(label, raw + b" ")
            with patch.dict(inv.LOCK, {label: ("image", sha256(sample(1-exit_code)).hexdigest())}):
                with self.assertRaisesRegex(ValueError, "unexpected_dependency_result"):
                    inv.summarize(label, sample(1-exit_code))

    def test_repeat_is_idempotent_and_conflicts_are_retained(self):
        raw = sample()
        with (tempfile.TemporaryDirectory() as tmp, patch.object(inv.cpu, "require_engine"),
              patch.object(inv.gpu_kit, "inspect_local"),
              patch.object(inv, "LOCK", {"checks": ("checks", sha256(raw).hexdigest())}),
              patch.object(inv.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, raw + b"\n"))):
            root = Path(tmp).resolve()
            self.assertEqual(inv.collect(root), inv.collect(root))
            path = root / inv.filename("checks")
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "inventory_drift"):
                inv.collect(root)
            self.assertEqual(path.read_bytes(), b"changed")
