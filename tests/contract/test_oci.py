"""Offline image input checks with no Docker daemon and no image extraction."""

import gzip
import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.validation.oci import PREFIX, digest, inspect_image


def packed(path, *, duplicate=False, tagged=False, extra=False, user="pilot", sample=1, copies=()):
    with tarfile.open(path, "w") as t:

        def store(key, doc):
            payload = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
            pin = hashlib.sha256(payload).hexdigest()
            info = tarfile.TarInfo(key or PREFIX + pin)
            info.size = len(payload)
            t.addfile(info, io.BytesIO(payload))
            return {"digest": "sha256:" + pin, "size": info.size}

        sources = (json.dumps({"sample": sample}).encode(), *copies)
        config = store(
            None,
            {
                "os": "linux",
                "architecture": "arm64",
                "rootfs": {
                    "type": "layers",
                    "diff_ids": ["sha256:" + hashlib.sha256(raw).hexdigest() for raw in sources],
                },
                "config": {"User": user},
            },
        )
        layers = [store(None, gzip.compress(raw, mtime=0)) for raw in sources]
        for layer in layers:
            layer["mediaType"] = "application/vnd.oci.image.layer.v1.tar+gzip"
        manifest = store(None, {"schemaVersion": 2, "config": config, "layers": layers})
        manifest["platform"] = {"os": "linux", "architecture": "arm64"}
        store("oci-layout", {"imageLayoutVersion": "1.0.0"})
        store("index.json", {"schemaVersion": 2, "manifests": [manifest]})
        store(
            "manifest.json",
            [
                {
                    "Config": PREFIX + config["digest"][7:],
                    "RepoTags": ["would:replace"] if tagged else None,
                    "Layers": [PREFIX + layer["digest"][7:] for layer in layers],
                }
            ],
        )
        if duplicate:
            store("manifest.json", [])
        if extra:
            link = tarfile.TarInfo("link")
            link.type = tarfile.SYMTYPE
            link.linkname = "../wherever"
            t.addfile(link)
    return digest(path)


class Oci(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "sample.tar"

    def test_single_platform(self):
        pin = packed(self.path)
        self.assertEqual(inspect_image(self.path, pin, "arm64")["user"], "pilot")
        with self.assertRaises(ValueError):
            inspect_image(self.path, pin, "amd64")
        with self.assertRaises(ValueError):
            inspect_image(self.path, "0" * 64, "arm64")

    def test_no_ambiguous_import(self):
        for option in ("extra", "duplicate", "tagged"):
            pin = packed(self.path, **{option: True})
            with self.assertRaises(ValueError):
                inspect_image(self.path, pin, "arm64")
