"""No database, network, model or browser needed for the Windows evidence comparison."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from deploy.windows import journey_review as audit


def frozen():
    cases = {
        "T1": {"state": {}},
        "T2": {"state": {"month": 1}, "columns": ["month"], "rows": [["01"]]},
        "T3": {"state": {}, "rows": [["A", "350.00"]]},
        "T4": {"state": {"source": "T3"}, "rows": [["A", "180.00"]]},
        "T5": {"series": ["T3", "T4"]},
        "T6": {"disclosed_values": [], "effects": []},
        "T7": {"version": 0},
        "edit": {"series": ["T3", "T4"], "previous_unchanged": True},
        "regional": {"outcome": "needs_input", "effects": []},
        "fresh": {"state": {}, "rows": [["B", "270.00"]]},
    }
    items = [{"id": key, "expected": value} for key, value in cases.items()]
    return {"turns": items[:7], "paired": items[7:], "context": {"unit": "INR"}}


class JourneyReview(unittest.TestCase):
    def setUp(self):
        self.expected = audit.projection(frozen())
        self.fields = sum(len(rec.get("state", {})) for rec in self.expected.values())
        self.doc = dict(fixture="sales-critical-v1", scope="Synthetic Chrome and API. Private BI fixture only.",
                        expected=deepcopy(self.expected), observed=deepcopy(self.expected),
                        score=dict(passed=True, failed=[], unexpected_cases=0,
                                   state_matched=self.fields, state_total=self.fields))

    def test_inherited_rows_and_state(self):
        self.assertEqual(audit.compare(self.expected, self.doc), self.fields)
        self.assertEqual(self.expected["edit"]["tile_rows"], [["A", "350.00", "180.00"]])
        self.assertEqual(self.expected["T5"]["state"], {"unit": "INR", "source": "T3"})
        self.assertEqual(self.expected["T7"]["rows"], [["01"]])

    def test_same_change_in_both_sides_or_extra_disclosure_is_rejected(self):
        for label, change in (("T5", {"rows": []}), ("T6", {"extra": "discard"}),
                              ("T7", {"version": False}), ("edit", {"previous_unchanged": 1}),
                              ("regional", {"outcome": "succeeded"}), ("fresh", {"rows": [["B", "180.00"]]})):
            for targets in (("observed",), ("expected", "observed")):
                doc = deepcopy(self.doc)
                for target in targets:
                    doc[target][label].update(change)
                with self.assertRaises(audit.Invalid):
                    audit.compare(self.expected, doc)

    def test_untrusted_score_scope_and_duplicate_cases(self):
        for change in ({"scope": "live"}, {"score": self.doc["score"] | {"passed": 1}}, {"extra": 0}):
            with self.assertRaises(audit.Invalid):
                audit.compare(self.expected, self.doc | change)
        data = frozen()
        data["paired"].append(data["paired"][0])
        with self.assertRaisesRegex(audit.Invalid, "unexpected_cases"):
            audit.projection(data)
        data = frozen()
        data["turns"][3]["expected"]["rows"][0][0] = "C"
        with self.assertRaisesRegex(audit.Invalid, "changed_membership"):
            audit.projection(data)

    def test_no_blob_read_for_an_unreviewed_or_oversized_object(self):
        with (patch.object(audit.peer, "git", return_value=b"dev/gpu") as git,
              patch.object(audit.peer, "local_json", return_value={"reviewed": audit.JOURNEY})):
            with self.assertRaisesRegex(audit.Invalid, "full_commit_required"):
                audit.review("dev/mac")
            git.assert_not_called()
            git.side_effect = [b"dev/gpu", b"", b"", audit.Invalid("git_check_failed")]
            with patch.object(audit, "read_blob") as read, self.assertRaises(audit.Invalid):
                audit.review("a" * 40)
            read.assert_not_called()
        with patch.object(audit.peer, "git", return_value=b"99999999") as git:
            with self.assertRaisesRegex(audit.Invalid, "invalid_evidence_size"):
                audit.read_blob(audit.JOURNEY, "observed.k18.json")
            git.assert_called_once()

    def test_changed_pin_rejected_before_report_is_read(self):
        with (patch.object(audit.peer, "git", return_value=b"dev/gpu"),
              patch.object(audit.peer, "local_json", return_value={"reviewed": audit.JOURNEY}),
              patch.object(audit, "read_blob", return_value=b"{}") as read,
              self.assertRaisesRegex(audit.Invalid, "fixture_pin_mismatch")):
            audit.review(audit.JOURNEY)
        read.assert_called_once_with(audit.JOURNEY, "v1/critical.json")
