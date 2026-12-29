"""Negative and success checks for an isolated synthetic transfer, no installer."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from checks.kit_verify import LOCKS, digest, verify


class Transfer(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.kit = self.root / "bundle"
        self.manifest = self.kit / "manifest.json"
        for key in LOCKS:
            p = self.root / key
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(b"lock")
        self.files = []
        for key in (
            "postgres/postgresql-17.12.tar.bz2",
            "wheels/local.whl",
            "web/" + "a" * 128 + ".tgz",
        ):
            p = self.kit / key
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(b"sample")
            self.files.append(
                {
                    "path": key,
                    "size": p.stat().st_size,
                    "sha256": digest(p),
                    "license": "fixture",
                    "version": "1",
                    "owner": "test",
                    "name": "test",
                    "origin": "fixture",
                }
            )
        self.sample = self.kit / "wheels/local.whl"
        self.pin = self.sign()

    def sign(self):
        self.manifest.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "scope": "synthetic_only",
                    "host": "macos-arm64",
                    "artifacts": self.files,
                    "locks": {key: digest(self.root / key) for key in LOCKS},
                }
            )
        )
        return digest(self.manifest)

    def test_success(self):
        self.assertEqual(verify(self.kit, self.pin, self.root)["artifacts"], self.files)

    def test_missing(self):
        self.sample.unlink()
        with self.assertRaisesRegex(ValueError, "missing or linked"):
            verify(self.kit, self.pin, self.root)

    def test_substitution_same_size(self):
        self.sample.write_bytes(b"change")
        with self.assertRaisesRegex(ValueError, "modified"):
            verify(self.kit, self.pin, self.root)

    def test_unlisted(self):
        (self.kit / "wheels/extra.whl").touch()
        with self.assertRaisesRegex(ValueError, "unexpected entry"):
            verify(self.kit, self.pin, self.root)

    def test_link(self):
        self.sample.unlink()
        self.sample.symlink_to(self.root / "uv.lock")
        with self.assertRaisesRegex(ValueError, "linked"):
            verify(self.kit, self.pin, self.root)

    def test_traversal(self):
        self.files[0]["path"] = "../outside"
        with self.assertRaisesRegex(ValueError, "path"):
            verify(self.kit, self.sign(), self.root)

    def test_lock_change(self):
        (self.root / "uv.lock").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "lock drift"):
            verify(self.kit, self.pin, self.root)

    def test_untrusted_manifest(self):
        self.manifest.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "untrusted"):
            verify(self.kit, self.pin, self.root)
