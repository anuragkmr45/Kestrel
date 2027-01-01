"""Only synthetic disposable media. No Docker daemon or network is used by these tests."""
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import offline_checks as cpu, offline_install as guest


class Transfer(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.store = self.tmp / "source"
        self.target = self.tmp / "transfer"
        self.wheels = self.store / "checks/wheels"
        self.wheels.mkdir(parents=True)
        self.images = self.store / "images"
        self.images.mkdir()
        self.wheel = self.wheels / "rpds_py-1.0-cp312.whl"
        self.wheel.write_bytes(b"wheel")
        pin = sha256(b"wheel").hexdigest()
        self.enterContext(patch.object(cpu, "wheel_metadata",
                                      return_value={self.wheel.name: (pin, "rpds_py", "1.0", "MIT")}))
        records = []
        for name, image, _, _, *labels in cpu.IMAGES:
            data = json.dumps({"manifests": [{"digest": image}]}).encode()
            archive = self.images / name
            with tarfile.open(archive, mode="w") as tar:
                entry = tarfile.TarInfo("index.json")
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
            records.append((name, image, archive.stat().st_size, cpu.kit.hash_file(archive), *labels))
        self.enterContext(patch.object(cpu, "IMAGES", records))

    def transfer(self):
        rows = cpu.inventory(self.store)
        with redirect_stdout(io.StringIO()) as log:
            digest = cpu.transfer(self.store, self.target, rows)
        self.assertIn("missing_wheel_rpds_py", log.getvalue())
        self.assertIn("modified_wheel_rpds_py", log.getvalue())
        self.assertEqual(sha256(cpu.encode(rows)).hexdigest(), digest)
        return digest

    def test_round_trip_is_deterministic_and_scoped(self):
        (self.images / "unrelated.tar").write_bytes(b"preserve")
        digest = self.transfer()
        guest.verify_receipt(self.target, digest)
        self.assertEqual(cpu.inventory(self.store), cpu.inventory(self.target))
        self.assertEqual(self.wheel.read_bytes(), b"wheel")
        self.assertFalse((self.target / "images/unrelated.tar").exists())
        for row in cpu.inventory(self.target):
            self.assertTrue(all(row[k] for k in ("origin", "owner", "bytes", "sha256", "version", "license")))
            self.assertFalse(Path(row["path"]).is_absolute())
        with self.assertRaises(FileExistsError):
            cpu.transfer(self.store, self.target, cpu.inventory(self.store))

    def test_same_size_mutation_stops_host_and_receiver(self):
        digest = self.transfer()
        (self.target / self.wheel.relative_to(self.store)).write_bytes(b"WH33L")
        with self.assertRaisesRegex(ValueError, "receipt_mismatch"):
            guest.verify_receipt(self.target, digest)
        with self.assertRaisesRegex(ValueError, "modified_wheel_rpds_py"):
            cpu.inventory(self.target)

    def test_wrong_image_or_archive(self):
        with patch.object(cpu, "IMAGES", [(r[0], "sha256:" + "0" * 64, *r[2:]) for r in cpu.IMAGES]):
            with self.assertRaisesRegex(ValueError, "wrong_image"):
                cpu.inventory(self.store)
        archive = self.images / cpu.IMAGES[0][0]
        archive.write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "modified_archive"):
            cpu.inventory(self.store)
        archive.unlink()
        with self.assertRaisesRegex(ValueError, "missing_archive"):
            cpu.inventory(self.store)

    def test_conflicting_manifest_preserved(self):
        payload = cpu.encode(cpu.inventory(self.store))
        digest = cpu.save(self.store, payload)
        self.assertEqual(cpu.save(self.store, payload), digest)
        manifest, = self.store.glob("kestrel-cpu-*.json")
        manifest.write_bytes(b"mismatch")
        with self.assertRaisesRegex(ValueError, "modified_manifest"):
            cpu.save(self.store, payload)
        self.assertEqual(manifest.read_bytes(), b"mismatch")
        with self.assertRaisesRegex(ValueError, "receipt_mismatch"):
            guest.verify_receipt(self.store, digest)

    def test_reject_additional_wheel_or_transfer_file(self):
        digest = self.transfer()
        (self.target / "extra").write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "unexpected_file"):
            guest.verify_receipt(self.target, digest)
        (self.wheels / "extra.whl").write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "unexpected_wheel"):
            cpu.inventory(self.store)

    def test_multiple_links_rejected(self):
        os.link(self.wheel, self.tmp / "alias")
        with self.assertRaisesRegex(ValueError, "unsafe_wheel"):
            cpu.inventory(self.store)

    def test_invalid_paths_and_duplicate_entries(self):
        rows = cpu.inventory(self.store)
        for invalid in ([rows[0], rows[0]], [rows[0] | {"path": "images/../unexpected.tar"}]):
            with self.subTest(duplicate=len(invalid) == 2):
                digest = cpu.save(self.store, cpu.encode(invalid))
                with self.assertRaisesRegex(ValueError, "bad_member|unexpected_path"):
                    guest.verify_receipt(self.store, digest)

    def test_inspection_precedes_container_and_preserves_local_tags(self):
        rows = cpu.inventory(self.store)
        with (patch.object(cpu.kit, "require_local"),
              patch.object(cpu.kit, "docker", return_value=json.dumps([{
                  "Architecture": "amd64", "Os": "linux", "Descriptor": {"digest": "wrong"}
              }])) as docker, self.assertRaisesRegex(ValueError, "local_image_drift")):
            cpu.rehearse(self.store, rows)
        self.assertEqual(docker.call_count, 1)
        self.assertEqual(docker.call_args.args[:2], ("image", "inspect"))

    def test_isolation_and_immutable_image_ids(self):
        with (patch.object(cpu, "require_engine"), patch.object(cpu.kit, "docker") as docker,
              redirect_stdout(io.StringIO())):
            cpu.rehearse(self.store, cpu.inventory(self.store))
        self.assertEqual(docker.call_count, 2)
        for invocation, pin in zip(docker.call_args_list, (cpu.BASE, cpu.CHECKS), strict=True):
            args = invocation.args
            self.assertEqual(args[0], "run")
            for flag in ("--pull=never", "--network=none", "--read-only", "--user=65534:65534",
                         "--security-opt=no-new-privileges", "--cap-drop=ALL", pin):
                self.assertIn(flag, args)
            self.assertTrue(all(a.endswith(",readonly") for a in args if a.startswith("--mount=")))
            self.assertFalse(any("docker.sock" in a or a.startswith("--publish") for a in args))


class Pins(unittest.TestCase):
    def test_authoritative_lock_and_changed_input(self):
        self.assertEqual(len(cpu.wheel_metadata()), 32)
        self.assertEqual(cpu.kit.IMAGE, "kestrel-checks:" + cpu.IMAGES[1][4])
        with patch.object(cpu, "LOCK_SHA", "0" * 64), self.assertRaisesRegex(ValueError, "modified_lock"):
            cpu.wheel_metadata()

    def test_external_store_and_independent_digest(self):
        with self.assertRaisesRegex(ValueError, "use_external_store"):
            cpu.store_root(cpu.kit.ROOT)
        with self.assertRaisesRegex(ValueError, "bad_digest"):
            guest.verify_receipt(cpu.kit.ROOT, "../untrusted")
        with self.assertRaisesRegex(ValueError, "wrong_runtime"):
            with patch.object(guest.sys, "platform", "win32"):
                guest.rebuild("0" * 64, "0" * 64)
