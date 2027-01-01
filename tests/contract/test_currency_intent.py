"""Currency diagnostics use authorized measures. They never change an analytical plan."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from apps.interactive.planning import QUESTIONS, answer, validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_obligations import candidate, prepare


class CurrencyObligations(TestCase):
    def decision(self, text, *, expected="units", key="c1", op="sum", **options):
        ctx, fragment = prepare(text)
        fragment = replace(fragment, access=SimpleNamespace(scope_version=17))
        proposal = candidate(ctx, measure=(key, op), **options)
        original = deepcopy(proposal)
        with patch("apps.interactive.planning.execute", side_effect=AssertionError("unexpected SQL")):
            refusal = answer(proposal, ctx, fragment, None, None, scope=17, cancel=None)
        self.assertEqual((refusal.phase, refusal.hold_code), ("clarify", expected))
        self.assertEqual(refusal.message, QUESTIONS[expected])
        self.assertIsNone(refusal.result)
        self.assertEqual(proposal, original)

    def test_incompatible_amounts_precede_unidentified_measure(self):
        for text in (
            "Combine all denominations into one total",
            "Give me one sum across both currencies",
            "What is the total charge across all tenders?",
            "Combine the premiums in AUD and CHF.",
            "Total across AUD plus CHF",
            "Show me a single maximum irrespective of currency",
            "कुल शुल्क सभी मुद्राओं को मिलाकर",
            "sabhi currencies mila kar kul charge",
            "Mean premium across currencies",
            "Give the sum of claims, ignoring tender",
        ):
            with self.subTest(text=text):
                op = "max" if "maximum" in text else "avg" if text.startswith("Mean") else "sum"
                self.decision(text, op=op)

    def test_proposed_currency_scope_cannot_reinterpret_one_combined_amount(self):
        for options in (
            {"groups": ["c2"]},
            {"filters": [("c2", "eq", "AUD")]},
            {"filters": [("c2", "ne", "CHF")]},
        ):
            self.decision("Combine AUD and CHF into one sum of fees", **options)

    def test_do_not_override_omitted_selection_and_grouping(self):
        for q, reason in (
            ("Sum premiums in CHF", "filter_missing"),
            ("Sum premiums by currency", "grouping_missing"),
            ("Sum premiums per tender", "grouping_missing"),
            ("Sum premiums for each currency", "grouping_missing"),
            ("Total penalties in AUD", "metric_subject"),
            ("Sum fees in AUD except CHF", "filter_missing"),
            ("Total allowances", "metric_subject"),
            ("Sum premiums by currency for AUD and CHF", "filter_missing"),
        ):
            with self.subTest(q=q):
                self.decision(q, expected=reason)
        self.decision("Sum premiums across all currencies", key="c5", expected="metric_subject")
        self.decision("Count claims in AUD and CHF", key="t1", op="count", expected="filter_missing")

    def test_valid_group_and_single_currency_plans_and_counts_compile(self):
        for q, measure, groups, filters in [
            ("Sum fee by tender", ("c1", "sum"), ["c2"], []),
            ("Average premiums per currency", ("c1", "avg"), ["c2"], []),
            ("Sum premium in CHF", ("c1", "sum"), [], [("c2", "eq", "CHF")]),
            ("Count claims", ("t1", "count"), [], []),
            ("Count premiums", ("c1", "count"), [], []),
        ]:
            with self.subTest(q=q):
                ctx, frag = prepare(q)
                p = candidate(ctx, measure=measure, groups=groups, filters=filters)
                comp = compile_query(*validated_plan(p, ctx, frag))
                self.assertEqual(bool(comp.currency_groups), bool(groups))
                self.assertNotIn("CHF", comp.query.sql)
        ctx, frag = prepare("Sum premiums")
        p = candidate(ctx, measure=("c1", "sum"))
        with self.assertRaisesRegex(Clarify, "^units$"):
            compile_query(*validated_plan(p, ctx, frag))

    def test_unrelated_exclusions_do_not_hide_a_currency_conflict(self):
        for text in (
            "Combine both currencies into a net amount, skipping tier Flex",
            "Sum across all tenders except East",
            "Exclude Flex and calculate a single sum of fees in AUD and CHF",
            "Total in AUD and CHF without tier Flex",
            "One total excluding West across multiple currencies",
            "Ignoring currency, add up premiums except Flex",
            "Sum premiums, excluding East, in AUD plus CHF",
            "Combine all tenders excluding Flex and Plus",
        ):
            with self.subTest(text=text):
                self.decision(text)

    def test_negative_codes_are_not_a_second_positive_denomination(self):
        for q in (
            "Sum premiums in AUD, omitting CHF",
            "Total premiums in AUD but not CHF",
            "Sum fees excluding AUD and CHF",
            "Total premiums in AUD and exclude CHF",
            "Sum fee, AUD ko chhod kar, in CHF",
        ):
            with self.subTest(text=q):
                self.decision(q, expected="filter_missing")
        ctx, frag = prepare("Sum premiums in AUD except CHF")
        one = candidate(ctx, measure=("c1", "sum"), filters=[("c2", "eq", "AUD"), ("c2", "ne", "CHF")])
        out = compile_query(*validated_plan(one, ctx, frag))
        self.assertEqual(out.units, ["AUD"])
        self.assertTrue({"AUD", "CHF"} <= set(out.query.args.values()))

    def test_same_field_exclusion_list_still_has_to_bind_each_member(self):
        ctx, frag = prepare("Sum premiums in AUD excluding Flex and Plus")
        terms = [("c2", "eq", "AUD"), ("c4", "ne", "Flex"), ("c4", "ne", "Plus")]
        p = candidate(ctx, measure=("c1", "sum"), filters=terms)
        result = compile_query(*validated_plan(p, ctx, frag))
        self.assertTrue({"AUD", "Flex", "Plus"} <= set(result.query.args.values()))
        for filters in (terms[:-1], [*terms[:-1], ("c4", "eq", "Plus")]):
            with self.assertRaises(Clarify):
                validated_plan(candidate(ctx, measure=("c1", "sum"), filters=filters), ctx, frag)
