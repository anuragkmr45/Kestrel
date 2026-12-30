"""Ranking is a typed analytical obligation. Ties and relative change remain bounded."""

import unittest

from apps.interactive.planning import describe
from apps.interactive.query import Clarify
from tests.contract.test_obligations import run_query


class Ranking(unittest.TestCase):
    def ranked(self, question, rank="top", limit=1, **extra):
        return run_query(question, measure=("c5", "sum"), groups=["c3"], rank=rank, limit=limit, **extra)

    def test_superlative_and_explicit_cardinality(self):
        for text, side, count in (
            ("Which division has the highest total duration?", "top", 1),
            ("Which departments have the lowest total duration?", "bottom", 1),
            ("Which two departments had the greatest total duration?", "top", 2),
            ("Top 3 divisions by total duration", "top", 3),
            ("Bottom five divisions by sum of hours", "bottom", 5),
            ("Three leading divisions by total hours", "top", 3),
            ("शीर्ष दो विभाग कुल घंटे", "top", 2),
            ("neeche ke teen department kul hours", "bottom", 3),
        ):
            with self.subTest(text=text):
                sql = self.ranked(text, side, count)
                self.assertIn("DESC" if side == "top" else "ASC", sql.sql)
                if count > 1:
                    self.assertEqual(sql.row_cap, count)
                else:
                    self.assertIn("RANK() OVER", sql.sql)
                    self.assertLessEqual(sql.row_cap, 100)
                for wrong in [
                    ("none", 0),
                    ("bottom" if side == "top" else "top", count),
                    (side, count + 1),
                ]:
                    with self.assertRaises(Clarify):
                        self.ranked(text, *wrong)
        with self.assertRaises(Clarify):
            self.ranked("Top 3 divisions by total hours", limit=3, order="asc")
        with self.assertRaises(Clarify):
            self.ranked("Sum duration by division")

    def test_ties_and_ordinal_selection_have_different_semantics(self):
        first = self.ranked("Show the top 1 division by total duration")
        tied = self.ranked("Show the top 1 division by total duration including ties")
        self.assertNotIn("RANK() OVER", first.sql)
        self.assertEqual(first.row_cap, 1)
        self.assertIn("RANK() OVER", tied.sql)
        self.assertIn("IS NOT NULL", tied.sql)
        self.assertIn(tied.row_cap + 1, tied.args.values())
        self.assertIn("d0 ASC", first.sql)

    def test_growth_and_decline_must_order_the_correct_measure(self):
        for word, calc, side in [
            ("increase", "growth", "top"),
            ("decline", "decline", "top"),
            ("decrease", "decline", "bottom"),
        ]:
            with self.subTest(word=word):
                q = f"Which department had the {'biggest' if side == 'top' else 'smallest'} {word} in total duration between 2030 and 2031?"
                period = {"date": "c6", "start": "2031-01-01", "end_exclusive": "2032-01-01"}
                output = self.ranked(q, side, calculation=calc, comparison="prior_year", **period)
                self.assertIn(
                    "ORDER BY ((a0)::numeric - (b0)::numeric)"
                    if calc == "growth"
                    else "ORDER BY ((b0)::numeric - (a0)::numeric)",
                    output.sql,
                )
                for wrong in ("none", "decline" if calc == "growth" else "growth"):
                    with self.assertRaises(Clarify):
                        self.ranked(q, side, calculation=wrong, comparison="prior_year", **period)
                percent = q.replace(word, "percentage " + word)
                pct = self.ranked(percent, side, calculation=calc, comparison="percent_change", **period)
                self.assertIn("NULLIF(ABS((b0)::numeric),0)", pct.sql)
                with self.assertRaises(Clarify):
                    self.ranked(percent, side, calculation=calc, comparison="prior_year", **period)

    def test_grounded_change_and_undefined_percentage(self):
        view = {
            "rows": [["North", "26.4", "0", None]],
            "columns": ["District", "Current", "Prior", "Change %"],
            "dimensions": 1,
            "units": ["", "kg", "kg", "%"],
            "plan": {"calculation": "growth", "comparison": "prior_period"},
        }
        text = describe(view)
        self.assertIn("Change = 26.4 kg", text)
        self.assertIn("Change % = no value", text)
        view["rows"] = [["South", "3.250", "6.750", "-51.851852"]]
        view["plan"]["calculation"] = "decline"
        self.assertIn("Change = -3.500 kg", describe(view))
