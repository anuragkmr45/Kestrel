import json
import unittest

from checks.scope import SOURCE, check, check_example


class SyntheticScope(unittest.TestCase):
    def setUp(self):
        self.scope = json.loads(SOURCE.read_text())

    def test_draft_has_no_authority(self):
        check(self.scope)
        for change in [{"data": "live"}, {"status": "approved"}, {"approver": "automation"}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(self.scope | change)

    def test_paired_t1(self):
        case = self.scope["example"]
        self.assertEqual((case["start"], case["end_exclusive"], case["amount"], case["unit"]),
                         ("2025-01-01", "2026-01-01", "400.00", "INR"))
        check_example(self.scope, case)
        for change in [{"country": "Germany"}, {"metric": "sales"}, {"metric": "net_revenue@4"},
                       {"population": "everyone"}, {"role": "other"}, {"unit": "USD"},
                       {"end_exclusive": case["start"]}, {"question": "arbitrary_sql"}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_example(self.scope, case | change)

    def test_wrong_load_split(self):
        for value in [99, -1, True, 100.0]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                check(self.scope | {"languages_percent": {"en": value}})
