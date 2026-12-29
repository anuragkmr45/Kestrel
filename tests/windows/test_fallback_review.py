"""Synthetic Windows tests. No model, peer database or held-out examples."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from deploy.windows import fallback_review as audit


def digest(raw):
    return sha256(raw).hexdigest()


def validation():
    paths = {"product": "product_id", "time": "business_day"}
    return dict(revision="sales-fallback-v1", reference="K22", role="business_analyst",
                scope="india:v1", fixture="synthetic-sales-v1",
                paths={k: ["net_revenue", 5, "certified.daily_sales", 1, v, 1,
                           "requires", "contains", {}, {}] for k, v in paths.items()},
                cases=[
                    ["p", "net_revenue", "product_id", "product", 0],
                    ["a", "sales amount", "product_id", "product", 0],
                    ["t", "net_revenue", "business_day", "time", 0],
                    ["l", "eligible deductions", "product identifier", "product", 1],
                    ["b", "net revenue", "invoice date", "time", 1],
                    ["m", "sales amount", "invoice date", "time", 1],
                    ["u", "unknown", "product_id", None, 1],
                    ["r", "regional_sales", "product_id", None, 1],
                    ["i", "net_revenue", "internal_key", None, 1],
                    ["k", "product_id", "business_day", None, 1],
                ])


class Freeze(unittest.TestCase):
    def setUp(self):
        values = [b'{"validation":true}', b"\xff", b"old", b"families"]
        self.blobs = dict(zip(audit.FILES.values(), values, strict=True))
        self.manifest = audit.ROOT + "SHA256SUMS"
        self.blobs[self.manifest] = "".join(
            f"{digest(self.blobs[path])}  {label}\n" for label, path in audit.FILES.items()).encode()
        self.enterContext(patch.multiple(audit, PIN=digest(self.blobs[self.manifest]),
                                         FIXTURE_SHA=digest(values[2]), FAMILIES=digest(values[3])))

    def test_only_validation_decoded_after_all_four_digests(self):
        with patch.object(audit.peer, "document", wraps=audit.peer.document) as parse:
            self.assertEqual(audit.inputs(self.blobs.__getitem__), {"validation": True})
            parse.assert_called_once_with(b'{"validation":true}')

    def test_mutation_stops_before_validation(self):
        for name, value in self.blobs.items():
            with self.subTest(name=name), patch.object(audit.peer, "document") as parse:
                changed = self.blobs | {name: value + b"!"}
                with self.assertRaisesRegex(audit.Invalid, "changed_"):
                    audit.inputs(changed.__getitem__)
                parse.assert_not_called()

    def test_no_manifest_selected_path_or_replaced_k04(self):
        for original, altered, code in ((b"holdout.json", b"../fake.json", "unexpected_file"),
                                        (audit.FAMILIES.encode(), b"0" * 64, "changed_k04")):
            modified = self.blobs[self.manifest].replace(original, altered)
            with patch.object(audit, "PIN", digest(modified)), self.assertRaisesRegex(audit.Invalid, code):
                audit.inputs({self.manifest: modified}.__getitem__)

    def test_unreviewed_ref_or_unsafe_git_entry(self):
        with self.assertRaisesRegex(audit.Invalid, "full_commit_required"):
            audit.review("dev/mac")
        for meta in (b"120000 blob a 12", b"100644 blob a 65537", b"100755 blob a 1"):
            entry = meta + b"\t" + self.manifest.encode() + b"\0"
            with (patch.object(audit.peer, "require_reviewed"),
                  patch.object(audit.peer, "git", return_value=entry) as read,
                  self.assertRaisesRegex(audit.Invalid, "invalid_object")):
                audit.review(audit.FREEZE)
            read.assert_called_once()


class Validation(unittest.TestCase):
    def test_exact_alias_mixed_repair_and_required_abstentions(self):
        self.assertEqual(audit.validation_summary(validation()),
                         dict(complete=6, abstentions=4, repairs=7, peak_utf8_bytes=88,
                              holdout_scored=False, live_model=False))

    def test_changed_path_scope_or_silent_substitution(self):
        for field, value in (("scope", "regional:v1"), ("role", "guest")):
            with self.assertRaisesRegex(audit.Invalid, "unexpected_scope"):
                audit.validation_summary(validation() | {field: value})
        for column, wrong in ((1, 4), (2, "other"), (5, True), (7, "requires"), (9, {"x": 1})):
            doc = validation()
            doc["paths"]["product"][column] = wrong
            with self.assertRaisesRegex(audit.Invalid, "changed_path"):
                audit.validation_summary(doc)

    def test_false_success_dropped_alias_second_repair_and_duplicate(self):
        for row, field, bad in ((7, 3, "product"), (5, 3, None), (5, 4, 2), (5, 4, True), (1, 0, "p")):
            doc = validation()
            doc["cases"][row][field] = bad
            with self.assertRaises(audit.Invalid):
                audit.validation_summary(doc)
