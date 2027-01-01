"""No daemon. A held package cannot dispatch even the first load."""

import hashlib
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from checks.install import MIGRATIONS
from scripts.portable import images as kit
from scripts.portable.teststage import COPIES, SOURCES
from scripts.validation import compose_restore as rehearsal
from scripts.validation.oci import inspect_image
from tests.contract.test_oci import packed
from tests.contract.test_stage_inputs import source_layer, source_pins


class Release(unittest.TestCase):
    def test_all_web_and_testing_sources_are_pinned_before_import(self):
        doc = kit.release()
        expected = (
            "apps/web/app/page.tsx",
            "apps/web/lib/api/transport.ts",
            "apps/web/lib/turn-window.ts",
            "apps/web/next.config.ts",
            "deploy/docker/web/server.mjs",
        )
        self.assertEqual(tuple(doc["web_overlay"]), expected)
        original = kit.digest
        self.assertEqual(tuple(doc["history_overlay"]), kit.HISTORY_OVERLAY)
        self.assertEqual(tuple(doc["rollback_overlay"]), kit.ROLLBACK_OVERLAY)
        self.assertEqual(
            kit.ROLLBACK_OVERLAY,
            (
                "checks/install.py",
                "db/015_turn_order.sql",
                "src/kestrel/control/history.py",
                "src/kestrel/adapters/inference/private.py",
            ),
        )
        self.assertLessEqual(
            set(kit.ROLLBACK_OVERLAY), set(kit.HISTORY_OVERLAY) | set(doc["api_overlay"])
        )
        for name in (*expected, *SOURCES, *doc["api_overlay"], *kit.HISTORY_OVERLAY):
            with (
                self.subTest(name=name),
                patch.object(
                    kit,
                    "digest",
                    side_effect=lambda path, target=name: (
                        "0" * 64 if path == kit.ROOT / target else original(path)
                    ),
                ),
                self.assertRaisesRegex(ValueError, "deployment input"),
            ):
                kit.release()

    def test_recovery_requires_each_backport_on_both_readers(self):
        doc = kit.release()
        expected = [
            f"{name} {hashlib.sha256((kit.ROOT / name).read_bytes()).hexdigest()}"
            for paths in (*MIGRATIONS.values(), kit.ROLLBACK_OVERLAY)
            for name in paths
        ]
        for role, reference in (("previous", rehearsal.OLD), ("api", rehearsal.CURRENT)):
            for received in (True, False):
                pin = doc["images"][role]["manifest" if received else "index"]
                for changed in (None, *kit.ROLLBACK_OVERLAY):
                    with (
                        self.subTest(role=role, received=received, changed=changed),
                        patch.object(rehearsal, "docker") as docker,
                    ):
                        actual = [
                            line if line.split()[0] != changed else line.split()[0] + " " + "0" * 64
                            for line in expected
                        ]
                        docker.side_effect = [
                            SimpleNamespace(stdout=pin.encode()),
                            SimpleNamespace(stdout="\n".join(actual).encode()),
                        ]
                        if changed:
                            with self.assertRaisesRegex(RuntimeError, "rollback inventory"):
                                rehearsal.image(reference, received=received)
                        else:
                            self.assertEqual(rehearsal.image(reference, received=received), pin)
                        self.assertEqual(docker.call_args.args[-4:], kit.ROLLBACK_OVERLAY)

    def test_only_confirmed_absence_can_authorize_import(self):
        ref = "sha256:" + "a" * 64
        with patch.object(kit, "docker") as call:
            call.return_value = SimpleNamespace(returncode=1, stderr=b"service unavailable")
            with self.assertRaises(ValueError):
                kit.present(ref, "postgres")
            call.return_value = SimpleNamespace(
                returncode=1,
                stderr=("Error response from daemon: No such image: " + ref + "\n").encode(),
            )
            self.assertFalse(kit.present(ref, "postgres"))

    def test_development_release_checks(self):
        doc = kit.release()
        self.assertEqual({k: list(v) for k, v in MIGRATIONS.items()}, doc["migrations"])
        self.assertTrue(
            all(path in doc["inputs"] for ledger in doc["migrations"].values() for path in ledger)
        )
        for key in ("manifest", "index"):
            self.assertEqual(len(kit.USERS), len({ref[key] for ref in doc["images"].values()}))
        for variant, services in kit.VARIANTS.items():
            raw = kit.profile(doc, variant).decode()
            self.assertEqual(raw.count("pull_policy: never"), len(services))
            self.assertEqual(raw.count("build: !reset null"), len(services))
            self.assertNotIn("kestrel-local", raw)
            self.assertIn(doc["images"]["draft" if variant == "boards" else "superset"]["manifest"], raw)
        with patch.object(kit, "LOCK_PIN", "f" * 64), self.assertRaises(ValueError):
            kit.release()

    def test_wrong_platform_and_network_daemon_denied(self):
        with patch.dict(os.environ, {"DOCKER_HOST": "invalid"}), patch.object(kit, "docker") as call:
            with self.assertRaises(ValueError):
                kit.engine()
            call.assert_not_called()
        with patch.dict(os.environ, clear=True), patch.object(kit, "docker") as call:
            call.return_value.stdout = b"tcp://not-local"
            with self.assertRaises(ValueError):
                kit.engine()
            call.side_effect = [SimpleNamespace(stdout=s) for s in (b"unix:///local", b"linux/amd64")]
            with self.assertRaises(ValueError):
                kit.engine()
            with self.assertRaises(ValueError):
                kit.present("example:mutable", "node")


class Receive(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(StringIO()))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        images, components, records = {}, {}, {}
        for name, user in kit.USERS.items():
            path = self.path / (name + ".tar")
            copies = tuple(map(source_layer, COPIES)) if name == "tests" else ()
            pin = packed(path, user=user, sample=name, copies=copies)
            path.chmod(0o400)
            observed = inspect_image(path, pin, "arm64")
            entry = {"index": "sha256:" + pin, "manifest": observed["manifest"]}
            if name == "draft":
                entry["archive"] = pin
            images[name] = entry
            components[name] = {
                "image": entry["manifest" if name == "draft" else "index"],
                "system": [1],
                "python": [1],
                "build_dependencies": [1],
            }
            records[name] = dict(bytes=path.stat().st_size, sha256=pin, **observed)
        self.inputs = source_pins()
        doc = {"images": images, "inputs": self.inputs}
        self.enterContext(patch.object(kit, "release", return_value=doc))
        for key in kit.VARIANTS:
            kit.save(self.path / f"compose.{key}.yaml", kit.profile(doc, key))
        notices = kit.save(self.path / kit.NOTICES, kit.encoded(components))
        self.summary = {
            "version": 1,
            "release_sha256": kit.LOCK_PIN,
            "platform": kit.PLATFORM,
            "components": notices,
            "images": records,
        }
        self.pin = kit.save(self.path / kit.INDEX, kit.encoded(self.summary))["sha256"]

    def rejected(self, pin=None):
        with patch.object(kit, "engine") as daemon, patch.object(kit.subprocess, "run") as run:
            with self.assertRaises((ValueError, RuntimeError, OSError)):
                kit.receive(self.path, pin or self.pin, install=True)
            daemon.assert_not_called()
            run.assert_not_called()

    def test_complete_receipt_no_docker_needed(self):
        with patch.object(kit, "engine") as engine:
            kit.receive(self.path, self.pin)
            engine.assert_not_called()
        self.rejected("0" * 64)
        self.rejected("bad")
        self.path.chmod(0o750)
        self.rejected()

    def test_no_load_if_last_image_or_notice_mismatch(self):
        for name in ("draft.tar", kit.NOTICES, "compose.boards.yaml"):
            file = self.path / name
            before = file.read_bytes()
            file.chmod(0o600)
            file.write_bytes(before[:-1] + b"!")
            file.chmod(0o400)
            self.rejected()
            file.chmod(0o600)
            file.write_bytes(before)
            file.chmod(0o400)
        self.summary["images"]["tests"]["platform"] = "linux/amd64"
        (self.path / kit.INDEX).unlink()
        self.rejected(kit.save(self.path / kit.INDEX, kit.encoded(self.summary))["sha256"])

    def test_reject_old_script_even_in_a_fully_pinned_image(self):
        self.inputs["scripts/validation/compose_core.py"] = "0" * 64
        self.rejected()

    def test_reject_named_import_or_substituted_role_even_with_new_digest(self):
        for kw in ({"tagged": True}, {"user": "root"}, {"user": "node", "sample": "substitute"}):
            p = self.path / "web.tar"
            p.unlink()
            pin = packed(p, **kw)
            p.chmod(0o400)
            self.summary["images"]["web"]["sha256"] = pin
            (self.path / kit.INDEX).unlink()
            self.rejected(kit.save(self.path / kit.INDEX, kit.encoded(self.summary))["sha256"])

    def test_no_paths_or_foreign_members(self):
        rogue = self.path / "unexpected"
        rogue.touch()
        self.rejected()
        rogue.unlink()
        (self.path / "previous.tar").unlink()
        (self.path / "previous.tar").symlink_to(self.path / "api.tar")
        self.rejected()

    def test_install_reuses_existing_and_loads_only_from_verified_handles(self):
        with (
            patch.object(kit, "engine"),
            patch.object(kit.shutil, "disk_usage", return_value=SimpleNamespace(free=99 * kit.GIB)),
            patch.object(kit, "present", side_effect=[False, True] + [True] * (len(kit.USERS) - 1)),
            patch.object(kit, "installed_order") as layers,
            patch.object(kit.subprocess, "run") as load,
        ):
            load.return_value.returncode = 0
            kit.receive(self.path, self.pin, install=True)
            load.assert_called_once()
            args, kw = load.call_args
            self.assertEqual(
                args[0], ["docker", "image", "load", "--platform", "linux/arm64", "--quiet"]
            )
            self.assertTrue(kw["stdin"].closed)
            self.assertEqual(layers.call_count, len(kit.USERS))

    def test_changed_existing_layer_prevents_missing_load(self):
        with (
            patch.object(kit, "engine"),
            patch.object(kit, "present", side_effect=[False, True]),
            patch.object(kit, "docker", return_value=SimpleNamespace(stdout=b"[]")),
            patch.object(kit.subprocess, "run") as load,
        ):
            with self.assertRaises(ValueError):
                kit.receive(self.path, self.pin, install=True)
            load.assert_not_called()

    def test_failed_or_uncertain_import_stops(self):
        with (
            patch.object(kit, "engine"),
            patch.object(kit.shutil, "disk_usage", return_value=SimpleNamespace(free=99 * kit.GIB)),
            patch.object(kit, "present", return_value=False),
            patch.object(kit.subprocess, "run") as load,
        ):
            load.return_value.returncode = 0
            with self.assertRaises(ValueError):
                kit.receive(self.path, self.pin, install=True)
            load.assert_called_once()
