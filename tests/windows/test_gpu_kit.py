import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import gpu_kit as kit, image_load, stage_model as model


def sha(data):
    return hashlib.sha256(data).hexdigest()


def data_blob(data):
    return "blobs/sha256/" + sha(data)


def archive(root, *, alter=None, tag=None, extra=None):
    config = b'{"architecture":"amd64","os":"linux"}'
    layer = b"synthetic layer"
    descriptor = lambda raw: {"digest": "sha256:" + sha(raw), "size": len(raw)}
    # OCI may reference the same layer twice. Exactly one matching blob is stored.
    spec = {"schemaVersion": 2, "config": descriptor(config), "layers": [descriptor(layer)] * 2}
    manifest = json.dumps(spec).encode()
    index = {"schemaVersion": 2, "manifests": [descriptor(manifest)]}
    docker = [{"Config": data_blob(config), "RepoTags": tag, "Layers": [data_blob(layer)] * 2}]
    path = root / "synthetic.tar"
    with tarfile.open(path, "w") as tar:
        def put(name, data):
            row = tarfile.TarInfo(name)
            row.size = len(data)
            tar.addfile(row, io.BytesIO(data))

        put("oci-layout", b'{"imageLayoutVersion":"1.0.0"}')
        put("index.json", json.dumps(index).encode())
        put("manifest.json", json.dumps(docker).encode())
        put(data_blob(manifest), manifest)
        put(data_blob(config), config)
        put(data_blob(layer), layer if alter is None else alter)
        if extra is not None:
            put(extra, b"other")
    return path, "sha256:" + sha(manifest)


class OfflineImage(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def test_exact_digest_and_deduplicated_layers(self):
        path, pin = archive(self.root)
        self.assertEqual(len(kit.read_archive(path, pin)["layers"]), 2)
        with self.assertRaisesRegex(ValueError, "wrong_platform_manifest"):
            kit.read_archive(path, "sha256:" + "a" * 64)

    def test_tamper_untracked_or_mutable_tag(self):
        for kw in ({"alter": b"wrong"}, {"extra": "../unsafe"}, {"extra": "index.json"},
                   {"extra": data_blob(b"other")}, {"tag": ["foreign:tag"]}):
            with self.subTest(case=kw), self.assertRaises(ValueError):
                kit.read_archive(*archive(self.root, **kw))
        self.assertFalse((self.root.parent / "unsafe").exists())

    def test_missing_or_modified_manifest(self):
        rows = [{"path": "models/fixture/file", "sha256": sha(b"fixture")}]
        digest = kit.seal(self.root, "4b", rows)
        with patch.object(kit, "inventory", return_value=rows):
            kit.verify(self.root, "4b", digest)
        with patch.object(kit, "inventory", return_value=[]), self.assertRaisesRegex(ValueError, "media_mismatch"):
            kit.verify(self.root, "4b", digest)
        manifest = next(self.root.glob("*.json"))
        manifest.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "manifest_mismatch"):
            kit.verify(self.root, "4b", digest)
        with self.assertRaisesRegex(ValueError, "conflicting_manifest"):
            kit.seal(self.root, "4b", rows)
        manifest.unlink()
        with self.assertRaisesRegex(ValueError, "missing_file"):
            kit.verify(self.root, "4b", digest)

    def test_preflight_oci_before_mirror(self):
        root = self.root
        (root / "images").mkdir()
        (root / "images" / kit.ARCHIVE).write_bytes(b"preserve")
        with (patch.object(kit.checks_image, "require_local"), patch.object(kit.checks_image, "docker") as docker,
              patch.object(kit.shutil, "disk_usage") as usage):
            usage.return_value.free = 119 * kit.GIB
            with self.assertRaisesRegex(ValueError, "space"):
                kit.mirror(root)
            usage.return_value.free = 300 * kit.GIB
            with self.assertRaisesRegex(ValueError, "preserve_existing"):
                kit.mirror(root)
            docker.assert_not_called()

    def test_no_import_until_verified_no_tag_or_execution(self):
        path = self.root / "images" / kit.ARCHIVE
        path.parent.mkdir()
        path.write_bytes(b"synthetic")
        layer = "sha256:" + sha(b"layer")
        with (patch.object(kit.checks_image, "require_local"),
              patch.object(kit.checks_image, "docker") as docker,
              patch.object(image_load.subprocess, "run") as load,
              patch.object(image_load.layer_check, "measure_image", return_value=({}, [layer])) as measure,
              patch.object(kit, "verify") as verify,
              patch.object(kit, "inspect_local") as check,
              patch.object(kit.shutil, "disk_usage") as usage):
            usage.return_value.free = 79 * kit.GIB
            with self.assertRaisesRegex(ValueError, "restore_space"):
                kit.restore(self.root, "a" * 64)
            usage.return_value.free = 100 * kit.GIB
            verify.side_effect = ValueError("corrupt")
            with self.assertRaisesRegex(ValueError, "corrupt"):
                kit.restore(self.root, "a" * 64)
            docker.assert_not_called()
            check.assert_not_called()
            load.assert_not_called()
            measure.assert_not_called()
            verify.side_effect = None
            verify.return_value = [dict(path="images/" + kit.ARCHIVE, bytes=9, sha256=sha(b"synthetic"))]
            docker.side_effect = ["", json.dumps([layer]), kit.DIGEST, json.dumps([layer])]
            kit.restore(self.root, "a" * 64)
            load.assert_called_once()
            self.assertEqual(load.call_args.args[0], ["docker", "image", "load", "--platform=linux/amd64", "--quiet"])
            self.assertTrue(load.call_args.kwargs["stdin"].closed)
            self.assertFalse(load.call_args.kwargs["shell"])
            check.assert_called_once()
            kit.restore(self.root, "a" * 64)
            self.assertEqual(check.call_count, 2)
            load.assert_called_once()


class Response(io.BytesIO):
    def __init__(self, body, offset=0, host="huggingface.co"):
        super().__init__(body)
        self.status = 206 if offset else 200
        self.url = f"https://{host}/fixture"
        self.headers = {"Content-Length": str(len(body))}
        if offset:
            self.headers["Content-Range"] = f"bytes {offset}-{len(body) + offset - 1}/{len(body) + offset}"


class Download(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.output = self.root / "safe.json"
        self.part = self.root / "safe.json.part"
        self.content = b"fixture"
        self.spec = {"bytes": len(self.content), "sha256": sha(self.content)}
        self.opened = 0
        self.offset = 0

    def open(self, request, timeout):
        self.assertGreater(timeout, 0)
        self.opened += 1
        self.range = request.get_header("Range")
        return Response(self.content[self.offset:], self.offset)

    def test_resume_integrity_and_immutable_target(self):
        self.offset = 3
        self.part.write_bytes(self.content[:3])
        self.assertEqual(model.fetch_one(self.output, self.spec, self), self.spec["sha256"])
        self.assertEqual(self.range, "bytes=3-")
        self.assertEqual(self.output.read_bytes(), self.content)
        model.fetch_one(self.output, self.spec, self)
        self.assertEqual(self.opened, 1)
        self.output.write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "digest_mismatch"):
            model.fetch_one(self.output, self.spec, self)
        self.assertEqual(self.opened, 1)

    def test_refused_range_or_incorrect_length_preserves_partial(self):
        self.part.write_bytes(b"fi")
        with self.assertRaisesRegex(ValueError, "range_refused"):
            model.fetch_one(self.output, self.spec, self)
        self.assertEqual(self.part.read_bytes(), b"fi")
        self.part.unlink()
        with self.assertRaisesRegex(ValueError, "wrong_content_length"):
            model.fetch_one(self.output, self.spec | {"bytes": 5}, self)
        self.assertFalse(self.output.exists())

    def test_git_blob_and_shape(self):
        self.output.write_bytes(self.content)
        blob = hashlib.sha1(b"blob 7\0fixture", usedforsecurity=False).hexdigest()
        spec = {"bytes": 7, "git_blob": blob}
        self.assertEqual(model.verify_file(self.output, spec), sha(self.content))
        with self.assertRaisesRegex(ValueError, "digest_mismatch"):
            model.verify_file(self.output, spec | {"git_blob": "0" * 40})
        os.link(self.output, self.part)
        with self.assertRaisesRegex(ValueError, "wrong_size"):
            model.verify_file(self.output, spec)
        with self.assertRaisesRegex(ValueError, "unsafe_target"):
            model.fetch_one(self.output, self.spec, self)
        self.assertEqual(self.opened, 0)

    def test_verification_does_not_precede_machine_readiness_on_stdout(self):
        target = self.root / "models" / model.PIN["revision"]
        target.mkdir(parents=True)
        (target / "item").write_bytes(self.content)
        expected = {"item": self.spec["sha256"]}
        with (patch.object(model, "expected_files", return_value={"item": self.spec}),
              patch.object(model, "validate_snapshot") as validate,
              patch("sys.stdout", new_callable=io.StringIO) as output):
            self.assertEqual(model.stage(self.root), expected)
            self.assertEqual(output.getvalue(), "")
            validate.assert_called_once_with(target)
            self.assertEqual(model.stage(self.root, progress=True), expected)
            self.assertEqual(output.getvalue().splitlines(), ["verified item 7"])
            (target / "item").write_bytes(b"damaged")
            with self.assertRaisesRegex(ValueError, "digest_mismatch"):
                model.stage(self.root)
            self.assertEqual(output.getvalue().splitlines(), ["verified item 7"])

    def test_missing_and_unexpected_files_never_reach_reader(self):
        target = self.root / "models" / model.PIN["revision"]
        target.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "missing_or_wrong_size"):
            model.stage(self.root)
        (target / "unexpected.py").write_bytes(b"")
        with patch.object(model, "verify_file") as reader, self.assertRaisesRegex(ValueError, "extra"):
            model.stage(self.root)
        reader.assert_not_called()

    def test_overlong_and_redirected_body_fail(self):
        for host in ("untrusted.invalid", "huggingface.co"):
            response = Response(self.content + b"extra", host=host)
            del response.headers["Content-Length"]
            with (patch.object(self, "open", return_value=response),
                  self.assertRaisesRegex(ValueError, "unexpected_origin|oversize")):
                model.fetch_one(self.output, self.spec, self)
            self.assertFalse(self.output.exists())

    def test_tensor_index_offsets_lengths_and_dtype(self):
        row = {"dtype": "BF16", "shape": [2, 3], "data_offsets": [0, 12]}

        def write(fields, size=12):
            header = json.dumps({"a": row | fields}).encode()
            self.output.write_bytes(len(header).to_bytes(8, "little") + header + bytes(size))

        write({})
        self.assertEqual(model.tensor_bytes(self.output, {"a"}), 12)
        with self.assertRaisesRegex(ValueError, "weight_index"):
            model.tensor_bytes(self.output, {"b"})
        for fields in ({"shape": [6.0]}, {"shape": [3]}, {"data_offsets": [4, 16]}, {"dtype": "F16"}):
            write(fields)
            with self.assertRaisesRegex(ValueError, "weight_layout"):
                model.tensor_bytes(self.output, {"a"})
        write({}, 13)
        with self.assertRaisesRegex(ValueError, "shard_length"):
            model.tensor_bytes(self.output, {"a"})
        self.output.write_bytes(b"\xff" * 8)
        with self.assertRaisesRegex(ValueError, "bad_header_size"):
            model.tensor_bytes(self.output, {"a"})

    def test_origin_and_pin_scope(self):
        self.assertTrue(model.permitted("https://cas-bridge.xethub.hf.co/shard"))
        for url in ("http://huggingface.co", "https://huggingface.co.fake.invalid/",
                    "https://me@huggingface.co/test", "file:///test", "https://huggingface.co:8443/file"):
            self.assertFalse(model.permitted(url))
        files = model.expected_files()
        self.assertEqual(sum(f["bytes"] for f in files.values()), 9342907469)
        self.assertEqual(sum(n.endswith(".safetensors") for n in files), 2)
        with patch.dict(model.META, {"revision": "main"}), self.assertRaises(ValueError):
            model.expected_files()
        with patch.dict(files, {"../escape": self.spec}), self.assertRaises(ValueError):
            model.expected_files()
