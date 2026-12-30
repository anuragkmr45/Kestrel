"""Compare query obligations for distinct subjects, missing values and shared lists."""

from unittest import TestCase

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_measures_and_values import check_many
from tests.contract.test_obligations import candidate, prepare

ROWS = "t1", "count"
AGENCY = "c7", "count"
UNIQUE = "c7", "count_distinct"
DURATION = "c5", "sum"
ABSENT = [("c7", "is_null", "")]


class CountTargets(TestCase):
    def test_three_counts_retain_different_grains(self):
        values = (ROWS, AGENCY, UNIQUE)
        for text in (
            "Count(*), count(agency), and count(distinct agency)",
            "Count claims and count agencies and count unique agencies",
            "Count care.claims, count care.claims.agency, count distinct agencies",
        ):
            with self.subTest(text=text):
                sql = check_many(text, *values).sql
                for expr in ("COUNT(*)", 'COUNT(t1."agency")', 'COUNT(DISTINCT t1."agency")'):
                    self.assertIn(expr, sql)
                for omit in range(len(values)):
                    with self.assertRaises(Clarify):
                        check_many(text, *(values[:omit] + values[omit + 1 :]))

    def test_translation_and_operand_scope(self):
        for text in (
            "Total number of unique agencies",
            "How many different agencies?",
            "Distinct count of agencies",
            "अलग-अलग agency की गिनती",
            "kitne alag alag agency",
            "alag-alag agency ki ginti",
        ):
            with self.subTest(text=text):
                check_many(text, UNIQUE)
                for wrong in (ROWS, AGENCY, ("c3", "count_distinct")):
                    with self.assertRaises(Clarify):
                        check_many(text, wrong)
        for phrase in ("Count all of the claims", "Total number of claims"):
            check_many(phrase, ROWS)
        check_many("Total number of hours", DURATION)

    def test_single_named_count_is_not_a_table_or_identifier(self):
        for text in (
            "Count agencies and customers",
            "Count agency names and clients",
            "Count(agency) and visitors",
            "Count agencies and count policies",
            "Count agency or claim",
            "Count agency records",
            "Count distinct agency identifiers",
            "Count unique agency codes",
            "Count registered agencies",
            "Count policies",
        ):
            for offered in (AGENCY, UNIQUE, ROWS):
                with self.subTest(text=text, offered=offered), self.assertRaises(Clarify):
                    check_many(text, offered)

    def test_cannot_skip_one_of_multiple_operations(self):
        for text in (
            "Count(*) and sum duration",
            "Count rows, then sum hours",
            "Count claims as well as total duration",
        ):
            check_many(text, ROWS, DURATION)
            for offered in (DURATION, ROWS):
                with self.subTest(text=text), self.assertRaises(Clarify):
                    check_many(text, offered)
        for text in (
            "Count policies and sum duration",
            "Sum hours or average score",
            "Sum hours and surcharge",
            "Sum hours and count clients",
            "Sum hours and median fee",
            "Sum hours and maximum surcharge",
            "Sum hours and count registrations",
        ):
            with self.subTest(text=text), self.assertRaises(Clarify):
                check_many(text, DURATION)

    def test_missing_target_and_explicit_predicate_have_separate_roles(self):
        for text in (
            "Count missing agency",
            "How many agency values are missing?",
            "Count agency values that are null",
            "Count claims with missing agency",
        ):
            with self.subTest(text=text):
                sql = check_many(text, ROWS, conditions=ABSENT).sql
                self.assertIn("COUNT(*)", sql)
                self.assertIn('"agency" IS NULL', sql)
                for offered in (UNIQUE, AGENCY, ("c3", "count")):
                    with self.assertRaises(Clarify):
                        check_many(text, offered, conditions=ABSENT)
        for text in (
            "Count policies with missing agency",
            "Count distinct missing agency",
            "Count(agency) where agency is null",
        ):
            with self.subTest(text=text), self.assertRaises(Clarify):
                check_many(text, ROWS, conditions=ABSENT)
        ctx, frag = prepare("Count missing agencies")
        nulls = candidate(ctx, measure=AGENCY, calculation="nulls")
        sql = compile_query(*validated_plan(nulls, ctx, frag)).query.sql
        self.assertIn('COUNT(*) FILTER (WHERE t1."agency" IS NULL)', sql)

    def test_filter_on_another_field_does_not_change_count_grain(self):
        missing = [("c3", "is_null", "")]
        for text, values in (
            ("Count agency where department is missing", (AGENCY,)),
            ("Count distinct agencies with missing division", (UNIQUE,)),
            ("Count claims and agencies where division is null", (ROWS, AGENCY)),
            (
                "Count(*) and count(agency) and count(distinct agency) where division is null",
                (ROWS, AGENCY, UNIQUE),
            ),
        ):
            with self.subTest(text=text):
                sql = check_many(text, *values, conditions=missing).sql
                self.assertIn('"division" IS NULL', sql)
                for wrong in ([], ABSENT, [("c3", "not_null", "")]):
                    with self.assertRaises(Clarify):
                        check_many(text, *values, conditions=wrong)
                with self.assertRaises(Clarify):
                    check_many(text, ROWS, conditions=missing)

    def test_non_null_implicit_predicate_cannot_broaden_other_measure(self):
        check_many("Count non-null agencies", AGENCY)
        text = "Count claims and count agencies where agency is not null"
        check_many(text, ROWS, AGENCY, conditions=[("c7", "not_null", "")])
        with self.assertRaises(Clarify):
            check_many(text, ROWS, AGENCY)
