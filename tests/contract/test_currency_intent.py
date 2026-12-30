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
