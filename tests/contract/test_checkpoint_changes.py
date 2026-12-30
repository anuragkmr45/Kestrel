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

    def test_offsets_are_relative_to_previous_verified_range(self):
        for words, a, b in (
            ("Move the window one year forward", "2032-01-01", "2033-01-01"),
            ("Two years later", "2033-01-01", "2034-01-01"),
            ("A year earlier", "2030-01-01", "2031-01-01"),
            ("Shift it forward by two quarters", "2031-07-01", "2032-07-01"),
            ("3 months back", "2030-10-01", "2031-10-01"),
            ("Go back one week", "2030-12-25", "2031-12-25"),
            ("Advance by a month", "2031-02-01", "2032-02-01"),
            ("Move it 2 days ahead", "2031-01-03", "2032-01-03"),
            ("दो साल बाद", "2033-01-01", "2034-01-01"),
            ("Ek saal pehle", "2030-01-01", "2031-01-01"),
        ):
            with self.subTest(words=words):
                opts = {"start": a, "end_exclusive": b, "date": "c6"}
                for follow in (False, True):
                    p, filters, _ = self.change(words, follow_up=follow, **opts)
                    self.assertEqual((p.start, p.end_exclusive), (a, b))
                    self.assertEqual(p.dimensions, ["c3"])
                    self.assertEqual(filters, {("c2", "eq", "AUD"), ("c4", "ne", "Flex")})
                for bad in (
                    {"start": "2031-01-01", "end_exclusive": "2032-01-01"},
                    {"end_exclusive": b[:-2] + "02" if b[-2:] != "02" else b[:-2] + "04"},
                    {"groups": ["c2"]},
                    {"measure": ("c5", "max")},
                    {"order": "desc"},
                ):
                    with self.assertRaises(Clarify):
                        self.change(words, follow_up=True, **{**opts, **bad})
        for text in ("Two years later", "A year earlier"):
            with self.assertRaises(Clarify):
                self.change(
                    text, follow_up=True, date="c6", start="2032-01-01", end_exclusive="2033-01-01"
                )
            with self.assertRaises(Clarify):
                self.change(text, follow_up=True)
        _, _, unanchored = self.change("All available dates", follow_up=True, measure=None)
        with self.assertRaises(Clarify):
            self.change(
                "Two months later",
                saved=unanchored,
                follow_up=True,
                date="c6",
                start="2032-03-01",
                end_exclusive="2032-04-01",
            )
        for text in (
            "One year earlier and 3 months later",
            "Move two years",
            "Zero years later",
            "Two years ago",
            "A year later than 2028",
            "A year later from now",
            "One year forward or one year back",
        ):
            with self.subTest(text=text), self.assertRaises(Clarify):
                self.change(
                    text, follow_up=True, date="c6", start="2031-01-01", end_exclusive="2032-01-01"
                )

    def test_shift_from_selected_month_and_across_leap_day(self):
        _, _, february = self.change(
            "Use February 2032",
            follow_up=True,
            date="c6",
            start="2032-02-01",
            end_exclusive="2032-03-01",
        )
        p, _, _ = self.change(
            "One month later",
            saved=february,
            follow_up=True,
            measure=None,
            start="2032-03-01",
            end_exclusive="2032-04-01",
        )
        self.assertEqual(p.start, "2032-03-01")
        _, _, leap = self.change(
            "On 2032-02-29", date="c6", follow_up=True, start="2032-02-29", end_exclusive="2032-03-01"
        )
        with self.assertRaises(Clarify):
            self.change(
                "One year later",
                saved=leap,
                follow_up=True,
                start="2033-02-28",
                end_exclusive="2033-03-01",
            )

    def test_ordinal_is_neither_the_leader_nor_a_count(self):
        for text in (
            "Which division was second highest by duration?",
            "Which division was 2nd highest by duration?",
            "Which division was third-best by duration?",
            "Which division ranked 2 by duration?",
            "What is the runner-up division by duration?",
            "Show division #2 by duration",
            "कौन सा विभाग दूसरे स्थान पर था?",
            "Kaun sa department dusra tha?",
        ):
            for rank, count in (("none", 0), ("top", 1), ("top", 2), ("top", 3)):
                with self.subTest(text=text, rank=rank, count=count), self.assertRaises(Clarify):
                    self.change(text, follow_up=True, rank=rank, limit=count)
        ranked, _, _ = self.change(
            "The two highest divisions by total duration", follow_up=True, rank="top", limit=2
        )
        self.assertEqual(ranked.limit, 2)
        p, _, _ = self.change(
            "For the second quarter of 2032",
            follow_up=True,
            date="c6",
            start="2032-04-01",
            end_exclusive="2032-07-01",
        )
        self.assertEqual(p.start, "2032-04-01")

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
