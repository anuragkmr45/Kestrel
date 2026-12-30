"""A named retained grouping is a constraint on a selection, never another predicate."""

from copy import deepcopy
from unittest import TestCase

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_displayed_operands import accepted, edit
from tests.contract.test_obligations import candidate, prepare, validate


class KeepGrouping(TestCase):
    def setUp(self):
        self.saved = accepted(registered=True)
        self.before = deepcopy(self.saved)

    def tearDown(self):
        self.assertEqual(self.saved, self.before)

    def select(self, text, **kw):
        args = {"registered": True, "filters": [("c3", "eq", "East")], **kw}
        return edit(text, self.saved, **args)

    def test_postfixed_qualifier_does_not_replace_an_existing_group(self):
        for q in (
            "Keep only the East division and retain the partner grouping",
            "Only East department, keeping the same breakdown",
            "Limit to East while preserving the agency split",
            "Keep the same grouping and include East",
            "Retain the breakdown by partner, show East only",
            "For division East with the same grouping",
            "Narrow to East and keep it grouped by partner",
        ):
            for follow in (True, False):
                with self.subTest(text=q, follow=follow):
                    p, query = self.select(q, follow_up=follow)
                    self.assertEqual([(m.ref, m.aggregate) for m in p.measures], [("c9", "avg")])
                    self.assertEqual(p.dimensions, ["c7"])
                    self.assertEqual(len(p.filters), 3)
                    self.assertIn('AVG(t1."score")', query.sql)
                    self.assertTrue({"CHF", "Flex", "East"} <= set(query.args.values()))
                    self.assertNotIn("East", query.sql)

    def test_preservation_is_checked_before_inheriting(self):
        q = "Keep only the East division and retain the partner grouping"
        for proposal in [
            {"filters": []},
            {"filters": [("c3", "ne", "East")]},
            {"groups": ["c3"]},
            {"groups": ["c3", "c7"]},
            {"measure": ("c9", "max")},
            {"rank": "top", "limit": 1},
            {"filters": [("c3", "eq", "East"), ("c2", "eq", "CHF")], "edit": "replace"},
            {"start": "2032-01-01", "end_exclusive": "2033-01-01", "date": "c6"},
        ]:
            with self.subTest(proposal=proposal), self.assertRaises(Clarify):
                self.select(q, follow_up=True, **proposal)
        for bad in (
            "Only East and retain the unknown grouping",
            "Only East and preserve the tier grouping",
            "For East and keep it grouped by department",
            "Only East or keep the same grouping",
            "Keep East but not the current grouping",
            "Keep East and retain the grouping by partner and unknown",
            "Keep East division and Meridian while retaining the same grouping",
            "Keep East for Northmill and retain the partner grouping",
            "Keep East category and retain the same grouping",
            "Keep East division and preserve the partner grouping but also remove Flex",
        ):
            with self.subTest(text=bad), self.assertRaises(Clarify):
                self.select(bad, follow_up=True)

    def test_exclusion_keeps_each_group_period_and_rank(self):
        _, f, prior = validate(
            "Top 2 divisions by maximum duration in 2025",
            groups=["c3"],
            measure=("c5", "max"),
            rank="top",
            limit=2,
            date="c6",
            start="2025-01-01",
            end_exclusive="2026-01-01",
        )
        saved = {"state": f.checkpoint(prior)}
        ctx, frag = prepare("Exclude Flex while retaining the division grouping", prior=saved)
        proposed = candidate(ctx, measure=("c5", "max"), filters=[("c4", "ne", "Flex")])
        result = validated_plan(proposed, ctx, frag)
        final = result[2]
        self.assertEqual(
            (final.rank, final.limit, final.start, final.end_exclusive),
            ("top", 2, "2025-01-01", "2026-01-01"),
        )
        self.assertEqual(final.dimensions, ["c3"])
        self.assertIn("Flex", compile_query(*result).query.args.values())

    def test_verify_every_field_qualifier_even_without_a_retention_clause(self):
        for wording in (
            "Keep East category",
            'Just "East" tier',
            "Only division East category",
            "Include tier East division",
            "Retain the partner grouping, only East tier",
        ):
            with self.subTest(text=wording), self.assertRaises(Clarify):
                self.select(wording, follow_up=True)
        for q in ('Keep division "East"', 'Only "East" department'):
            with self.subTest(text=q):
                plan, _ = self.select(q, follow_up=True)
                self.assertEqual([f.column for f in plan.filters], ["c2", "c4", "c3"])

    def test_multi_field_group_cannot_be_shortened(self):
        _, frag, base = validate(
            "Average duration by division and category", groups=["c3", "c4"], measure=("c5", "avg")
        )
        state = {"state": frag.checkpoint(base)}
        ctx, frag = prepare("Only Kirkby and retain the same grouping", prior=state)
        for groups in (["c3"], ["c4"], ["c4", "c3"]):
            with self.subTest(groups=groups), self.assertRaises(Clarify):
                proposed = candidate(
                    ctx,
                    measure=("c5", "avg"),
                    filters=[("c7", "eq", "Kirkby")],
                    groups=groups,
                    follow_up=True,
                )
                validated_plan(proposed, ctx, frag)
        proposed = candidate(
            ctx, measure=("c5", "avg"), filters=[("c7", "eq", "Kirkby")], groups=[], follow_up=True
        )
        self.assertEqual(validated_plan(proposed, ctx, frag)[2].dimensions, ["c3", "c4"])
