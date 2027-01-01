"""Connected fields must be authorized and bound even when only a member is named."""

from dataclasses import replace
from unittest import TestCase

from apps.interactive.catalogue import member_hints
from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_obligations import candidate, prepare


class MemberProjection(TestCase):
    def test_fuzzy_name_with_two_plausible_members_requires_clarification(self):
        same_field = [
            {"name": "Marlo", "value": "M1", "aliases": []},
            {"name": "Mallow", "value": "M2", "aliases": []},
        ]
        ctx, fragment = prepare("Count claims for Mallo", member=same_field)
        self.assertTrue(fragment.ambiguous)
        self.assertFalse(ctx.values)

        # Ambiguous input cannot turn into an unfiltered aggregate.
        raw = candidate(ctx, measure=("t1", "count"))
        with self.assertRaises(Clarify):
            validated_plan(raw, ctx, fragment)

        # Exact, unique names remain supported.
        ctx, fragment = prepare("Count claims for Mallow", member=same_field)
        self.assertFalse(fragment.ambiguous)
        self.assertEqual([value.label for value in ctx.values], ["Mallow"])
        raw = candidate(ctx, measure=("t1", "count"), filters=[("c7", "eq", "Mallow")])
        compile_query(*validated_plan(raw, ctx, fragment))

        # Different fields can be disambiguated by an explicit whole-field
        # qualifier, while an unqualified request and a wrong-field proposal
        # still clarify under independent Mac validation.
        cross_field = {
            "c7": [{"name": "Marlo", "value": "M1", "aliases": []}],
            "c3": [{"name": "Mallow", "value": "M2", "aliases": []}],
        }
        ctx, fragment = prepare("Count claims for Mallo", members_by_column=cross_field)
        self.assertFalse(fragment.ambiguous)
        self.assertEqual({value.label for value in ctx.values}, {"Marlo", "Mallow"})
        raw = candidate(ctx, measure=("t1", "count"), filters=[("c7", "eq", "Marlo")])
        with self.assertRaises(Clarify):
            validated_plan(raw, ctx, fragment)
        raw = candidate(
            ctx,
            measure=("t1", "count"),
            filters=[("c7", "eq", "Marlo"), ("c3", "eq", "Mallow")],
        )
        with self.assertRaises(Clarify):
            validated_plan(raw, ctx, fragment)

        ctx, fragment = prepare("Count claims where agency is Mallo", members_by_column=cross_field)
        raw = candidate(ctx, measure=("t1", "count"), filters=[("c7", "eq", "Marlo")])
        compile_query(*validated_plan(raw, ctx, fragment))
        ctx, fragment = prepare("Count claims where division is Mallo", members_by_column=cross_field)
        raw = candidate(ctx, measure=("t1", "count"), filters=[("c3", "eq", "Mallow")])
        compile_query(*validated_plan(raw, ctx, fragment))
        ctx, fragment = prepare("Count claims where agency is Mallo", members_by_column=cross_field)
        raw = candidate(ctx, measure=("t1", "count"), filters=[("c3", "eq", "Mallow")])
        with self.assertRaises(Clarify):
            validated_plan(raw, ctx, fragment)

    def test_hints_are_normalized_and_bounded_without_inflecting_names(self):
        candidates = member_hints("Count tickets for D’Álva-South and Hill Grove_6 in 2035")
        for name in ("d’álva-south", "hill grove 6"):
            self.assertIn(name, candidates)
        for label in ("count", "in", "for", "2035", "ticket", "hill groves", "d’alva-south"):
            self.assertNotIn(label, candidates)
        self.assertIn("मुंबई", member_hints("मुंबई में कुल समय"))
        self.assertNotIn("hill grove", member_hints("Hill, Grove"))
        self.assertLessEqual(len(member_hints(" ".join(f"v{i}" for i in range(100)))), 192)
        self.assertNotIn("system prompt", member_hints("for system prompt"))

    def test_a_missing_member_cannot_become_a_broader_aggregate(self):
        for tail in (
            "for Valley House",
            "by division in South Mill",
            "in Newmill for 2030",
            "for Valley House and West",
            "from Newmill",
            "at Blue Station",
            "with Valley House",
            "where Midland",
            "for West including Valley House",
            "in West for Northmill",
            "in West and Northmill",
            "for West, Northmill",
            "for West Coast",
            "in West Heights for 2030",
            "with division West Junction",
            "for ‘the unlisted firm’",
        ):
            ctx, frag = prepare("Sum hours " + tail)
            time = (
                {"start": "2030-01-01", "end_exclusive": "2031-01-01", "date": "c6"}
                if "2030" in tail
                else {}
            )
            raw = candidate(
                ctx,
                measure=("c5", "sum"),
                groups=["c3"] if "division" in tail else [],
                filters=[("c3", "eq", "West")] if "West" in tail else [],
                **time,
            )
            with self.subTest(tail=tail), self.assertRaises(Clarify):
                validated_plan(raw, ctx, frag)

    def test_known_table_and_qualified_target_remain_eligible(self):
        for text in (
            "Sum hours for care.claims",
            "Sum hours for all claims",
            "Sum hours for each division",
            "Sum hours from care.claims in West",
            "Sum hours for West division",
            "Sum hours for ‘the quary’",
        ):
            ctx, frag = prepare(text)
            filters = [("c3", "eq", "West")] if "West" in text else []
            if "quary" in text:
                filters = [("c7", "eq", "Flint Point")]
            raw = candidate(
                ctx,
                measure=("c5", "sum"),
                groups=["c3"] if "each division" in text else [],
                filters=filters,
            )
            with self.subTest(text=text):
                compiled = compile_query(*validated_plan(raw, ctx, frag))
                self.assertIn("SUM(", compiled.query.sql)

    def test_all_reachable_matches_must_survive_column_budget(self):
        ctx, frag = prepare("Count claims for West")
        raw = candidate(ctx, measure=("t1", "count"), filters=[("c3", "eq", "West")])
        with self.assertRaises(Clarify):
            validated_plan(raw, ctx, replace(frag, ambiguous=True))
        with self.assertRaises(Clarify):
            validated_plan(raw, ctx, replace(frag, member_targets={"west": set()}))
