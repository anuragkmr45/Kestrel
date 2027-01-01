"""Receiver, refresh and tamper tests using disposable archives and synthetic wheels."""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import offline_manifest as manifest
from deploy.windows import checks_image as kit, gpu_kit as gpu, offline_checks as cpu


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def archive(path, *, tag=None, arch="amd64", layers=(b"base",), labels=None):
    def descriptor(raw):
        return {"digest": "sha256:" + sha(raw), "size": len(raw)}

    config = json.dumps({"os": "linux", "architecture": arch}).encode()
    image = json.dumps({"schemaVersion": 2, "config": descriptor(config),
                        "layers": [descriptor(raw) for raw in layers]}).encode()
    annotations = {"config.digest": "sha256:" + sha(config)}
    if tag:
        annotations.update({"io.containerd.image.name": "docker.io/library/" + tag,
                            "org.opencontainers.image.ref.name": tag.split(":")[1]})
    annotations.update(labels or {})
    index = {"schemaVersion": 2, "manifests": [descriptor(image) | {"annotations": annotations}]}
    docker = [{"Config": "blobs/sha256/" + sha(config), "RepoTags": [tag] if tag else None,
               "Layers": ["blobs/sha256/" + sha(raw) for raw in layers]}]
    entries = {"oci-layout": b'{"imageLayoutVersion":"1.0.0"}', "index.json": json.dumps(index).encode(),
               "manifest.json": json.dumps(docker).encode()}
    for blob in (config, image, *layers):
        entries["blobs/sha256/" + sha(blob)] = blob
    with tarfile.open(path, mode="w") as tar:
        for name, raw in entries.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(raw)
            tar.addfile(entry, io.BytesIO(raw))
    return "sha256:" + sha(image)


class Receiver(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        images = self.root / "images"
        wheels = self.root / "checks/wheels"
        images.mkdir()
        wheels.mkdir(parents=True)
        self.wheel = wheels / "rpds_py-1-test.whl"
        self.wheel.write_bytes(b"fixture")
        self.enterContext(patch.object(cpu, "wheel_metadata", return_value={
            self.wheel.name: (sha(b"fixture"), "rpds_py", "1", "MIT")}))
        records = []
        for i, (name, _, _, _, *labels) in enumerate(cpu.IMAGES):
            path = images / name
            tag = kit.IMAGE if i else None
            pin = archive(path, tag=tag, layers=(b"base", b"checks") if tag else (b"base",))
            records.append((name, pin, path.stat().st_size, kit.hash_file(path), *labels))
        self.enterContext(patch.object(cpu, "CHECKS", records[1][1]))
        self.enterContext(patch.object(cpu, "IMAGES", records))
        self.enterContext(patch.object(manifest, "BI_LOCK", self.root / "bi.json"))
        self.docker = self.enterContext(patch.object(kit, "docker"))
        self.log = self.enterContext(redirect_stdout(io.StringIO()))
        self.digest = manifest.refresh(self.root, "cpu")

    def test_copy_is_verified_against_original_pin_only(self):
        with (patch.object(cpu, "save", side_effect=AssertionError("resigned")),
              patch.object(cpu, "run_checks") as run):
            manifest.receive(self.root, self.digest)
        self.assertEqual(run.call_count, 1)
        received, work, pin = run.call_args.args
        self.assertEqual(pin, self.digest)
        self.assertFalse(received.exists() or work.exists())
        for code in ("missing_wheel_rpds_py", "modified_manifest", "modified_wheel_rpds_py", "modified_archive"):
            self.assertIn("rejected " + code, self.log.getvalue())
        self.assertEqual(self.wheel.read_bytes(), b"fixture")
        self.assertEqual(manifest.refresh(self.root, "cpu"), self.digest)
        self.docker.assert_not_called()

    def test_bad_pin_changed_source_and_corrupt_copy_prevent_use(self):
        wrong = self.digest[:-1] + ("0" if self.digest[-1] != "0" else "1")
        with patch.object(cpu, "run_checks") as install:
            for value, reason in ((wrong, "modified_manifest"), ("", "trusted_digest_required"),
                                  ("../manifest", "trusted_digest_required")):
                with self.assertRaisesRegex(ValueError, reason):
                    manifest.receive(self.root, value)
            original = manifest.shutil.copyfileobj

            def damage(src, dst, **kwargs):
                original(src, dst, **kwargs)
                if src.name.endswith(".whl"):
                    dst.seek(0)
                    dst.write(b"x")

            with (patch.object(manifest.shutil, "copyfileobj", side_effect=damage),
                  self.assertRaisesRegex(ValueError, "modified_wheel")):
                manifest.receive(self.root, self.digest)
            self.wheel.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "modified_wheel"):
                manifest.receive(self.root, self.digest)
            install.assert_not_called()
        self.docker.assert_not_called()

    def test_exact_checks_tag_is_an_explicit_exception(self):
        path = self.root / "images" / cpu.IMAGES[1][0]
        gpu.read_archive(path, cpu.CHECKS, checks_tag=kit.IMAGE)
        with self.assertRaisesRegex(ValueError, "unexpected_tag"):
            gpu.read_archive(path, cpu.CHECKS)
        for tag, labels, error in (("other:tag", {}, "wrong_checks_tag"),
                                   (kit.IMAGE, {"io.containerd.image.name": "other"}, "wrong_checks_tag"),
                                   (kit.IMAGE, {"config.digest": "other"}, "config_annotation_mismatch")):
            digest = archive(path, tag=tag, labels=labels)
            with self.assertRaisesRegex(ValueError, error):
                gpu.read_archive(path, digest, checks_tag=kit.IMAGE)

    def test_wrong_platform_or_base_is_rejected_even_with_matching_blob_digests(self):
        path = self.root / "images" / cpu.IMAGES[0][0]
        digest = archive(path, arch="arm64")
        with self.assertRaisesRegex(ValueError, "image_platform"):
            gpu.read_archive(path, digest)
        with (patch.object(gpu, "read_archive", side_effect=[{"layers": [1]}, {"layers": [2]}]),
              self.assertRaisesRegex(ValueError, "checks_base_drift")):
            manifest.cpu_images(self.root)

    def test_bi_requires_reviewed_pins(self):
        with self.assertRaisesRegex(ValueError, "bi_pins_pending_k27"):
            manifest.refresh(self.root, "bi")
        plan = {"format": 1, "platform": cpu.PLATFORM, "images": []}
        for item in ({"origin": "floating:latest", "version": "1.0", "license": "MIT"},
                     {"origin": "example.invalid/sample@sha256:" + "a" * 64, "version": "1.0", "license": ""},
                     {"origin": "file:///local", "version": "1.0", "license": "MIT"}):
            manifest.BI_LOCK.write_text(json.dumps(plan | {"images": [item]}), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "invalid_bi_metadata"):
                manifest.refresh(self.root, "bi")
        self.docker.assert_not_called()

    def test_bi_refresh_and_separate_pin_do_not_modify_cpu_kit(self):
        path = self.root / "future.tar"
        pin = archive(path, layers=(b"preview",))
        path.rename(self.root / "images" / ("bi-" + pin[7:] + ".tar"))
        item = {"origin": "example.invalid/sample@" + pin, "version": "1.0", "license": "MIT"}
        plan = {"format": 1, "platform": cpu.PLATFORM, "images": [item]}
        manifest.BI_LOCK.write_text(json.dumps(plan), encoding="ascii")
        digest = manifest.refresh(self.root, "bi")
        self.assertNotEqual(digest, self.digest)
        manifest.verify(self.root, "bi", digest)
        plan["images"][0]["version"] = "1.1"
        manifest.BI_LOCK.write_text(json.dumps(plan), encoding="ascii")
        with self.assertRaisesRegex(ValueError, "media_mismatch"):
            manifest.verify(self.root, "bi", digest)
        self.assertNotEqual(manifest.refresh(self.root, "bi"), digest)
        self.assertEqual(len(list(self.root.glob("kestrel-bi-*.json"))), 2)
        self.assertEqual(manifest.refresh(self.root, "cpu"), self.digest)
        self.docker.assert_not_called()

    def bi_fixture(self):
        spec = json.loads((kit.HERE / "bi-images.json").read_bytes())
        item, = spec["images"]
        archive_file = self.root / "candidate.tar"
        pin = archive(archive_file, layers=(b"aa", b"b", b"aa"))
        archive_file = archive_file.rename(self.root / "images" / ("bi-" + pin[7:] + ".tar"))
        item.update(origin="docker.io/apache/superset@" + pin,
                    config=gpu.read_archive(archive_file, pin)["config"]["digest"],
                    layer_references=3, unique_layers=2, compressed_bytes=3)
        spec["connector"].update(bytes=5, sha256=sha(b"wheel"))
        wheel = self.root / "bi/wheels" / spec["connector"]["filename"]
        wheel.parent.mkdir(parents=True)
        wheel.write_bytes(b"wheel")
        manifest.BI_LOCK.write_text(json.dumps(spec), encoding="ascii")
        return spec, archive_file, wheel

    def test_committed_bi_metadata_and_absent_media(self):
        with patch.object(manifest, "BI_LOCK", kit.HERE / "bi-images.json"):
            spec = manifest.bi_spec()
            self.assertEqual(spec["format"], 2)
            self.assertEqual(spec["images"][0]["version"], "6.1.0-py312")
            self.assertEqual(spec["connector"]["version"], "2.9.9")
            with self.assertRaisesRegex(ValueError, "missing_bi_archive"):
                manifest.refresh(self.root, "bi")
        self.assertFalse(list(self.root.glob("kestrel-bi-*")))
        self.docker.assert_not_called()

    def test_bi_lock_never_controls_arbitrary_paths(self):
        spec, _, _ = self.bi_fixture()
        image, = spec["images"]
        for item in ({"origin": "example.invalid/other@" + image["config"]},
                     {"license": "unreviewed"}, {"python": "3.10.0"}, {"unique_layers": True},
                     {"config": image["index"]}, {"version": "latest"}, {"untrusted": "field"}):
            manifest.BI_LOCK.write_text(json.dumps(spec | {"images": [image | item]}))
            with self.assertRaises(ValueError):
                manifest.bi_spec()
        for item in ({"filename": "../outside.whl"}, {"sha256": "f" * 63},
                     {"bytes": False}, {"license": ""}, {"origin": "file:///wheel"}):
            manifest.BI_LOCK.write_text(json.dumps(spec | {"connector": spec["connector"] | item}))
            with self.assertRaisesRegex(ValueError, "invalid_connector"):
                manifest.bi_spec()
        old = {key: image[key] for key in ("origin", "version", "license")}
        manifest.BI_LOCK.write_text(json.dumps({"format": 1, "platform": cpu.PLATFORM, "images": [old]}))
        with self.assertRaisesRegex(ValueError, "connector_required"):
            manifest.bi_spec()
        self.docker.assert_not_called()

    def test_bi_image_connector_and_distinct_layer_sizes(self):
        spec, image, wheel = self.bi_fixture()
        digest = manifest.refresh(self.root, "bi")
        rows = manifest.verify(self.root, "bi", digest)
        self.assertEqual([row["license"] for row in rows], ["LGPL with exceptions", "Apache-2.0"])
        self.assertEqual(rows[1]["compressed_bytes"], 3)
        wrong = digest[:-1] + ("1" if digest[-1] != "1" else "0")
        with self.assertRaisesRegex(ValueError, "modified_manifest"):
            manifest.receive_bi(self.root, wrong)
        wheel.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "modified_bi_connector"):
            manifest.verify(self.root, "bi", digest)
        wheel.unlink()
        with self.assertRaisesRegex(ValueError, "missing_bi_connector"):
            manifest.refresh(self.root, "bi")
        wheel.write_bytes(b"wheel")
        for change in ({"compressed_bytes": 5}, {"config": "sha256:" + "f" * 64},
                       {"unique_layers": 3}, {"layer_references": 4}):
            manifest.BI_LOCK.write_text(json.dumps(spec | {"images": [spec["images"][0] | change]}))
            with self.assertRaisesRegex(ValueError, "bi_descriptor_mismatch"):
                manifest.refresh(self.root, "bi")
        manifest.BI_LOCK.write_text(json.dumps(spec))
        archive(image, layers=(b"cc", b"b", b"cc"))
        with self.assertRaisesRegex(ValueError, "wrong_platform_manifest"):
            manifest.verify(self.root, "bi", digest)
        self.assertEqual(self.digest, manifest.refresh(self.root, "cpu"))
        self.docker.assert_not_called()

    def test_bi_receiver_copies_only_reviewed_files_and_verifies_offline(self):
        _, _, wheel = self.bi_fixture()
        digest = manifest.refresh(self.root, "bi")
        (self.root / "unrelated").write_bytes(b"skip")
        with (patch.object(kit, "require_local"), patch.object(manifest.shutil, "disk_usage") as usage,
              patch.object(kit, "mount", side_effect=lambda path, dest: str(path))):
            usage.return_value.free = 50 * gpu.GIB

            def run(*args, **kwargs):
                for flag in ("--network=none", "--read-only", "--pull=never", kit.BASE):
                    self.assertIn(flag, args)
                self.assertNotIn("--gpus", args)
                self.assertEqual(kwargs["timeout"], 300)
                received, work = map(Path, args[args.index("--workdir=/work") + 1:args.index(kit.BASE)])
                self.assertFalse((received / "unrelated").exists())
                self.assertEqual(len([p for p in received.rglob("*") if p.is_file()]), 3)
                self.assertEqual((received / wheel.relative_to(self.root)).read_bytes(), b"wheel")
                self.assertTrue((work / "deploy/windows/bi-images.json").is_file())
                # The staged code and fixture lock are isolated from the real checkout.
                (work / "deploy/windows/bi-images.json").write_bytes(manifest.BI_LOCK.read_bytes())
                proc = subprocess.run([sys.executable, "-B", "-m", "deploy.windows.offline_manifest",
                                       "verify", "bi", "--trusted-sha256", digest, "--store", str(received)],
                                      cwd=work, timeout=20, capture_output=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)

            self.docker.side_effect = run
            manifest.receive_bi(self.root, digest)
            self.docker.assert_called_once()
        self.assertEqual(wheel.read_bytes(), b"wheel")
        self.assertFalse(list(self.root.glob("kestrel-bi-copy-*")))

    def test_gpu_refresh_is_offline_and_separate(self):
        with (patch.object(gpu, "inventory", return_value=[{"path": "fixture"}]) as inventory,
              patch.object(gpu, "verify") as verify, patch.object(gpu, "mirror") as mirror):
            for name in ("4b", "vllm"):
                digest = manifest.refresh(self.root, name)
                self.assertNotEqual(digest, self.digest)
                inventory.assert_called_with(self.root, name)
                manifest.verify(self.root, name, digest)
                verify.assert_called_with(self.root, name, digest)
            mirror.assert_not_called()
        self.docker.assert_not_called()
