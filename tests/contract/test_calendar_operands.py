"""Calendar words must not turn a reporting year into a numeric filter."""

import unittest
from types import SimpleNamespace

from apps.interactive.entities import value_candidates


class CalendarOperands(unittest.TestCase):
    def operands(self, question):
        field = SimpleNamespace(id="c1", roles=["filter"], type="number", name="mileage")
        choices = value_candidates(question, None, {"c1": {"rules": {}}}, [field], 8)
        return [v.label for v in choices.values]

    def test_equivalent_year_prepositions(self):
        for year in (1997, 2032):
            for prep in ("for", "in", "during", "for the year"):
                with self.subTest(year=year, prep=prep):
                    self.assertEqual(self.operands(f"Average mileage by route {prep} {year}."), [])

    def test_equal_operand_and_year_have_distinct_occurrences(self):
        self.assertEqual(self.operands("Mileage over 2032 in 2032"), ["2032"])
        self.assertEqual(self.operands("For 1997, mileage above 1997"), ["1997"])

    def test_keep_noncalendar_quantities(self):
        self.assertEqual(self.operands("Mileage over 1987.25"), ["1987.25"])
        self.assertEqual(self.operands("Mileage under 2032"), ["2032"])
        self.assertEqual(self.operands("Mileage for 125 routes"), ["125"])


class QuantityOperands(unittest.TestCase):
    def test_sum_requires_the_bound_additive_operand(self):
        from apps.interactive.query import Clarify
        from tests.contract.test_obligations import validate

        for phrase in ("Total number of hours", "Sum of the number of hours", "Sum of hours"):
            with self.subTest(phrase=phrase):
                validate(phrase, measure=("c5", "sum"))
                for wrong in (("c5", "count"), ("c9", "sum"), ("t1", "count")):
                    with self.assertRaises(Clarify):
                        validate(phrase, measure=wrong)
        validate("Number of hours", measure=("c5", "count"))
        validate("Total number of partners", measure=("c7", "count"))
