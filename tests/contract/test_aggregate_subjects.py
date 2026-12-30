"""Bind a calculation only to the authorized subject(s) of its own clause."""

from unittest import TestCase

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_measures_and_values import check_many
from tests.contract.test_obligations import candidate, prepare

HOURS = ("c5", "sum")
SCORE = ("c9", "sum")


class AggregateSubjects(TestCase):
    def test_unknown_qualifiers_and_unrelated_columns_cannot_supply_a_subject(self):
        for text in (
            "Calculate total overtime hours",
            "Sum revenue excluding hours",
            "Sum of credit for hours",
            "Total days with hours",
            "Total hours score",
            "Total shortfall for each claim with hours",
            "Sum an unapproved fee and hours",
            "Missing subject and hours summed",
            "कुल अनुपस्थित घंटे।",
            "कुल घाटा और घंटे का योग।",
            "kul kalpanik hours",
        ):
            with self.subTest(text=text), self.assertRaises(Clarify):
                check_many(text, HOURS)

    def test_only_a_registered_multiword_meaning_can_bind(self):
        text = "What is the total of overtime hours?"
        ctx, frag = prepare(text)
        proposal = candidate(ctx, measure=SCORE)
        with self.assertRaises(Clarify):
            validated_plan(proposal, ctx, frag)
        frag.columns["c9"]["rules"]["aliases"].append("overtime hours")
        sql = compile_query(*validated_plan(proposal, ctx, frag)).query.sql
        self.assertIn('SUM((t1."score")', sql)
        with self.assertRaises(Clarify):
            validated_plan(candidate(ctx, measure=HOURS), ctx, frag)

    def test_bare_column_does_not_authorize_an_arbitrary_aggregate(self):
        for text in ("Show hours", "What are overtime hours?", "घंटे बताओ।", "hours dikhao"):
            for operation in ("sum", "min", "avg", "count"):
                with self.subTest(text=text, operation=operation), self.assertRaises(Clarify):
                    check_many(text, ("c5", operation))

    def test_shared_trailing_verb_applies_to_every_named_operand(self):
        for text in (
            "Duration and score summed",
            "घंटे और score का योग।",
            "hours aur score ka kul",
            "Score and hours total",
        ):
            with self.subTest(text=text):
                sql = check_many(text, HOURS, SCORE).sql
                self.assertIn('SUM((t1."duration")', sql)
                self.assertIn('SUM((t1."score")', sql)
                for wrong in ((HOURS,), (SCORE,), (HOURS, ("c9", "avg"))):
                    with self.assertRaises(Clarify):
                        check_many(text, *wrong)

    def test_valid_postfix_forms_and_a_separate_clause(self):
        for text in ("Hours, summed", "घंटे का योग।", "घंटे का कुल बताओ।", "hours ka kul batao"):
            with self.subTest(text=text):
                check_many(text, HOURS)
                with self.assertRaises(Clarify):
                    check_many(text, ("c5", "avg"))
        sql = check_many("Total hours, broken down by tier", HOURS, groups=["c4"]).sql
        self.assertIn("GROUP BY", sql)
