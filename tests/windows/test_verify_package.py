"""Independent receiver checks against isolated, tiny local fixtures."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import verify_package as v

REV = "1" * 40


def entry(name, payload):
    return dict(path=name, bytes=len(payload), sha256=sha256(payload).hexdigest())


class Transfer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.carrier = Path(temp.name).resolve()
        self.release = self.carrier / "releases" / REV
        self.source = self.release / "source"
        self.media = self.carrier / "media"
        (self.source / "tests").mkdir(parents=True)
        self.media.mkdir()
        (self.source / "tests/check.py").write_bytes(b"# example")
        (self.media / "kit.tar").write_bytes(b"kit")
        self.doc = dict(format=v.FORMAT, revision=REV, platform=v.PLATFORM,
                        source=[entry("tests/check.py", b"# example")], media=[entry("kit.tar", b"kit")])
        self.pin = self.write()

    def write(self):
        data = v.encode(self.doc)
        (self.release / "release.json").write_bytes(data)
        return sha256(data).hexdigest()

    def test_verifies_without_importing_repository_modules(self):
        args = [sys.executable, "-I", "-S", "-B", v.__file__, "--carrier", str(self.carrier),
                "--revision", REV, "--trusted-sha256", self.pin]
        process = subprocess.run(args, capture_output=True, timeout=10)
        self.assertEqual(process.returncode, 0)
        self.assertIn(b'"media_bytes": 3', process.stdout)
        self.assertEqual(v.verify(self.carrier, REV, self.pin)["source_files"], 1)
        (self.media / "kit.tar").write_bytes(b"bad")
        self.assertNotEqual(subprocess.run(args, capture_output=True, timeout=10).returncode, 0)

    def test_rejects_wrong_pin_before_processing_any_paths(self):
        with (patch.object(v.json, "loads") as decode, patch.object(v, "layout") as check,
              self.assertRaises(ValueError)):
            v.verify(self.carrier, REV, "0" * 64)
        decode.assert_not_called()
        check.assert_not_called()
        with self.assertRaises(ValueError):
            v.verify(self.carrier, "../escape", self.pin)
        for key, value in (("platform", "linux/arm64"), ("format", 1), ("revision", "0" * 40)):
            self.doc[key] = value
            with self.assertRaises(ValueError):
                v.verify(self.carrier, REV, self.write())
            self.doc[key] = {"platform": v.PLATFORM, "format": v.FORMAT, "revision": REV}[key]

    def test_unexpected_entries_and_changed_content(self):
        file = self.source / "tests/check.py"
        file.write_bytes(b"# Example")
        with self.assertRaises(ValueError):
            v.verify(self.carrier, REV, self.pin)
        file.write_bytes(b"# example")
        for root in (self.carrier, self.release.parent, self.release, self.source / "tests", self.media):
            extra = root / "unexpected"
            extra.mkdir()
            with self.assertRaises(ValueError):
                v.verify(self.carrier, REV, self.pin)
            extra.rmdir()
        file.unlink()
        with self.assertRaises(ValueError):
            v.verify(self.carrier, REV, self.pin)

    def test_multiple_releases_require_explicit_sender_selection(self):
        sibling = self.release.with_name("2" * 40)
        sibling.mkdir()
        (sibling / "ignored").write_bytes(b"previous release")
        with self.assertRaises(ValueError):
            v.verify(self.carrier, REV, self.pin)
        reviewed = v.verify(self.carrier, REV, self.pin, sender=True)
        self.assertEqual(reviewed["revision"], REV)
        for extra in (self.carrier / "unreviewed", self.release.parent / "latest",
                      self.release.parent / ("3" * 40)):
            with self.subTest(name=extra.name), self.assertRaises(ValueError):
                extra.write_bytes(b"unexpected")
                v.verify(self.carrier, REV, self.pin, sender=True)
            extra.unlink()

    def test_sidecars_only_allowed_during_copy_without_ambiguity(self):
        names = {"kit.tar"}
        file = self.media / "kit.tar"
        sidecar = self.media / "kit.tar.partial"
        file.rename(sidecar)
        v.layout(self.media, names, resuming=True)
        with self.assertRaises(ValueError):
            v.layout(self.media, names)
        with self.assertRaises(ValueError):
            v.layout(self.media, names | {"kit.tar.partial"}, resuming=True)
        file.write_bytes(b"kit")
        with self.assertRaises(ValueError):
            v.layout(self.media, names, resuming=True)

    def test_platform_reserved_names_and_malformed_rows(self):
        for name in ("", ".", "..", "a/../b", "a//b", "/absolute", "a/b.", "x:y", "a\\b", "LPT2.py",
                     "AUX", "NUL.tar", ".git/HEAD", ".env", "x /b", "COM2", "C:/test", "a/" * 9 + "z"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                v.check_path(name)
        r = entry("a", b"a")
        for rows in ([], [r, r], [r, dict(r, path="A")], [dict(r, bytes=True)], [dict(r, bytes=-1)],
                     [dict(r, sha256="notpinned")], [dict(r, extra=0)], [dict(r, path="b"), r]):
            with self.assertRaises(ValueError):
                v.check_rows(rows)
        with self.assertRaises(ValueError):
            v.unique([("x", 1), ("x", 2)])

    def test_hardlink_or_reparse_flag_cannot_leave_the_tree(self):
        file = self.media / "kit.tar"
        os.link(file, self.carrier / "other")
        with self.assertRaises(ValueError):
            v.verify(self.carrier, REV, self.pin)
        info = file.lstat()
        with patch.object(v.Path, "lstat") as mock:
            mock.return_value.st_mode = info.st_mode
            mock.return_value.st_nlink = 1
            mock.return_value.st_file_attributes = v.stat.FILE_ATTRIBUTE_REPARSE_POINT
            with self.assertRaises(ValueError):
                v.ordinary(file)
