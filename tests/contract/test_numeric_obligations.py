"""No missing, inverted or approximate threshold may reach the compiler."""

from unittest import TestCase

from apps.interactive.query import Clarify
from tests.contract.test_measures_and_values import check_many

ROWS = "t1", "count"


class NumericObligations(TestCase):
    def test_incomplete_or_unrepresentable_conditions_fail_closed(self):
        for tail in (
            "where score exceeds duration",
            "where duration > score",
            "where duration = score",
            "where score >",
            "where score is large",
            "where score is under twelve",
            "where duration between five and twenty",
            "where duration equals ten",
            "with duration",
            "without duration",
            "excluding score",
            "except division",
            "without agency",
            "where score is not available",
            "where score > 1e7",
            "where score >= 4.3.1",
            "where score >= 90000000000000000000000",
        ):
            with self.subTest(tail=tail), self.assertRaises(Clarify):
                check_many("Count claims " + tail, ROWS)

    def test_one_valid_condition_does_not_cover_another(self):
        for tail in (
            "and duration above",
            "and duration below score",
            "and duration is negative",
            "and less than duration",
            "and below",
            "and <= ",
            "and excluding duration",
        ):
            with self.subTest(tail=tail), self.assertRaises(Clarify):
                check_many(
                    "Count claims with score over 7 " + tail, ROWS, conditions=[("c9", "gt", "7")]
                )

    def test_unsupported_scale_and_exclusion_cannot_invert_a_range(self):
        for term in ("over 9 percent", ">9%", "above 9 million", "over 9,000", "not > 9"):
            with self.subTest(term=term), self.assertRaises(Clarify):
                check_many("Count claims where duration " + term, ROWS, conditions=[("c5", "gt", "9")])
        for q in ("Count claims excluding duration over 9", "Count claims without duration > 9"):
            with self.assertRaises(Clarify):
                check_many(q, ROWS, conditions=[("c5", "gt", "9")])
        with self.assertRaises(Clarify):
            check_many(
                "Count claims with score over 7 and under 30%",
                ROWS,
                conditions=[("c9", "gt", "7"), ("c9", "lt", "30")],
            )

    def test_inclusive_negations_bind_the_same_integer_across_languages(self):
        for op, clauses in (
            ("ge", ("not less than 5", "5 से कम नहीं।", "5 se kam nahi")),
            ("le", ("is not over 5", "not greater than 5", "५ से अधिक नहीं", "5 se zyada nahin")),
            ("lt", ("under 5", "५ से कम", "5 se kam")),
            ("gt", ("above 5", "५ से अधिक", "5 se adhik")),
            ("ne", ("does not equal 5", "is not equal to 5", "!= 5")),
        ):
            for clause in clauses:
                text = "Count claims where duration " + clause
                with self.subTest(op=op, clause=clause):
                    check_many(text, ROWS, conditions=[("c5", op, "5")])
                    for other in {"eq", "lt", "gt", "le", "ge", "ne"} - {op}:
                        with self.assertRaises(Clarify):
                            check_many(text, ROWS, conditions=[("c5", other, "5")])

    def test_compound_conditions_and_legitimate_exclusions(self):
        for text, conditions in (
            ("with duration >= 4 and <= 11", [("c5", "ge", "4"), ("c5", "le", "11")]),
            ("excluding duration 5", [("c5", "ne", "5")]),
            ("with duration from -5 to 9", [("c5", "ge", "-5"), ("c5", "le", "9")]),
            ("where duration is not null", [("c5", "not_null", "")]),
            (
                "where score is null and duration is not null",
                [("c9", "is_null", ""), ("c5", "not_null", "")],
            ),
            ("where duration over 5 and score under 9", [("c5", "gt", "5"), ("c9", "lt", "9")]),
        ):
            with self.subTest(text=text):
                check_many("Count claims " + text, ROWS, conditions=conditions)
                with self.assertRaises(Clarify):
                    check_many("Count claims " + text, ROWS, conditions=conditions[:-1])
