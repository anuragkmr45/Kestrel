"""Independent, offline negative controls. Neither image is loaded here."""
from copy import deepcopy
from hashlib import sha256
import unittest
from unittest.mock import patch

from deploy.windows import bi_review as bi


class BaseReview(unittest.TestCase):
    def setUp(self):
        w = bi.profile()
        self.record = dict(source=bi.BASE, index=w["index"],
                           platforms={"amd64": w["origin"].split("@")[1], "arm64": bi.MAC["digest"]})
        cells = {**bi.RECEIVER, "Release revision": w["release_revision"]}
        self.report = "\n".join("| " + key + " | " + value + " |" for key, value in cells.items())

    def test_no_amd64_or_index_substitution(self):
        bi.compare(self.record, self.report)
        for wrong in (self.record["platforms"]["amd64"], self.record["index"], "untrusted"):
            item = deepcopy(self.record)
            item["platforms"]["arm64"] = wrong
            with self.assertRaisesRegex(ValueError, "platform_lock"):
                bi.compare(item, self.report)
        for key in (*bi.RECEIVER, "Release revision"):
            with self.assertRaisesRegex(ValueError, "receiver_record"):
                bi.compare(self.record, self.report.replace(key, "missing"))
        with self.assertRaisesRegex(ValueError, "duplicate_receipt"):
            bi.compare(self.record, self.report + "\n" + self.report)

    def test_descriptor_size_digest_and_unique_platform(self):
        raw = b'{"k":1}'
        pin = "sha256:" + sha256(raw).hexdigest()
        self.assertEqual(bi.checked(lambda _: raw, pin), {"k": 1})
        for bad in (raw + b" ", b"x" * (1024**2 + 1)):
            with self.assertRaises(ValueError):
                bi.checked(lambda _: bad, pin)
        image = dict(digest=pin, platform=dict(os="linux", architecture="arm64"))
        bi.platforms({"manifests": [image]}, "arm64", pin)
        for shape in ([], [image, image], [dict(image, digest="other")],
                      [dict(image, platform=dict(os="linux", architecture="amd64"))]):
            with self.assertRaisesRegex(ValueError, "platform_selection"):
                bi.platforms({"manifests": shape}, "arm64", pin)

    def test_repeated_layer_counts_once_and_conflicting_size_fails(self):
        layer = dict(size=100, digest="sha256:" + "a" * 64)
        profile = dict(config=bi.MAC["config"], layer_references=2, unique_layers=1, compressed_bytes=100)
        row = dict(config=dict(digest=profile["config"]), layers=[layer, layer])
        bi.verify_layers(row, profile)
        for change in (dict(size=101), dict(size=True), dict(digest="sha256:" + "b" * 64)):
            with self.assertRaises(ValueError):
                bi.verify_layers(dict(row, layers=[layer, dict(layer, **change)]), profile)

    def test_offline_review_requires_pinned_history_and_no_contact(self):
        with (patch.object(bi.coordination, "require_reviewed", side_effect=ValueError("not_reviewed")),
              patch.object(bi, "upstream") as registry, self.assertRaisesRegex(ValueError, "not_reviewed")):
            bi.review(True)
        registry.assert_not_called()

    def test_final_receiver_and_build_are_platform_specific(self):
        amd64 = bi.offline_manifest.bi_spec()["connector"]["sha256"]
        receipt = "\n".join("| " + k + " | " + v + " |" for k, v in bi.RUNTIME.items())
        pins = "psycopg2-binary==2.9.9 \\\n --hash=sha256:" + amd64 + " \\\n --hash=sha256:" + bi.CONNECTOR
        base = "FROM " + bi.BASE + "@" + self.record["index"] + " AS "
        recipe = base + "connector\n" + base + "runtime"
        bi.compare_final(receipt, pins, recipe)
        for value in bi.RUNTIME.values():
            with self.assertRaisesRegex(ValueError, "receiver_record"):
                bi.compare_final(receipt.replace(value, "changed"), pins, recipe)
        for wrong in (pins.replace(bi.CONNECTOR, amd64), pins + "\nextra", pins.replace("2.9.9", "2.9.8")):
            with self.assertRaisesRegex(ValueError, "connector_lock"):
                bi.compare_final(receipt, wrong, recipe)
        with self.assertRaisesRegex(ValueError, "base_identity"):
            bi.compare_final(receipt, pins, recipe.replace(self.record["index"], bi.MAC["digest"], 1))
