"""Receiver, refresh and tamper tests using disposable archives and synthetic wheels."""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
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
