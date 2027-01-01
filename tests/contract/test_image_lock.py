import hashlib
import json
import unittest

from scripts.validation.images import LOCK, validated, verify_index


class ImageLock(unittest.TestCase):
    def test_inventory(self):
        records = validated(json.loads(LOCK.read_text()))
        for source in ("postgres:latest", "other/postgres:17", "postgres:17@unknown"):
            records["postgres"]["source"] = source
            with self.assertRaises(ValueError):
                validated(records)

    def test_index_bytes_and_own_architecture(self):
        pins = {"arm64": "sha256:" + "a" * 64, "amd64": "sha256:" + "b" * 64}
        blob = json.dumps(
            {
                "manifests": [
                    {"platform": {"os": "linux", "architecture": arch}, "digest": pin}
                    for arch, pin in pins.items()
                ]
            }
        ).encode()
        record = {"index": "sha256:" + hashlib.sha256(blob).hexdigest(), "platforms": pins}
        verify_index(record, blob)
        with self.assertRaisesRegex(ValueError, "wrong OCI"):
            verify_index(record, blob + b" ")
        pins["arm64"], pins["amd64"] = pins["amd64"], pins["arm64"]
        with self.assertRaisesRegex(ValueError, "platform mismatch"):
            verify_index(record, blob)
