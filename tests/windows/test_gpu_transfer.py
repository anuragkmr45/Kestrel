import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import gpu_transfer as transfer


class OfflineTransfer(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.master = self.root / "images" / transfer.kit.ARCHIVE
        self.master.parent.mkdir()
        self.master.write_bytes(b"synthetic archive")
        self.pin = transfer.kit.seal(self.root, "vllm", [{
            "path": self.master.relative_to(self.root).as_posix(),
            "bytes": self.master.stat().st_size,
            "sha256": hashlib.sha256(self.master.read_bytes()).hexdigest(),
        }])
        self.members = transfer.paths("vllm", self.pin)

    def test_allowlist_and_pin(self):
        self.assertEqual(len(self.members), 2)
        self.assertEqual(len(transfer.paths("4b", self.pin)), 15)
        for comp, pin in (("9b", self.pin), ("vllm", "main"), ("4b", self.pin[:16])):
            with self.assertRaisesRegex(ValueError, "bad_transfer_pin"):
                transfer.paths(comp, pin)

    def test_receiver_imports_from_only_the_staged_modules(self):
        work = self.root / "work"
        transfer.engine.copy_inputs(work, transfer.MODULES)
        proc = subprocess.run(
            [sys.executable, "-B", "-E", "-m", "deploy.windows.gpu_kit", "--help"],
            cwd=work, capture_output=True, timeout=12)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(b"verify", proc.stdout)

    def test_wrong_digest_blocks_copy(self):
        wrong = self.pin[:-1] + ("0" if self.pin[-1] != "0" else "1")
        with patch.object(transfer, "copy_media") as copy, self.assertRaisesRegex(ValueError, "manifest_mismatch"):
            transfer.receive(self.root, "vllm", wrong)
        copy.assert_not_called()

    def test_space_and_path_checks_precede_writes(self):
        dest = self.root / "tmp"
        with patch.object(transfer.shutil, "disk_usage") as usage:
            usage.return_value.free = 40 * transfer.kit.GIB
            with self.assertRaisesRegex(ValueError, "space"):
                transfer.copy_media(self.root, dest, self.members)
            with self.assertRaisesRegex(ValueError, "bad_member"):
                transfer.copy_media(self.root, dest, [Path("../escape")])
        self.assertFalse(dest.exists())

    def test_negative_only_changes_disposable_copy(self):
        dest = self.root / "tmp"
        with patch.object(transfer.shutil, "disk_usage") as usage:
            usage.return_value.free = 50 * transfer.kit.GIB
            transfer.copy_media(self.root, dest, self.members)
        transfer.reject_alteration(dest, "vllm", self.pin, self.members[1])
        self.assertEqual((dest / self.members[1]).read_bytes(), b"synthetic archive")
        self.assertEqual(self.master.read_bytes(), b"synthetic archive")
        with self.assertRaisesRegex(ValueError, "fresh_destination"):
            transfer.copy_media(self.root, dest, self.members)

    def test_copy_restored_on_failed_assertion(self):
        dest = self.root / "tmp"
        with patch.object(transfer.shutil, "disk_usage") as usage:
            usage.return_value.free = 50 * transfer.kit.GIB
            transfer.copy_media(self.root, dest, self.members)
        with patch.object(transfer.kit, "verify"), self.assertRaisesRegex(ValueError, "tampering_accepted"):
            transfer.reject_alteration(dest, "vllm", self.pin, self.members[1])
        self.assertEqual((dest / self.members[1]).read_bytes(), b"synthetic archive")

    def test_verification_runs_without_device_or_network(self):
        with (patch.object(transfer.engine, "require_local"), patch.object(transfer.engine, "docker") as docker,
              patch.object(transfer.shutil, "disk_usage") as usage,
              patch.object(transfer.kit, "verify", side_effect=[None, ValueError("archive_mismatch")])):
            usage.return_value.free = 50 * transfer.kit.GIB
            transfer.receive(self.root, "vllm", self.pin)
        args = docker.call_args.args
        self.assertIn("--network=none", args)
        self.assertIn("--pull=never", args)
        self.assertIn(transfer.engine.BASE, args)
        self.assertFalse(any(a.startswith("--gpus") for a in args))
        self.assertEqual(len([a for a in args if a.startswith("--mount") and a.endswith(",readonly")]), 2)
        self.assertFalse(list(self.root.glob("kestrel-gpu-copy-*")))
