"""Verified Docker stdin, using only a disposable tar or a child that reads bytes."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

from deploy.windows import image_load as load, portable
from tests.windows.test_layer_check import make_image


class ImageHandle(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "images" / load.gpu_kit.ARCHIVE
        self.path.parent.mkdir()
        pin = make_image(self.path)
        self.enterContext(patch.object(load.gpu_kit, "DIGEST", pin))
        self.pin = pin
        data = self.path.read_bytes()
        self.row = portable.member("images/" + self.path.name, len(data), sha256(data).hexdigest())

    def hold(self):
        return load.prepared(self.path, self.pin, self.row, monotonic() + 10)

    def test_hash_and_full_immutable_chain_use_same_read_handle_for_child(self):
        child = ("import hashlib,sys; "
                 "print(hashlib.file_digest(sys.stdin.buffer,'sha256').hexdigest())")
        with self.hold() as archive:
            self.assertEqual(archive.stream.tell(), 0)
            self.assertEqual(len(archive.order), 3)
            self.assertEqual(archive.order[0], archive.order[2])
            result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", child],
                                    stdin=archive.stream, shell=False, capture_output=True, timeout=10, check=True)
            self.assertEqual(result.stdout.decode().strip(), self.row["sha256"])
            self.assertFalse(result.stderr)
            with (patch.object(load.checks_image, "require_local"), patch.object(subprocess, "run") as run,
                  self.assertRaisesRegex(ValueError, "archive_position")):
                archive.load()
            run.assert_not_called()
        self.assertTrue(archive.stream.closed)

    @unittest.skipUnless(os.name == "nt", "Windows share-mode check")
    def test_windows_refuses_a_second_writer_or_rename_until_release(self):
        with self.path.open("r+b"), self.assertRaises(PermissionError):
            with self.hold():
                self.fail("already open for writing")
        other = self.path.with_name("moved.tar")
        with self.hold():
            with self.assertRaises(PermissionError), self.path.open("r+b"):
                self.fail("writer entered")
            with self.assertRaises(PermissionError):
                self.path.rename(other)
        self.assertFalse(other.exists())
        self.assertEqual(sha256(self.path.read_bytes()).hexdigest(), self.row["sha256"])
        with self.path.open("r+b") as writable:
            self.assertTrue(writable.writable())

    def test_fails_closed_on_content_name_size_or_position_change(self):
        with patch.object(load.layer_check, "measure_image") as measure:
            for change in (dict(path="images/other.tar"), dict(bytes=True), dict(bytes=self.row["bytes"] + 1),
                           dict(sha256="a" * 64)):
                with self.subTest(error=next(iter(change))), patch.dict(self.row, change), self.assertRaises(ValueError):
                    with self.hold():
                        self.fail("invalid input accepted")
            measure.assert_not_called()
        with self.assertRaisesRegex(ValueError, "archive_changed"):
            with self.hold() as archive, patch.object(load.layer_check, "identity", return_value=(0, 0, 0, 0)):
                archive.intact()
        self.assertTrue(archive.stream.closed)

    def test_failure_and_timeout_never_repeat_or_reopen_by_name(self):
        for error in (subprocess.TimeoutExpired([], 10), subprocess.CalledProcessError(1, [])):
            with (self.assertRaises(type(error)), self.hold() as archive,
                  patch.object(load.checks_image, "require_local") as local,
                  patch.object(subprocess, "run", side_effect=error) as run):
                archive.load()
            local.assert_called_once_with()
            run.assert_called_once_with(["docker", "image", "load", "--platform=linux/amd64", "--quiet"],
                                        stdin=archive.stream, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        timeout=1800, shell=False, check=True)
            self.assertTrue(archive.stream.closed)

    def test_newly_loaded_image_must_match_every_ordered_position(self):
        with self.hold() as archive:
            with patch.object(load.layer_check, "installed_order", return_value=archive.order):
                archive.compare()
            for chain in (archive.order[:2], archive.order[1:] + archive.order[:1], []):
                with (patch.object(load.layer_check, "installed_order", return_value=chain),
                      self.assertRaisesRegex(ValueError, "installed_layer_order")):
                    archive.compare()
