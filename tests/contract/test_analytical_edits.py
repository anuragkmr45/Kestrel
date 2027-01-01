"""E04 and E06. A typed field edit must preserve the rest of the accepted analysis."""

import unittest
from copy import deepcopy

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_interactive import plan
from tests.contract.test_obligations import candidate, prepare, validate


class DeltaTests(unittest.TestCase):
    def setUp(self):
        _, source, first = validate(
            "Minimum premium by division in AUD excluding category Flex",
            filters=[("c2", "eq", "AUD"), ("c4", "ne", "Flex")],
            groups=["c3"],
        )
        self.initial = {"state": source.checkpoint(first)}
        self.before = deepcopy(self.initial)

    def tearDown(self):
        self.assertEqual(self.initial, self.before)

    def change(self, text, edit="clear", filters=(), **kwargs):
        ctx, frag = prepare(text, prior=self.initial)
        delta = candidate(ctx, filters=filters, edit=edit, follow_up=True, measure=None, **kwargs)
        ctx, frag, p = validated_plan(delta, ctx, frag)
        self.assertEqual(p.dimensions, ["c3"])
        return set(compile_query(ctx, frag, p).query.args.values())

    def test_named_removal_is_scoped(self):
        for text in (
            "Remove just the category filter",
            "Clear the condition on tier",
            "श्रेणी का फ़िल्टर हटाओ",
        ):
            values = self.change(text)
            self.assertIn("AUD", values)
            self.assertNotIn("Flex", values)
        for text in (
            "Clear the division filter",
            "Drop unknown filters",
            "Remove all filters except tier",
            "Remove the filter",
            "Clear all filters and change to annual",
        ):
            with self.assertRaises(Clarify):
                self.change(text)
        with self.assertRaises(Clarify):
            self.change("Remove the category filter", groups=["c4"])

    def test_direction_and_old_value(self):
        for q in (
            "Change AUD to CHF",
            "Use CHF instead of AUD",
            "AUD की जगह CHF",
            "AUD ki jagah CHF",
            "Replace AUD with CHF",
        ):
            values = self.change(q, "replace", [("c2", "eq", "CHF")])
            self.assertTrue({"CHF", "Flex"} <= values)
            self.assertNotIn("AUD", values)
        for q in (
            "Change CHF to AUD",
            "Replace CHF with AUD",
            "AUD and CHF",
            "Do not change AUD to CHF",
            "Do not use CHF instead of AUD",
        ):
            with self.assertRaises(Clarify):
                self.change(q, "replace", [("c2", "eq", "CHF")])


class EntityEvidence(unittest.TestCase):
    def test_number_of_with_a_quantity_is_not_a_count_operator(self):
        for word, op in (("Minimum", "min"), ("Maximum", "max"), ("Mean", "avg")):
            text = f"{word} number of hours by division"
            validate(text, measure=("c5", op), groups=["c3"])
            for wrong in (("c5", "count"), ("c9", op), ("t1", "count")):
                with self.assertRaises(Clarify):
                    validate(text, measure=wrong, groups=["c3"])
        with self.assertRaises(Clarify):
            validate("Minimum number of agencies", measure=("t1", "count"))
        validate("Number of hours", measure=("c5", "count"))
        with self.assertRaises(Clarify):
            validate("Number of hours", measure=("c5", "avg"))

    def test_qualified_columns_cannot_be_replaced_by_a_similar_field(self):
        for name in ("care.claims.duration", "care.claims.unreleased", "other.claims.score"):
            ctx, frag = prepare(f"Count {name} and show the score")
            with self.assertRaises(Clarify):
                validated_plan(candidate(ctx, measure=("c9", "count")), ctx, frag)
        ctx, frag = prepare("Count care.claims.duration")
        validated_plan(candidate(ctx, measure=("c5", "count")), ctx, frag)

    def test_empty_currency_parameter_is_not_a_measurement_unit(self):
        ctx, frag = prepare("Minimum premium in AUD")
        raw = candidate(ctx, filters=[("c2", "eq", "AUD")])
        frag.parameters[raw.filters[0].value] = ""
        with self.assertRaises(Clarify):
            compile_query(*validated_plan(raw, ctx, frag))

    def test_bounded_multiword_candidates(self):
        for wording in (
            "Flint Piont",
            "Flunt Point",
            "‘the quary’",
            "Ｆｌｉｎｔ  Ｐｏｉｎｔ",
            "Flint_Point",
        ):
            with self.subTest(wording=wording):
                ctx, frag = prepare("Count claims for " + wording)
                p = candidate(ctx, filters=[("c7", "eq", "Flint Point")], measure=("t1", "count"))
                active = validated_plan(p, ctx, frag)
                query = compile_query(*active).query
                self.assertIn("A1", query.args.values())
                self.assertNotIn("A1", query.sql)

    def test_unmatched_quotes_and_nearby_alternatives(self):
        ctx, frag = prepare("Count claims for ‘unregistered person’")
        with self.assertRaises(Clarify):
            validated_plan(candidate(ctx, measure=("t1", "count")), ctx, frag)
        ctx, frag = prepare(
            "Count claims from ‘North Cape’",
            member=[{"name": "North Cane", "value": "N1"}, {"name": "North Case", "value": "N2"}],
        )
        self.assertTrue(frag.ambiguous)
        self.assertEqual(ctx.values, [])
        with self.assertRaises(Clarify):
            validated_plan(candidate(ctx, measure=("t1", "count")), ctx, frag)
        # The model cannot smuggle a guessed member using a value id omitted from
        # the ambiguous projection, and the application must not widen to all rows.
        forged = plan(
            source="t1",
            measures=[{"ref": "t1", "aggregate": "count"}],
            dimensions=[],
            links=[],
            edit="add",
            filters=[{"column": "c7", "op": "eq", "value": "v1"}],
            follow_up=False,
            chart="table",
        )
        with self.assertRaises(ValueError):
            forged.scoped(ctx)
