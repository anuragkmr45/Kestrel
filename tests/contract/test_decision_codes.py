"""Expose a bounded local decision, never model or application exception text."""

from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from apps.interactive.planning import QUESTIONS, answer, clarification
from tests.contract.test_obligations import candidate, prepare


class DecisionCodes(TestCase):
    def test_whitelist_never_echoes_arbitrary_data(self):
        for value in (None, "unknown model phrase", "filter field", "metric_extra\n", "model_clarify"):
            with self.subTest(value=value):
                item = clarification(value)
                self.assertEqual(item.hold_code, "ambiguous")
                self.assertEqual(item.message, QUESTIONS["ambiguous"])
                self.assertEqual(item.phase, "clarify")
                self.assertIsNone(item.result)
        for key in QUESTIONS:
            item = clarification(key)
            self.assertEqual(item.hold_code, key)
            self.assertEqual(item.phase, "unsupported" if key == "unavailable" else "clarify")
            self.assertRegex(key, r"^[a-z_]{1,32}$")

    def held(self, text, **kw):
        ctx, frag = prepare(text)
        proposal = candidate(ctx, **kw)
        response = answer(
            proposal,
            ctx,
            replace(frag, access=SimpleNamespace(scope_version=7)),
            None,
            None,
            scope=7,
            cancel=None,
        )
        self.assertIsNone(response.result)
        self.assertIn(response.phase, ("clarify", "unsupported"))
        return response

    def test_model_and_local_causes_differ_even_when_messages_match(self):
        message = self.held("Sum hours", measure=None, source="", intent="clarify", reason="metric")
        self.assertEqual(message.message, clarification("metric").message)
        self.assertEqual(message.hold_code, "model_clarify")
        reject = self.held(
            "Sum hours", measure=None, source="", intent="unsupported", reason="unavailable"
        )
        self.assertEqual(reject.hold_code, "model_unsupported")
        self.assertEqual(reject.phase, "unsupported")

    def test_missing_reversed_and_extra_predicates(self):
        for filters, code in [
            ([], "filter_missing"),
            ([("c3", "ne", "West")], "filter_missing"),
        ]:
            response = self.held("Sum hours in West", measure=("c5", "sum"), filters=filters)
            self.assertEqual(response.hold_code, code)
            self.assertNotIn("West", response.message)

    def test_extra_aggregate_and_wrong_operation_are_distinct(self):
        extra = self.held(
            "Count claims by division",
            groups=["c3"],
            measures=[{"ref": "t1", "aggregate": "count"}, {"ref": "c3", "aggregate": "count"}],
        )
        self.assertEqual(extra.hold_code, "metric_extra")
        wrong = self.held("Sum hours", measure=("c5", "max"))
        self.assertEqual(wrong.hold_code, "metric_missing")
        grouping = self.held("Sum hours by division", measure=("c5", "sum"))
        self.assertEqual(grouping.hold_code, "grouping_missing")
