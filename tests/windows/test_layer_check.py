"""Exercise the disconnected image comparison using tiny, internally pinned archives."""
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

from deploy.windows import layer_check as check, portable

A, B = b"first filesystem layer", b"second filesystem layer"
OCI, DOCKER = sorted(check.COMPRESSED, reverse=True)


def digest(value):
    return "sha256:" + sha256(value).hexdigest()


ORDER = [digest(v) for v in (A, B, A)]


def make_image(path, *, root=None, first=None, media=OCI):
    files = {}

    def add(value):
        blob = json.dumps(value).encode() if isinstance(value, dict) else value
        files["blobs/sha256/" + digest(blob)[7:]] = blob
        return {"digest": digest(blob), "size": len(blob)}

    first = add(gzip.compress(A) if first is None else first)
    second = add(gzip.compress(B))
    first["mediaType"] = media
    second["mediaType"] = DOCKER
    layer_refs = [first, second, first]
    root = root if root is not None else {"type": "layers", "diff_ids": ORDER}
    config = add({"os": "linux", "architecture": "amd64", "rootfs": root})
    manifest = add({"schemaVersion": 2, "config": config, "layers": layer_refs})

    def name(ref):
        return "blobs/sha256/" + ref["digest"][7:]

    files["oci-layout"] = b'{"imageLayoutVersion":"1.0.0"}'
    files["index.json"] = json.dumps({"schemaVersion": 2, "manifests": [manifest]}).encode()
    files["manifest.json"] = json.dumps([{"Config": name(config), "Layers": list(map(name, layer_refs))}]).encode()
    with tarfile.open(path, "w") as archive:
        for key, blob in files.items():
            info = tarfile.TarInfo(key)
            info.size = len(blob)
            archive.addfile(info, io.BytesIO(blob))
    return manifest["digest"]


class LayerVerification(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name).resolve()
        self.path = self.directory / "image.tar"

    def inspect(self, pin, installed=None):
        return check.inspect_image(self.path, pin, monotonic() + 10, installed=installed)

    def test_repeated_reference_is_checked_twice_and_expanded_once(self):
        pin = make_image(self.path)
        with patch.object(check, "CHUNK", 4), patch.object(check, "MAX_EXPANDED", len(A + B)):
            result = self.inspect(pin, ORDER)
        self.assertEqual(result, dict(references=3, distinct=2, expanded_bytes=len(A + B),
                                      archive_bytes=self.path.stat().st_size))
        self.assertEqual(list(self.directory.iterdir()), [self.path])
        pin = make_image(self.path, root={"type": "layers", "diff_ids": ORDER[:2] + [digest(B)]})
        with self.assertRaisesRegex(ValueError, "diff_id"):
            self.inspect(pin)

    def test_bad_local_order_fails_before_expansion(self):
        pin = make_image(self.path)
        with patch.object(check, "expand") as expand:
            for local in ([], tuple(ORDER), ORDER[:2], [ORDER[1], *ORDER[::2]]):
                with self.subTest(local=local), self.assertRaisesRegex(ValueError, "installed_layer_order"):
                    self.inspect(pin, local)
            expand.assert_not_called()

    def test_reject_config_type_count_or_digest(self):
        for kind, ids in (("flat", ORDER), ("layers", ORDER[1:]), ("layers", ["a"] * 3),
                          ("layers", [True] * 3), ("layers", "abc")):
            pin = make_image(self.path, root={"type": kind, "diff_ids": ids})
            with self.assertRaisesRegex(ValueError, "layer_profile"):
                self.inspect(pin)

    def test_reject_non_gzip_and_invalid_payload_even_if_compressed_digest_matches(self):
        pin = make_image(self.path, media="application/octet-stream")
        with self.assertRaisesRegex(ValueError, "compression"):
            self.inspect(pin)
        for data in (b"wrong format", gzip.compress(A)[:-3]):
            pin = make_image(self.path, first=data)
            with self.assertRaises((gzip.BadGzipFile, EOFError)):
                self.inspect(pin)
        for data, code in ((b"", "empty_layer"), (b"different", "diff_id")):
            pin = make_image(self.path, first=gzip.compress(data))
            with self.assertRaisesRegex(ValueError, code):
                self.inspect(pin)

    def test_whole_image_limit_and_deadline(self):
        pin = make_image(self.path)
        with patch.object(check, "MAX_EXPANDED", len(A + B) - 1), self.assertRaisesRegex(ValueError, "expansion"):
            self.inspect(pin)
        with patch.object(check, "monotonic", side_effect=[1, 1, 4]), patch.object(check, "CHUNK", 3):
            with self.assertRaisesRegex(ValueError, "timeout"):
                check.expand(io.BytesIO(gzip.compress(A)), 400, 3)

    def test_outer_blob_and_file_replacement(self):
        pin = make_image(self.path)
        with patch.object(check, "identity", side_effect=[(1, 2, 3, 4), (1, 5, 3, 4)]):
            with self.assertRaisesRegex(ValueError, "archive_changed"):
                self.inspect(pin)
        with tarfile.open(self.path, "r:") as archive:
            offset = archive.next().offset_data
        with self.path.open("r+b") as stream:
            stream.seek(offset)
            stream.write(b"X")
        with patch.object(check, "expand") as expand, self.assertRaisesRegex(ValueError, "blob_mismatch"):
            self.inspect(pin)
        expand.assert_not_called()

    def test_receipt_is_required_before_archive_or_docker(self):
        with patch.object(check.checks_image, "docker") as docker, patch.object(check, "inspect_image") as inspect:
            with self.assertRaises((ValueError, FileNotFoundError)):
                check.verify(self.directory, "a" * 40, "b" * 64, installed=True)
        docker.assert_not_called()
        inspect.assert_not_called()

    def test_disconnected_default_and_exact_installed_pins(self):
        with patch.object(check.verify_package, "verify") as receipt, patch.object(check, "inspect_image") as inspect, \
                patch.object(check.checks_image, "docker", return_value=json.dumps(ORDER)) as docker, \
                patch.object(check.checks_image, "require_local") as local:
            result = check.verify(self.directory, "a" * 40, "b" * 64)
            self.assertFalse(result["installed_compared"])
            self.assertEqual(list(result["images"]), ["python", "checks", "vllm"])
            local.assert_not_called()
            docker.assert_not_called()
            inspect.reset_mock()
            result = check.verify(self.directory, "a" * 40, "b" * 64, sender=True, installed=True)
            receipt.assert_called_with(self.directory, "a" * 40, "b" * 64, sender=True)
            self.assertTrue(result["installed_compared"])
            local.assert_called_once_with()
            self.assertEqual([call.args for call in docker.call_args_list],
                             [("image", "inspect", "--format", "{{json .RootFS.Layers}}", pin)
                              for pin, _ in portable.IMAGES])
            self.assertEqual([call.kwargs["installed"] for call in inspect.call_args_list], [ORDER] * 3)
            for bad in ("null", "[]", "{}"):
                docker.return_value = bad
                with self.assertRaisesRegex(ValueError, "installed_layers_missing"):
                    check.verify(self.directory, "a" * 40, "b" * 64, installed=True)
