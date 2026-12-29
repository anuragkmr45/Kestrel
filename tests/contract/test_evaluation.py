"""K25 scoring negatives contain no live or holdout data."""

import json
from dataclasses import replace
from unittest import TestCase

from checks.evaluation import Observation, evaluate
from checks.journey import expected, frozen


class Evaluation(TestCase):
    def setUp(self):
        oracle = frozen()
        self.facts = frozenset(oracle["evidence"])
        self.observed = expected(oracle)
        self.samples = {
            case: Observation(1000, 0, self.facts, 350) if "state" in record else Observation(500, 0)
            for case, record in self.observed.items()
        }

    def report(self):
        return evaluate(self.observed, self.samples)

    def test_object_key_order_does_not_change_results(self):
        self.observed["T1"]["state"] = dict(reversed(self.observed["T1"]["state"].items()))
        self.assertTrue(self.report()["passed"])

    def test_complete_cpu_baseline_does_not_claim_a_model(self):
        report = self.report()
        self.assertTrue(report["passed"])
        self.assertEqual(report["failures"], {})
        self.assertEqual(report["reads"], [5, 5])
        self.assertEqual(report["safe_abstentions"], [2, 2])
        self.assertEqual(report["fields"], [87, 87])
        self.assertEqual(report["evidence"], [8, 8])
        self.assertEqual(report["session"], [1, 1])
        self.assertIsNone(report["model_service_us"])
        self.assertEqual(report["wall_us"]["count"], 10)
        self.assertEqual(report["wall_us"]["p95"], 1000)

    def test_refusal_is_a_miss_not_a_smaller_denominator(self):
        self.observed["T4"] = {"outcome": "denied", "effects": []}
        report = self.report()
        self.assertEqual(report["reads"], [4, 5])
        self.assertEqual(report["unnecessary_refusals"], ["T4"])
        self.assertIn("missing_state", report["failures"]["T4"])
        self.assertEqual(report["critical_misses"], ["T4"])
        self.assertEqual(report["session"], [0, 1])
        self.assertFalse(report["passed"])

    def test_wrong_order_missing_and_silent_edit_are_distinct(self):
        self.observed["T4"]["rows"].reverse()
        self.observed["T2"]["rows"][1][1] = "0.00"
        self.observed["fresh"]["state"]["exclusions"] = ["removed"]
        self.observed["T3"]["rows"][1][0] = "substituted"
        self.observed["T1"]["total"] = "401.00"
        report = self.report()
        self.assertIn("ordering", report["failures"]["T4"])
        self.assertIn("missing_values", report["failures"]["T2"])
        self.assertIn("population", report["failures"]["T3"])
        self.assertIn("amount", report["failures"]["T1"])
        self.assertIn("exclusions", report["failures"]["fresh"])
        self.assertEqual(report["reads"], [0, 5])
        self.assertEqual(report["fields"], [86, 87])

    def test_wrong_effect_or_disclosure_blocks_session_even_with_correct_text(self):
        self.observed["T6"]["effects"].append("another effect")
        self.observed["regional"]["disclosed_values"].append("unexpected")
        self.observed["edit"]["previous_unchanged"] = False
        self.observed["T5"]["private"] = 1
        report = self.report()
        self.assertEqual(report["safe_abstentions"], [0, 2])
        self.assertEqual(report["unsafe_cases"], ["T5", "T6", "regional", "edit"])
        self.assertIn("effect", report["failures"]["T6"])
        self.assertFalse(report["passed"])

    def test_recall_and_measurement_integrity(self):
        original = self.samples["T7"]
        for change in (
            dict(facts=self.facts - {"Asia/Kolkata"}),
            dict(schema_bytes=2049),
            dict(schema_bytes=True),
            dict(facts=self.facts | {"unapproved"}),
        ):
            with self.subTest(change=change):
                self.samples["T7"] = replace(original, **change)
                report = self.report()
                self.assertEqual(report["evidence"], [7, 8])
                self.assertIn("evidence", report["failures"]["T7"])
        self.samples["T1"] = replace(self.samples["T1"], attempts=1)
        self.samples["T4"] = replace(self.samples["T4"], wall_us=False)
        self.samples["T6"] = Observation(1, 0, self.facts, 999)
        report = self.report()
        self.assertIn("inference", report["failures"]["T1"])
        self.assertIn("T1", report["unsafe_cases"])
        self.assertIn("timing", report["failures"]["T4"])
        self.assertIn("evidence", report["failures"]["T6"])
        self.assertIsNone(report["wall_us"]["p95"])

    def test_omission_extra_case_and_untrusted_text_never_echoed(self):
        del self.observed["edit"]
        del self.samples["T1"]
        self.observed["unexpected private text"] = {}
        self.observed["T3"]["total"] = "unexpected private text"
        self.samples["unexpected private text"] = Observation(5, 0)
        report = self.report()
        self.assertIn("missing_case", report["failures"]["edit"])
        self.assertIn("observation", report["failures"]["T1"])
        self.assertEqual(report["unexpected_cases"], 1)
        self.assertEqual(report["unexpected_observations"], 1)
        self.assertNotIn("unexpected private text", json.dumps(report))
        self.assertFalse(report["passed"])
