"""R05 receiver faults require neither an image nor a Docker daemon."""

import hashlib
import io
import tarfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from checks.bi_archive import inspect_archive, mapping, verify


class Receiver(unittest.TestCase):
    def test_reject_transfer_before_parsing(self):
        with TemporaryDirectory() as tmp, patch("checks.bi_archive.tarfile.open") as parser:
            path = Path(tmp) / "base.tar"
            original = b"fixture"
            path.write_bytes(original)
            with self.assertRaises(ValueError):
                verify(path, "0" * 64)
            path.write_bytes(b"Fixture")
            with self.assertRaises(ValueError):
                verify(path, hashlib.sha256(original).hexdigest())
            parser.assert_not_called()

    def test_reject_duplicate_link_or_unexpected_member(self):
        for names in (["index.json"] * 2, ["other"], ["link"], ["blobs/sha256/" + "0" * 64]):
            data = io.BytesIO()
            with tarfile.open(fileobj=data, mode="w") as writer:
                for name in names:
                    item = tarfile.TarInfo(name)
                    if name == "link":
                        item.type = tarfile.SYMTYPE
                        item.linkname = "index.json"
                    writer.addfile(item)
            data.seek(0)
            with tarfile.open(fileobj=data) as reader, self.assertRaises(ValueError):
                inspect_archive(reader, "unused")

    def test_docker_mapping_requires_exact_untagged_order(self):
        layers = ["a", "b", "a"]
        doc = {"Config": "cfg", "RepoTags": None, "Layers": layers}
        mapping([doc], "cfg", layers)
        for mutation in (
            {"Config": "other"},
            {"RepoTags": ["changed"]},
            {"Layers": ["a", "a", "b"]},
            {"Layers": ["a", "b"]},
        ):
            with self.assertRaises(ValueError):
                mapping([doc | mutation], "cfg", layers)
