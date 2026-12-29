import shutil
import tempfile
import unittest
from pathlib import Path

from checks.fallback import ROOT, validation


class FrozenFallback(unittest.TestCase):
    def test_changed_holdout_or_manifest_must_not_be_accepted(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for entry in (ROOT / "SHA256SUMS").read_text().splitlines():
                filename = entry.split("  ")[1]
                target = root / "eval/fallback/v1" / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / filename, target)
            suite = root / "eval/fallback/v1"
            shutil.copyfile(ROOT / "SHA256SUMS", suite / "SHA256SUMS")
            self.assertEqual(len(validation(suite)["cases"]), 10)
            (suite / "holdout.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "changed_fixture"):
                validation(suite)
            (suite / "SHA256SUMS").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "unreviewed_manifest"):
                validation(suite)
