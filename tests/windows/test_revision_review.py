"""Frozen, synthetic comparisons with no Mac software, credentials, database or real chart edit."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from deploy.windows import fixture, revision_review as review, tile_preview, tile_review


def tag(name):
    return sha256(("synthetic-" + name).encode("ascii")).hexdigest()


class CopyChecks(unittest.TestCase):
    def setUp(self):
        self.reference = tile_review.reference()
        original = fixture.encode(self.reference)
        self.reference["tiles"][0]["orientation"] = "horizontal"
        self.old = review.View(tag("logical"), tag("d1"), tag("bar1"), tag("table1"),
                               tag("source"), tag("first"), original)
        self.copy = replace(self.old, dashboard=tag("d2"), chart=tag("bar2"), table=tag("table2"),
                            digest=tag("second"), values=fixture.encode(self.reference))
        self.obs = review.Observation(self.old, self.copy, self.old.digest, self.old.digest,
                                      self.copy.digest, 6, 2, 1, False, False)

    def test_retained_snapshot_and_owner_are_required_for_the_edited_series(self):
        edit = dict(private=True, previous_unchanged=True, effects=["private_copy"], viewers=["owner"],
                    state_from="T4", series=["T3", "T4"], tiles=["horizontal_bar", "table"],
                    revision=2, outcome="succeeded", tile_rows=self.reference["tiles"][0]["rows"])
        totals = ["350.00", "180.00"]
        review.compare_edit(edit, totals)
        for delta in (dict(viewers=["owner", "analyst"]), dict(previous_unchanged=1), dict(private=False),
                      dict(series=["T3", "fresh"]), dict(revision=2.0), dict(tiles=["bar", "table"]),
                      dict(effects=["replace"]), dict(tile_rows=edit["tile_rows"][::-1])):
            with self.assertRaises(ValueError):
                review.compare_edit(edit | delta, totals)
        with self.assertRaisesRegex(ValueError, "copy_values"):
            review.compare_edit(edit, ["350.00", "270.00"])

    def test_disjoint_native_projects_have_distinct_conflict_pointers_and_no_retry(self):
        observed = (1, 2, (5, 6), (1, 2), (503, 409), (8, 4, 1, 2, 12))
        result = review.compare_cuts(*observed)
        self.assertEqual(result["native_markers"], 8)
        self.assertEqual(result["ledger_steps"], 12)
        for pos, change in [(0, True), (0, 2), (1, 1), (2, (5, 7)), (3, (1, 3)),
                            (4, (200, 409)), (4, (503, 202)), (5, (8, 4, 1, 2, 13)),
                            (5, (9, 4, 1, 2, 12)), (5, (8, 4, 2, 2, 12)),
                            (5, (7, 3, 1, 2, 11)), (5, (12, 6, 1, 3, 18))]:
            with self.subTest(field=pos), self.assertRaises(ValueError):
                review.compare_cuts(*observed[:pos], change, *observed[pos + 1:])

    def test_joint_receipt_binds_each_ordered_pair(self):
        rows = self.reference["tiles"][0]["rows"]
        def receipt(values):
            digest = sha256(fixture.encode(values)).hexdigest()
            return ("## MAC-K30-002\nfour matches, two chart types on each revision: `" + digest + "`").encode()
        good = receipt(rows)
        self.assertEqual(review.joint_series(good), "70a018b7fadd34f2199398ca1ed7a5d669bb76dd70534e65de26eae816bfb1c0")
        for bad in (good.replace(b"four", b"two"), receipt(rows[::-1]), good + receipt(rows),
                    receipt([row[:2] + [rows[-1-i][2]] for i, row in enumerate(rows)])):
            with self.assertRaisesRegex(ValueError, "ordered_receipts"):
                review.joint_series(bad)

    def test_unpinned_or_reused_evidence_is_held(self):
        with self.assertRaisesRegex(ValueError, "copy_pin"):
            review.read_copy(b"unreviewed", b"", {})
        header = "run_id,case_id,fixture_revision,role_class,unexpected_effects,observed_result_ref,verdict\n"
        row = "mac-copy-01,K30,MAC-K30-001,synthetic,0," + review.HANDOFF + ",PASS fixture\n"
        with patch.object(review, "PIN", sha256(b"test").hexdigest()):
            for body in ("", row * 2, row.replace("K30", "K29"), row.replace("PASS", "FAIL"),
                         row.replace("synthetic", "other"), row.replace(",0,", ",1,")):
                with self.assertRaisesRegex(ValueError, "copy_(case|index)"):
                    review.read_copy(b"test", (header + body).encode(), {})

    def test_one_copy_and_distinct_unchanged_table(self):
        self.assertEqual(review.review(self.obs), "preserved_copy")
        for change in (dict(chart=self.old.chart), dict(table=self.old.table), dict(table=self.old.chart),
                       dict(chart=self.copy.table), dict(dashboard=self.old.dashboard),
                       dict(scope=tag("new")), dict(logical=tag("new")), dict(digest=self.old.digest),
                       dict(values=self.old.values)):
            with self.assertRaises(ValueError):
                review.review(replace(self.obs, candidate=replace(self.copy, **change)))
        for change in (dict(promotions=2), dict(branch_after=5), dict(revision_after=3), dict(promotions=True),
                       dict(candidate_on_refresh=tag("third")), dict(isolated=0)):
            with self.assertRaises(ValueError):
                review.review(replace(self.obs, **change))

    def test_malformed_copy_fails_before_comparison(self):
        for raw in (b'{}', b'{"tiles":[]}', b'{"tiles":[null,{}]}', b'{"tiles":[{},{}]}'):
            with self.assertRaisesRegex(ValueError, "edit_not_applied"):
                review.review(replace(self.obs, candidate=replace(self.copy, values=raw)))

    def test_independent_native_edit_is_preserved_and_conflict_visible(self):
        native = tag("operator")
        clash = replace(self.obs, source_at_check=native, source_on_refresh=native, isolated=True,
                        conflict_reported=True, branch_after=5, revision_after=1, promotions=0)
        self.assertEqual(review.review(clash), "isolated_conflict")
        for change in (dict(source_on_refresh=self.old.digest), dict(isolated=False),
                       dict(promotions=1), dict(conflict_reported=False), dict(revision_after=2)):
            with self.assertRaisesRegex(ValueError, "native_edit_lost"):
                review.review(replace(clash, **change))
        late = replace(self.obs, source_on_refresh=native)
        with self.assertRaisesRegex(ValueError, "silent_divergence"):
            review.review(late)
        self.assertEqual(review.review(replace(late, conflict_reported=True)), "owner_review")

    def test_permission_or_same_total_substitution_fails(self):
        for which in ("before", "candidate"):
            for change in (dict(owner_read=False), dict(viewer_read=True), dict(current_grant=False)):
                altered = replace(getattr(self.obs, which), **change)
                with self.assertRaisesRegex(ValueError, "view_withdrawn"):
                    review.review(replace(self.obs, **{which: altered}))
        for index in (0, 1):
            rows = self.reference["tiles"][index]["rows"]
            rows[0][2], rows[1][2] = rows[1][2], rows[0][2]
            wrong = replace(self.copy, values=fixture.encode(self.reference))
            with self.assertRaisesRegex(ValueError, "tile_mismatch"):
                review.review(replace(self.obs, candidate=wrong))
            rows[0][2], rows[1][2] = rows[1][2], rows[0][2]

    def test_horizontal_geometry_and_immutable_previous_file(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(tile_preview.runtime_log, "evidence",
                                                                 return_value=Path(temp).resolve()):
            result = review.references()
            original = (Path(temp) / result["original"]).read_bytes()
            edited = ElementTree.fromstring((Path(temp) / result["edited"]).read_bytes())
            self.assertTrue(result["synthetic"])
            self.assertFalse(result["native_session"])
            self.assertEqual(original, tile_preview.render())
            self.assertEqual(review.references(), result)
            self.assertEqual(len(list(Path(temp).iterdir())), 2)
        self.assertEqual([el.get("id") for el in edited.findall(".//input")], ["both", "prior"])
        self.assertFalse(any(n.tag == "script" or set(n.attrib) & {"href", "src"} for n in edited.iter()))
        rows = self.reference["tiles"][0]["rows"]
        self.assertEqual([node.text for node in edited.findall(".//{*}text[@class='product']")], list("ABCDE"))
        self.assertEqual([[c.text for c in r] for r in edited.findall(".//tbody/tr")], rows)
        rects = edited.findall(".//{*}rect")
        self.assertEqual(len(rects), 10)
        for i, row in enumerate(rows):
            for j, name in enumerate(("current", "previous")):
                bar = rects[2 * i + j]
                self.assertEqual(bar.get("class"), name)
                self.assertEqual(int(bar.get("x")), 44)
                self.assertEqual(f"{int(bar.get('width')) / 5:.2f}", row[j + 1])
