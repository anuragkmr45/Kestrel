import unittest
from copy import deepcopy

from checks.scale_domains import (
    PROFILE,
    amounts_by_currency,
    check_business_plan,
    expected_business,
    run,
    stub_tokens,
)


class ScaleLimits(unittest.TestCase):
    def test_stub_boundary(self):
        limit = PROFILE["allocations"]["schema"]
        self.assertEqual(stub_tokens("x" * (limit - 2)), limit)
        with self.assertRaisesRegex(ValueError, "schema_cap"):
            stub_tokens("₹" * (limit // 3 + 1))

    def test_unapproved_size_never_opens_connection(self):
        with self.assertRaisesRegex(ValueError, "fixture_size"):
            run("facts", 10**10)

    def test_business_fixture_has_independent_multi_currency_reference(self):
        self.assertEqual(
            expected_business(20),
            [
                ("zone-0", "EUR", 16755, 2),
                ("zone-0", "JPY", 8215, 1),
                ("zone-0", "USD", 14110, 2),
                ("zone-1", "EUR", 9210, 1),
                ("zone-1", "JPY", 10930, 2),
                ("zone-1", "USD", 5450, 1),
                ("zone-2", "EUR", 8550, 1),
                ("zone-2", "JPY", 9420, 2),
                ("zone-2", "USD", 9910, 1),
            ],
        )

    def test_report_combines_regions_only_within_each_currency(self):
        self.assertEqual(
            amounts_by_currency(expected_business(20)),
            {"EUR": 34515, "JPY": 28565, "USD": 29470},
        )

    def test_business_plan_requires_join_keys_and_bounded_grouping(self):
        plan = {
            "Node Type": "HashAggregate",
            "Plan Rows": 12,
            "Temp Written Blocks": 0,
            "Plans": [
                {
                    "Node Type": "Hash Join",
                    "Hash Cond": "(o.supplier_id = s.supplier_id)",
                    "Plans": [
                        {
                            "Node Type": "Hash Join",
                            "Hash Cond": "(l.order_id = o.order_id)",
                            "Plans": [
                                {"Node Type": "Seq Scan", "Relation Name": "service_lines"},
                                {
                                    "Node Type": "Seq Scan",
                                    "Relation Name": "service_orders",
                                    "Filter": "((placed_on >= '2025-01-01') AND (state = 'posted'))",
                                },
                            ],
                        },
                        {"Node Type": "Seq Scan", "Relation Name": "service_suppliers"},
                    ],
                }
            ],
        }
        check_business_plan(plan, 10000)
        missing_join_key = deepcopy(plan)
        missing_join_key["Plans"][0]["Plans"][0]["Hash Cond"] = "(l.order_id = o.other_id)"
        missing_filter = deepcopy(plan)
        del missing_filter["Plans"][0]["Plans"][0]["Plans"][1]["Filter"]
        for invalid in (
            {**plan, "Plan Rows": 13},
            {**plan, "Plans": [{"Node Type": "Seq Scan", "Relation Name": "service_orders"}]},
            missing_join_key,
            missing_filter,
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                check_business_plan(invalid, 10000)

