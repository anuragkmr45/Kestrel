import gzip
import hashlib
import io
import unittest
from unittest.mock import Mock, patch

from scripts.validation import layers


class OrderedFilesystems(unittest.TestCase):
    @staticmethod
    def fixture():
        raw = [b"one", b"two"]
        blobs = [gzip.compress(text, mtime=0) for text in raw]

        def digest(data):
            return "sha256:" + hashlib.sha256(data).hexdigest()

        order = (0, 1, 0)
        paths = [layers.PREFIX + digest(blobs[pos])[7:] for pos in order]
        doc = {"rootfs": {"type": "layers", "diff_ids": [digest(raw[pos]) for pos in order]}}
        manifest = {
            "layers": [{"digest": digest(blobs[pos]), "mediaType": layers.LAYER} for pos in order]
        }
        tar = Mock()
        tar.extractfile.side_effect = lambda name: io.BytesIO(blobs[paths.index(name)])
        return tar, doc, manifest, paths

    def test_repeated_blob_is_a_position(self):
        audit = layers.Layers()
        args = self.fixture()
        audit.capture("worker")(*args)
        audit.capture("api")(*args)
        self.assertEqual(audit.total, 18)
        self.assertEqual(args[0].extractfile.call_count, 2)
        ids = args[1]["rootfs"]["diff_ids"]
        audit.installed("api", ids)
        for bad in (ids[:2], ids[1:] + ids[:1], ids + ids[:1]):
            with self.assertRaises(ValueError):
                audit.installed("worker", bad)

    def test_repeated_reference_cannot_change_id(self):
        tar, doc, manifest, paths = self.fixture()
        doc["rootfs"]["diff_ids"][-1] = doc["rootfs"]["diff_ids"][1]
        with self.assertRaises(ValueError):
            layers.Layers().capture("web")(tar, doc, manifest, paths)

    def test_fail_closed_on_format_corruption_or_expansion(self):
        for key, limit in (("MAX_SUM", 8), ("MAX_LAYER", 2)):
            with patch.object(layers, key, limit), self.assertRaises(ValueError):
                layers.Layers().capture("web")(*self.fixture())
        args = self.fixture()
        args[2]["layers"][0]["mediaType"] = "unhandled"
        with self.assertRaises(ValueError):
            layers.Layers().capture("web")(*args)
        with self.assertRaises((EOFError, OSError)):
            layers.expand(io.BytesIO(gzip.compress(b"x")[:-2]))
