"""Negative and success checks for an isolated synthetic transfer, no installer."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from packaging.tags import parse_tag

from checks.kit_stage import active_packages, select_wheel
from checks.kit_verify import LOCKS, digest, verify


class TargetWheels(unittest.TestCase):
    def test_multi_platform_filename_needs_a_matching_installed_tag(self):
        prefix = "https://files.pythonhosted.org/packages/"
        arm = "cp312-cp312-macosx_11_0_arm64"
        file = "example-1-cp312-cp312-macosx_10_12_universal2.macosx_11_0_arm64.whl"
        native = dict(url=prefix + file)
        alternate = dict(url=prefix + "example-1-py3-none-any.whl")
        pkg = dict(name="example", version="1", wheels=[native, alternate])
        supported = parse_tag(arm) | parse_tag("py3-none-any")
        self.assertEqual(select_wheel(pkg, "Tag: " + arm, supported), (native, file))
        for metadata in ("", "Tag: cp312-cp312-win_amd64", "Tag: " + arm + "\nTag: py3-none-any"):
            with self.subTest(metadata=metadata), self.assertRaises(ValueError):
                select_wheel(pkg, metadata, supported)
        with self.assertRaisesRegex(ValueError, "identity"):
            select_wheel(pkg | dict(name="other"), "Tag: " + arm, supported)
        with self.assertRaisesRegex(ValueError, "origin"):
            select_wheel(
                pkg | dict(wheels=[dict(url="http://localhost/" + file)]), "Tag: " + arm, supported
            )

    def test_conditional_pin_is_evaluated_on_this_host(self):
        base = dict(name="base", version="1")
        native = dict(name="native-pkg", version="2")
        browser = dict(name="js-only", version="3")
        export = (
            'base==1\nnative_pkg==2 ; sys_platform != "emscripten"\n'
            'js-only==3 ; sys_platform == "emscripten"\n'
        )
        self.assertEqual(active_packages([base, native, browser], export), [base, native])

    def test_no_unpinned_or_missing_export(self):
        locked = [dict(name="base", version="1"), dict(name="native", version="2")]
        for variant in ("", "native>=1", "native==2.*", "native==3", "base==1", "native==2\nextra==1"):
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                active_packages(locked, "base==1\n" + variant)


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
