"""Terse changes must survive a checkpoint without silently changing another slot."""

import unittest
from copy import deepcopy

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_obligations import candidate, prepare, validate


class InitialRequest(unittest.TestCase):
    def compile(self, text, **updates):
        ctx, frag = prepare(text)
        raw = candidate(ctx, **{"measure": ("c5", "sum"), "groups": ["c3"], **updates})
        return compile_query(*validated_plan(raw, ctx, frag)).query

    def test_filter_bound_independent_of_requested_rank(self):
        for phrase, op, inverse, value in (
            ("at least", "ge", "le", "13"),
            ("at most", "le", "ge", "17"),
        ):
            tail = f" with score {phrase} {value}"
            for q, count in (
                ("Top four divisions by sum of duration", 4),
                ("The four highest divisions by sum of duration", 4),
                ("Sum duration by division", 0),
            ):
                with self.subTest(q=q, tail=tail):
                    correct = {"filters": [("c9", op, value)]}
                    if count:
                        correct.update(rank="top", limit=count, order="desc")
                    sql = self.compile(q + tail, **correct)
                    self.assertIn(int(value), sql.args.values())
                    if count:
                        self.assertEqual(sql.row_cap, count)
                    for wrong in (
                        {"filters": []},
                        {"filters": [("c9", inverse, value)]},
                        {"rank": "top", "limit": int(value)},
                        {"rank": "bottom", "limit": 4, "order": "asc"},
                    ):
                        with self.assertRaises(Clarify):
                            self.compile(q + tail, **{**correct, **wrong})

    def test_missing_and_new_group_targets_are_not_scalar_requests(self):
        self.compile("Sum duration by care.claims.division")
        for name in ("score", "branch address", "other.claims.division", "care.claims.tier"):
            for groups in ([], ["c3"]):
                with self.subTest(name=name, groups=groups), self.assertRaises(Clarify):
                    self.compile(f"Sum duration by {name}", groups=groups)


class CheckpointChanges(unittest.TestCase):
    def setUp(self):
        _, frag, initial = validate(
            "Sum duration by division in AUD excluding Flex for 2031",
            groups=["c3"],
            filters=[("c2", "eq", "AUD"), ("c4", "ne", "Flex")],
            measure=("c5", "sum"),
            start="2031-01-01",
            end_exclusive="2032-01-01",
            date="c6",
        )
        self.state = {"state": frag.checkpoint(initial), "rows": [["East", "32"], ["West", "14"]]}
        self.original = deepcopy(self.state)

    def tearDown(self):
        self.assertEqual(self.state, self.original)

    def change(self, text, *, saved=None, **kwargs):
        ctx, frag = prepare(text, prior=saved or self.state)
        proposal = candidate(ctx, **{"measure": ("c5", "sum"), **kwargs})
        original = proposal.model_dump()
        active, frag, p = validated_plan(proposal, ctx, frag)
        self.assertEqual(original, proposal.model_dump())
        compile_query(active, frag, p)
        saved = {"state": frag.checkpoint(p)}
        return p, {(f.column, f.op, active.refs()[f.value].label) for f in p.filters}, saved

    def test_period_only_never_drops_other_slots(self):
        for prompt in (
            "And in 2043?",
            "What about 2043?",
            "Change the year to 2043",
            "अब २०४३ में",
            "ab 2043 mein",
        ):
            for follow in (True, False):
                with self.subTest(prompt=prompt, follow=follow):
                    patch = {
                        "follow_up": follow,
                        "start": "2043-01-01",
                        "end_exclusive": "2044-01-01",
                        "date": "c6",
                    }
                    p, f, _ = self.change(prompt, **patch)
                    self.assertEqual(p.dimensions, ["c3"])
                    self.assertEqual(f, {("c2", "eq", "AUD"), ("c4", "ne", "Flex")})
                    for error in (
                        {"measure": ("c9", "sum")},
                        {"groups": ["c7"]},
                        {"start": "2043-03-01"},
                        {"rank": "top", "limit": 1},
                        {"comparison": "prior_year"},
                    ):
                        with self.assertRaises(Clarify):
                            self.change(prompt, **{**patch, **error})
        with self.assertRaises(Clarify):
            self.change("What about 2043?", follow_up=True)

    def test_regroup_inherit_filter_and_reaggregate(self):
        for text in (
            "Break those down by agency instead",
            "Group by partners",
            "By agency instead of division",
            "Group by agency for AUD",
        ):
            with self.subTest(text=text):
                p, f, new = self.change(text, groups=["c7"])
                self.assertEqual(p.dimensions, ["c7"])
                self.assertEqual(p.start, "2031-01-01")
                self.assertEqual(len(f), 2)
                for wrong in (["c3", "c7"], ["c4"], [], ["c3"]):
                    with self.assertRaises(Clarify):
                        self.change(text, groups=wrong)
                p, f, updated = self.change("Use the mean instead", saved=new, measure=("c5", "avg"))
                self.assertEqual(p.measures[0].aggregate, "avg")
                self.assertEqual(p.dimensions, ["c7"])
                self.assertEqual(len(f), 2)
                p, f, _ = self.change(
                    "What about last year?",
                    saved=updated,
                    follow_up=True,
                    measure=None,
                    start="2031-01-01",
                    end_exclusive="2032-01-01",
                )
                self.assertEqual(p.measures[0].aggregate, "avg")
                self.assertEqual(len(f), 2)
        for wrong in (("c9", "avg"), ("c5", "sum"), None):
            with self.assertRaises(Clarify):
                self.change("Use the mean instead", measure=wrong, follow_up=True)

    def test_numeric_top_and_accidental_other_changes(self):
        p, f, top = self.change("Just show the top two", rank="top", limit=2, order="desc")
        self.assertEqual(p.dimensions, ["c3"])
        self.assertEqual(p.limit, 2)
        self.assertEqual(len(f), 2)
        p, f, _ = self.change(
            "And in 2045?",
            saved=top,
            follow_up=True,
            measure=None,
            start="2045-01-01",
            end_exclusive="2046-01-01",
        )
        self.assertEqual((p.rank, p.limit, p.order), ("top", 2, "desc"))
        self.assertEqual(len(f), 2)
        with self.assertRaises(Clarify):
            self.change("Just show the top two", rank="bottom", limit=2)

    def test_independent_date_and_named_filter_clear(self):
        p, filters, _ = self.change(
            "Remove the tier filter and show all tiers for 2046",
            follow_up=True,
            edit="clear",
            groups=["c3"],
            start="2046-01-01",
            end_exclusive="2047-01-01",
        )
        self.assertEqual(filters, {("c2", "eq", "AUD")})
        self.assertEqual(p.start, "2046-01-01")
        for text in (
            "Clear the tier filter for 2040",
            "Remove unknown filters for 2046",
            "Remove the tier filter and change the metric for 2046",
        ):
            with self.assertRaises(Clarify):
                self.change(
                    text, follow_up=True, edit="clear", start="2046-01-01", end_exclusive="2047-01-01"
                )
        p, filters, _ = self.change("Across all available dates", follow_up=True, measure=None)
        self.assertEqual(p.start, "")
        self.assertEqual(len(filters), 2)
        with self.assertRaises(Clarify):
            self.change("Use all years", start="2031-01-01", end_exclusive="2032-01-01")

    def test_replace_value_and_retain_unrelated_exclusions(self):
        p, filters, _ = self.change("Now switch to CHF", edit="replace", filters=[("c2", "eq", "CHF")])
        self.assertEqual({("c2", "eq", "CHF"), ("c4", "ne", "Flex")}, filters)
        self.assertEqual(p.dimensions, ["c3"])
        for bad in ([("c3", "eq", "West")], [("c2", "ne", "CHF")]):
            with self.assertRaises(Clarify):
                self.change("Now switch to " + bad[0][2], edit="replace", filters=bad)
        with self.assertRaises(Clarify):
            self.change("Only West", measure=("c9", "sum"), filters=[("c3", "eq", "West")])

    def test_explicit_comparison_reuses_prior_bindings(self):
        p, filters, _ = self.change(
            "Compare 2031 with 2032 by department",
            groups=["c3"],
            comparison="prior_year",
            start="2032-01-01",
            end_exclusive="2033-01-01",
        )
        self.assertEqual((p.start, p.comparison), ("2032-01-01", "prior_year"))
        self.assertEqual(len(filters), 2)
        with self.assertRaises(Clarify):
            self.change(
                "Compare 2031 with 2032 by department",
                groups=["c3"],
                start="2032-01-01",
                end_exclusive="2033-01-01",
            )
