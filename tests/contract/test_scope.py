import json
import unittest

from checks.scope import SOURCE, check, check_example, check_record


class SyntheticScope(unittest.TestCase):
    def setUp(self):
        self.scope = json.loads(SOURCE.read_text())

    def test_approval_is_synthetic_only(self):
        check_record()
        check(self.scope)
        for change in [{"data": "live"}, {"status": "approved"}, {"approver": "automation"},
                       {"production_approval": "Approved"}, {"real_data_authorized": True},
                       {"production_metric_certified": True}, {"workload_status": "measured"}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(self.scope | change)

    def test_workload_and_business_targets(self):
        self.assertEqual(self.scope["languages_percent"], {"en": 70, "hinglish": 20, "hi": 10})
        self.assertEqual(self.scope["peak"]["users"], [1, 5, 10, 20])
        self.assertEqual(self.scope["p95_target_ms_exclusive"], {"lookup": 5000, "analysis": 15000})
        self.assertEqual(self.scope["minimum_percent"], {
            "business_accuracy": 95, "state_retention": 98, "critical_regressions": 100})
        self.assertEqual(self.scope["regression_inr"], {
            "T1": "400.00", "T3": "350.00", "T4": "180.00", "fresh_2024": "270.00"})

    def test_role_does_not_grant_data(self):
        for role in ("administrator", "data_steward"):
            with self.assertRaises(ValueError):
                check_example(self.scope, self.scope["example"] | {"role": role})
        check_example(self.scope, self.scope["example"] | {"role": "india_viewer"})

    def test_paired_t1(self):
        case = self.scope["example"]
        self.assertEqual((case["start"], case["end_exclusive"], case["amount"], case["unit"]),
                         ("2025-01-01", "2026-01-01", "400.00", "INR"))
        check_example(self.scope, case)
        for change in [{"country": "Germany"}, {"metric": "sales"}, {"metric": "net_revenue@4"},
                       {"population": "everyone"}, {"role": "other"}, {"unit": "USD"},
                       {"amount": "401.00"}, {"start": "2024-01-01"},
                       {"end_exclusive": case["start"]}, {"question": "arbitrary_sql"}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_example(self.scope, case | change)

    def test_wrong_load_split(self):
        for value in [99, -1, True, 100.0]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                check(self.scope | {"languages_percent": {"en": value}})
