"""Exercise transfer, space limits and import order without changing an engine or repository."""
from hashlib import sha256
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from deploy.windows import portable as p

REV = "a" * 40
ALL = {pin for pin, _ in p.IMAGES}


class Portable(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src, self.dst = self.root / "src", self.root / "target"
        self.src.mkdir()
        self.dst.mkdir()
        self.raw = b"offline"
        self.row = p.member("kit.tar", len(self.raw), sha256(self.raw).hexdigest())
        (self.src / "kit.tar").write_bytes(self.raw)
        self.space = self.enterContext(patch.object(p.shutil, "disk_usage",
                                                    return_value=SimpleNamespace(free=p.RESERVE + 9999)))

    def transfer(self):
        return p.transfer(self.src, self.dst, [self.row])

    def test_resume_and_idempotent_match(self):
        (self.dst / "kit.tar.partial").write_bytes(b"off")
        self.assertEqual(self.transfer(), 4)
        self.assertEqual((self.dst / "kit.tar").read_bytes(), self.raw)
        self.assertFalse((self.dst / "kit.tar.partial").exists())
        self.assertEqual(self.transfer(), 0)
        (self.dst / "kit.tar.partial").write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "ambiguous_copy"):
            self.transfer()

    def test_modified_or_short_unverified_files_are_never_replaced(self):
        for name in ("kit.tar.partial", "kit.tar"):
            path = self.dst / name
            path.write_bytes(b"bad")
            with self.assertRaises(ValueError):
                self.transfer()
            self.assertEqual(path.read_bytes(), b"bad")
        self.assertEqual((self.src / "kit.tar").read_bytes(), self.raw)

    def test_space_and_source_drift_fail_before_install(self):
        self.space.return_value.free = p.RESERVE + len(self.raw) - 1
        with self.assertRaisesRegex(ValueError, "disk_reserve"):
            self.transfer()
        self.assertEqual(list(self.dst.iterdir()), [])
        self.space.return_value.free += 1
        (self.src / "kit.tar").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "file_conflict"):
            self.transfer()
        self.assertFalse((self.dst / "kit.tar").exists())

    def test_small_complete_carrier_and_untrusted_receiver(self):
        carrier = self.root / "carrier"
        with (patch.object(p.coordination, "gpu_commit", return_value=REV),
              patch.object(p, "pack_control", return_value=([], 0)),
              patch.object(p, "source_rows", return_value=[self.row]),
              patch.object(p.kit, "ROOT", self.src), patch.object(p, "verified_media", return_value=[self.row])):
            result = p.pack(self.src, carrier)
            self.assertEqual(result["copied_bytes"], 2 * len(self.raw))
            self.assertEqual(p.pack(self.src, carrier)["copied_bytes"], 0)
            pin = result["receipt"]
            self.assertEqual(p.receive(carrier, REV, pin)["media_bytes"], len(self.raw))
            (carrier / "media" / "kit.tar").write_bytes(b"changed")
            with (patch.object(p, "local_images") as engine, self.assertRaises(ValueError)):
                p.receive(carrier, REV, pin, self.dst / "Kestrel" / "development")
            engine.assert_not_called()
            self.assertFalse((self.dst / "Kestrel").exists())

    def test_no_untrusted_junction_path_or_in_tree_copy(self):
        with self.assertRaises(ValueError):
            p.directory(self.dst, "../out")
        with patch.object(p.kit, "ROOT", self.dst), self.assertRaisesRegex(ValueError, "external_target_required"):
            self.transfer()
        with self.assertRaisesRegex(ValueError, "external_carrier_required"):
            p.pack(self.src, self.root)

    def pack_two(self):
        cache = self.root / "local"
        with (patch.object(p.coordination, "gpu_commit", return_value=REV) as commit,
              patch.object(p, "pack_control", return_value=([], 0)),
              patch.object(p, "source_rows", return_value=[self.row]),
              patch.object(p.kit, "ROOT", self.src), patch.object(p, "verified_media", return_value=[self.row])):
            pin = p.pack(self.src, cache)["receipt"]
            commit.return_value = "b" * 40
            p.pack(self.src, cache)
        return cache, pin

    def test_export_pins_one_release_and_resumes_verified_bytes_only(self):
        cache, pin = self.pack_two()
        media = self.dst / "media"
        media.mkdir()
        (media / "kit.tar.partial").write_bytes(self.raw[:3])
        before = self.dst / "releases"
        with patch.object(p, "local_images") as daemon:
            report = p.export_release(cache, REV, pin, self.dst)
            daemon.assert_not_called()
        receipt_size = (before / REV / "release.json").stat().st_size
        self.assertEqual(report["copied_bytes"], 2 * len(self.raw) + receipt_size - 3)
        self.assertEqual(report["receipt"], pin)
        self.assertEqual([f.name for f in before.iterdir()], [REV])
        self.assertEqual(len(list((cache / "releases").iterdir())), 2)
        self.assertEqual(p.export_release(cache, REV, pin, self.dst)["copied_bytes"], 0)
        self.assertEqual(p.check.verify(self.dst, REV, pin)["media_files"], 1)
        with patch.object(p, "verified_media") as component, self.assertRaises(ValueError):
            p.receive(cache, REV, pin, self.root / "installed")
        component.assert_not_called()

    def test_export_rejects_mixed_targets_before_copy_and_preserves_conflicts(self):
        cache, pin = self.pack_two()
        for target in (self.root, cache, cache / "export", p.kit.ROOT / "copy"):
            with self.assertRaisesRegex(ValueError, "separate_output"):
                p.export_release(cache, REV, pin, target)
        for extra in (self.dst / "extra", self.dst / "releases" / ("b" * 40), self.dst / "media" / "wrong"):
            extra.mkdir(parents=True)
            with patch.object(p, "transfer") as transfer, self.assertRaises(ValueError):
                p.export_release(cache, REV, pin, self.dst)
            transfer.assert_not_called()
            extra.rmdir()
        conflict = self.dst / "media" / "kit.tar.partial"
        conflict.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "partial_mismatch"):
            p.export_release(cache, REV, pin, self.dst)
        self.assertEqual(conflict.read_bytes(), b"bad")

    def test_export_checks_pin_source_and_space_before_copying_content(self):
        cache, pin = self.pack_two()
        self.space.return_value.free = p.RESERVE + 1
        with self.assertRaisesRegex(ValueError, "disk_reserve"):
            p.export_release(cache, REV, pin, self.dst)
        self.assertFalse(any(f.is_file() for f in self.dst.rglob("*")))
        with patch.object(p, "transfer") as transfer:
            with self.assertRaises(ValueError):
                p.export_release(cache, REV, "0" * 64, self.dst)
            (cache / "media" / "kit.tar").write_bytes(b"tamper")
            with self.assertRaises(ValueError):
                p.export_release(cache, REV, pin, self.dst)
            transfer.assert_not_called()

    def test_export_cli_uses_selected_revision_and_rejects_a_different_receipt(self):
        cache, pin = self.pack_two()
        argv = ["portable", "export", "--carrier", str(cache), "--revision", REV,
                "--destination", str(self.dst), "--trusted-sha256", pin]
        with patch.object(p.sys, "argv", argv), patch("builtins.print") as output:
            p.main()
            report = p.json.loads(output.call_args.args[0])
            self.assertEqual((report["revision"], report["receipt"]), (REV, pin))
            argv[-1] = "0" * 64
            with self.assertRaises(ValueError):
                p.main()
            output.assert_called_once()

    def test_source_must_match_reviewed_git_tree(self):
        oid = p.hashlib.sha1(b"blob 7\0offline", usedforsecurity=False).hexdigest()
        tree = ("100644 blob " + oid + "\tkit.tar\0").encode()
        with (patch.object(p.kit, "ROOT", self.src), patch.object(p, "INPUTS", ("*.tar",)),
              patch.object(p.coordination, "gpu_commit", return_value=REV),
              patch.object(p.coordination, "git", side_effect=[tree, b"", tree, tree])):
            self.assertEqual(p.source_rows(REV), [self.row])
            (self.src / "kit.tar").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "uncommitted_input"):
                p.source_rows(REV)
            (self.src / "kit.tar").write_bytes(self.raw)
            (self.src / "other.tar").write_bytes(b"additional")
            with self.assertRaisesRegex(ValueError, "untracked_input"):
                p.source_rows(REV)

    def test_foreign_tag_and_other_engine_refused(self):
        store = '[["driver-type","io.containerd.snapshotter.v1"]]'
        with patch.object(p.kit, "require_local"), patch.object(p.kit, "docker") as docker:
            docker.side_effect = [store, p.kit.IMAGE + " " + p.cpu.BASE]
            with self.assertRaisesRegex(ValueError, "local_tag_conflict"):
                p.local_images()
            docker.side_effect = ["[]"]
            with self.assertRaisesRegex(ValueError, "local_image_store"):
                p.local_images()
            docker.side_effect = [store, "<none>:<none> " + p.cpu.CHECKS]
            self.assertNotIn(p.cpu.CHECKS, p.local_images())
            docker.side_effect = [store, p.kit.IMAGE + " " + p.cpu.CHECKS]
            self.assertEqual(p.local_images(), {p.cpu.CHECKS})

    def test_skip_present_load_only_missing_then_inspect(self):
        self.space.return_value.free = 90 * p.gpu.GIB
        rows = self.image_rows()
        missing = ALL - {p.gpu.DIGEST}
        with (patch.object(p.image_load.subprocess, "run") as docker, patch.object(p.cpu, "require_engine"),
              patch.object(p.layer_check, "measure_image", return_value=({}, ["layer"])),
              patch.object(p.layer_check, "installed_order", return_value=["layer"]) as order,
              patch.object(p.kit, "require_local"),
              patch.object(p.gpu, "inspect_local") as inspect, patch.object(p, "local_images") as ids):
            self.assertEqual(p.import_missing(self.src, ALL, rows), 0)
            self.assertEqual(order.call_count, 3)
            docker.assert_not_called()
            ids.side_effect = [missing, ALL]
            self.assertEqual(p.import_missing(self.src, missing, rows), 1)
            self.assertEqual(order.call_count, 6)
            docker.assert_called_once()
            self.assertEqual(docker.call_args.args[0], ["docker", "image", "load", "--platform=linux/amd64", "--quiet"])
            self.assertEqual(Path(docker.call_args.kwargs["stdin"].name), self.src / "images" / p.gpu.ARCHIVE)
            self.assertTrue(docker.call_args.kwargs["stdin"].closed)
            self.assertEqual(inspect.call_count, 2)
            self.space.return_value.free = p.RESERVE
            with self.assertRaisesRegex(ValueError, "docker_storage"):
                p.import_missing(self.src, missing, rows)

    def image_rows(self):
        (self.src / "images").mkdir()
        rows = []
        for _, name in p.IMAGES:
            blob = name.encode()
            (self.src / "images" / name).write_bytes(blob)
            rows.append(p.member("images/" + name, len(blob), sha256(blob).hexdigest()))
        return sorted(rows, key=lambda row: row["path"])

    def test_conflict_or_failed_import_cannot_trigger_retry(self):
        rows = self.image_rows()
        self.space.return_value.free = 90 * p.gpu.GIB
        missing = ALL - {p.gpu.DIGEST}
        with (patch.object(p.image_load.subprocess, "run") as engine,
              patch.object(p.layer_check, "measure_image", return_value=({}, ["layer"])),
              patch.object(p.layer_check, "installed_order", return_value=["layer"]),
              patch.object(p.kit, "require_local"), patch.object(p, "local_images", return_value=missing),
              self.assertRaisesRegex(ValueError, "missing_import")):
            p.import_missing(self.src, missing, rows)
        self.assertEqual(engine.call_count, 1)

    def test_wrong_last_archive_or_installed_chain_blocks_every_missing_image(self):
        rows = self.image_rows()
        self.space.return_value.free = 90 * p.gpu.GIB
        with (patch.object(p.image_load.Archive, "load") as load,
              patch.object(p.layer_check, "measure_image", return_value=({}, ["expected"])),
              patch.object(p.layer_check, "installed_order", return_value=["different"]),
              patch.object(p, "local_images", return_value={p.gpu.DIGEST})):
            with self.assertRaisesRegex(ValueError, "installed_layer_order"):
                p.import_missing(self.src, {p.gpu.DIGEST}, rows)
            path = self.src / "images" / p.gpu.ARCHIVE
            path.write_bytes(b"!" * path.stat().st_size)
            with self.assertRaisesRegex(ValueError, "archive_digest"):
                p.import_missing(self.src, set(), rows)
            load.assert_not_called()
