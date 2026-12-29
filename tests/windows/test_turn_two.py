"""Synthetic checks for the MAC-K23-002 CPU review. No container or prompt material."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from deploy.windows import coordination as peer, turn_two as probe


class TurnTwo(unittest.TestCase):
    def setUp(self):
        self.state = {"metric": "e1", "metric_revision": 5, "calendar": "gregorian",
                      "population": "all_permitted", "dimensions": [], "period": {"start": "2025-01-01"},
                      "filters": [{"field": "e6", "operator": "eq", "values": ["e7"]},
                                  {"field": "e2", "operator": "exclude", "values": ["e8"]}]}

    def test_require_reviewed_commit_and_exact_bytes(self):
        with (patch.object(peer, "require_reviewed", side_effect=peer.Invalid("review_required")),
              patch.object(peer, "git") as git, self.assertRaises(peer.Invalid)):
            probe.original()
        git.assert_not_called()
        with (patch.object(peer, "require_reviewed"), patch.object(peer, "git", return_value=b"2048") as git,
              self.assertRaises(ValueError)):
            probe.original()
        git.assert_called_once()
        with patch.object(probe.fixture, "decode") as decode:
            for raw in (b"", b"x" * 1959, b"x" * 1960):
                with self.assertRaises(ValueError):
                    probe.vector(raw)
            decode.assert_not_called()

    def test_fixture_restriction_cannot_change_the_mac_schema(self):
        fields = {"changes": {"items": {"properties": {"values": {"uniqueItems": True}}}},
                  "dimensions": {"uniqueItems": True}, "metric": {"const": "e1"}}
        source = {"type": "object", "properties": deepcopy(fields)}
        strict = probe.candidate(source)["properties"]
        self.assertEqual(strict, {"changes": {"const": []}, "dimensions": {"const": []},
                                  "metric": {"const": "e1"}})
        self.assertEqual(source["properties"], fields)
        source["properties"]["dimensions"]["uniqueItems"] = False
        with self.assertRaises(ValueError):
            probe.candidate(source)

    def test_retain_every_protected_field_and_reject_a_write(self):
        old = deepcopy(self.state)
        self.assertEqual(probe.check_state({"state": {"analysis": self.state}, "aliases": {"e8": "F"}}), 8)
        self.assertEqual(self.state, old)
        result = dict(self.state, period=probe.PERIOD)
        reply = dict(reversed(probe.delta().items()))
        self.assertTrue(probe.retained(old, reply, result))
        for changed in (dict(result, filters=[]), dict(result, metric_revision=5.0),
                        dict(result, cohort=None), dict(result, extra=True)):
            self.assertFalse(probe.retained(old, reply, changed))
        for changed in (dict(reply, action="create_draft"), dict(reply, changes=[{}]),
                        dict(reply, top_n=False), dict(reply, metric="e7")):
            self.assertFalse(probe.retained(old, changed, result))

    def test_changed_alias_or_lost_exclusion_never_passes(self):
        for alias, filters in (("X", self.state["filters"]), ("F", self.state["filters"][:1])):
            with self.assertRaises(ValueError):
                probe.check_state({"state": {"analysis": dict(self.state, filters=filters)},
                                   "aliases": {"e8": alias}})

    def test_redacted_numeric_report_only(self):
        report = dict.fromkeys(probe.METRICS, 1)
        report.update(input_tokens=2, output_reserve=2048, state_controls=8, grammar_controls=5,
                      unsupported_arrays=2)
        public = probe.public_report(json.dumps(report).encode())
        self.assertFalse(public["original_xgrammar"] or public["live_model"])
        self.assertTrue(public["narrower_fixture_only"])
        for extra in ({"extra": 1}, {"core_tokens": "marker"}, {"state_controls": 7},
                      {"grammar_controls": True}, {"input_tokens": 6145, "content_tokens": 6144},
                      {"output_reserve": 1}, {"template_overhead": -1}):
            with self.assertRaises(ValueError):
                probe.public_report(json.dumps(report | extra).encode())
