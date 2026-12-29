"""K35. Synthetic bytes only. Verify the importer fails closed before database access."""

import json
import os
import tempfile
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from apps import migrate
from scripts.backup.logical import (
    INDEX,
    MAX_BYTES,
    STORES,
    Pin,
    Store,
    approved,
    private_writer,
    seal,
    verified,
)
from scripts.restore.logical import restore


class ArchiveControls(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.files = {}
        for name in STORES:
            data = b"PGDMP" + name.encode()
            with private_writer(self.root / (name + ".dump")) as f:
                f.write(data)
                seal(f)
            self.files[name] = dict(size=len(data), sha256=sha256(data).hexdigest())
        self.doc = dict(
            version=1, major=17, image="sha256:" + "a" * 64, architecture="linux/arm64", files=self.files
        )
        raw = json.dumps(self.doc).encode()
        with private_writer(self.root / INDEX) as f:
            f.write(raw)
            seal(f)
        self.pin = Pin(sha256(raw).hexdigest(), self.doc["image"], self.doc["architecture"])

    def rejected(self):
        with patch("scripts.restore.logical.approved") as database:
            with self.assertRaises((RuntimeError, OSError)):
                restore(None, self.root, self.pin)
            database.assert_not_called()

    def test_only_sealed_and_entire_inventory(self):
        with verified(self.root, self.pin) as files:
            self.assertEqual(set(files), set(STORES))
            for service, f in files.items():
                self.assertEqual(f.read(), b"PGDMP" + service.encode())
            self.assertTrue(all(not f.closed for f in files.values()))
        self.assertTrue(all(f.closed for f in files.values()))
        with self.assertRaises(FileExistsError):
            private_writer(self.root / INDEX)
        (self.root / "extra").touch()
        self.rejected()
        (self.root / "extra").unlink()
        (self.root / "bi-db.dump").unlink()
        self.rejected()

    def test_wrong_pin_platform_major_or_manifest(self):
        for changes in (dict(digest="0" * 64), dict(architecture="linux/amd64"), dict(image="wrong")):
            with self.subTest(changes=changes):
                with self.assertRaises(RuntimeError):
                    with verified(self.root, replace(self.pin, **changes)):
                        self.fail()
        path = self.root / INDEX
        path.chmod(0o600)
        path.write_bytes(json.dumps(self.doc | dict(major=16)).encode())
        path.chmod(0o400)
        self.rejected()
        self.pin = replace(self.pin, digest=sha256(path.read_bytes()).hexdigest())
        self.rejected()

    def test_corrupt_last_member_rejected_before_first_import(self):
        path = self.root / "bi-db.dump"
        path.chmod(0o600)
        path.write_bytes(b"PGDMPbi-dB")
        path.chmod(0o400)
        self.rejected()
        path.chmod(0o600)
        with path.open("wb") as f:
            f.truncate(MAX_BYTES + 1)
        path.chmod(0o400)
        self.rejected()

    def test_invalid_links_and_permissions(self):
        path = self.root / "warehouse.dump"
        self.root.chmod(0o755)
        self.rejected()
        self.root.chmod(0o700)
        path.chmod(0o444)
        self.rejected()
        path.chmod(0o400)
        with tempfile.TemporaryDirectory(dir=self.root.parent) as area:
            moved = Path(area) / "hold"
            os.link(path, moved)
            self.rejected()
            path.unlink()
            path.symlink_to(moved)
            self.rejected()

    def test_non_qa_selection_and_live_clients_denied(self):
        from unittest.mock import Mock

        trial = Mock()
        trial.name = "kestrel-mac"
        with self.assertRaises(RuntimeError):
            approved(trial)
        trial.compose.assert_not_called()
        trial.name = "kestrel-qa-" + "a" * 16
        trial.compose.return_value.stdout = b"control\nwarehouse\nbi-db\nworker\n"
        with self.assertRaises(RuntimeError):
            approved(trial)
        with (
            patch.dict(os.environ, {"KESTREL_QA_PROJECT": "kestrel-mac"}),
            patch.object(migrate, "admin") as admin,
        ):
            with self.assertRaises(RuntimeError):
                migrate.prepare_empty("control")
            admin.assert_not_called()

    def test_all_destinations_checked_before_any_mutation(self):
        def target(_, name):
            return Store(name, "start", self.pin.image, STORES[name], self.pin.architecture)

        for bad in ("bi|17|f", "bi|16|t", "warehouse|17|t", "bi|17|t\nextra"):
            with (
                self.subTest(last=bad),
                patch("scripts.restore.logical.approved"),
                patch("scripts.restore.logical.cluster", side_effect=target),
                patch("scripts.restore.logical.docker") as inspect,
                patch("scripts.restore.logical.fresh_db") as create,
            ):
                inspect.side_effect = [
                    SimpleNamespace(stdout=x.encode()) for x in ("control|17|t", "warehouse|17|t", bad)
                ]
                with self.assertRaisesRegex(RuntimeError, "target already initialized"):
                    restore(None, self.root, self.pin)
                self.assertEqual(inspect.call_count, 3)
                create.assert_not_called()
