"""Each new slot and all unrelated prior restrictions must survive together."""

from copy import deepcopy
from unittest import TestCase

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_obligations import candidate, prepare, validate

HOURS = ("c5", "sum")
OLD = [("c2", "eq", "AUD"), ("c4", "ne", "Flex")]
EAST = [("c3", "eq", "East")]


class CompoundChanges(TestCase):
    def setUp(self):
        _, frag, first = validate(
            "Sum hours by division during 2031 in AUD excluding Flex",
            measure=HOURS,
            groups=["c3"],
            filters=OLD,
            date="c6",
            start="2031-01-01",
            end_exclusive="2032-01-01",
        )
        self.saved = {"state": frag.checkpoint(first), "rows": [["West", "20"], ["East", "10"]]}
        self.before = deepcopy(self.saved)

    def tearDown(self):
        self.assertEqual(self.saved, self.before)

    def turn(self, q, follow, groups, filters=(), *, measure=HOURS, **extra):
        ctx, frag = prepare(q, prior=self.saved)
        raw = candidate(ctx, groups=groups, filters=filters, measure=measure, follow_up=follow, **extra)
        before = raw.model_dump()
        updated, frag, p = validated_plan(raw, ctx, frag)
        compiled = compile_query(updated, frag, p).query
        self.assertEqual(before, raw.model_dump())
        self.assertEqual(p.measures, ctx.state.measures)
        self.assertEqual(
            {(f.column, f.op, updated.refs()[f.value].label) for f in p.filters},
            set(OLD + list(filters)),
        )
        self.assertEqual(p.start, extra.get("start", "2031-01-01"))
        self.assertEqual(p.end_exclusive, extra.get("end_exclusive", "2032-01-01"))
        self.assertEqual(p.date, "c6")
        self.assertIn("Flex", compiled.args.values())
        self.assertNotIn("Flex", compiled.sql)
        return p

    def test_replace_grouping_and_select_one_member(self):
        for follow in (True, False):
            for q in (
                "Regroup by agency and keep only East",
                "Only East and group by agency",
                "Show the result by agency for East",
                "Only East. Break it down by agency.",
                "हर agency के अनुसार सिर्फ East",
                "har agency ke hisaab se sirf East",
            ):
                with self.subTest(q=q, follow=follow):
                    self.assertEqual(self.turn(q, follow, ["c7"], EAST).dimensions, ["c7"])
                    for groups in ([], ["c3"], ["c3", "c7"]):
                        with self.assertRaises(Clarify):
                            self.turn(q, follow, groups, EAST)
                    for wrong in ([], [("c3", "ne", "East")]):
                        with self.assertRaises(Clarify):
                            self.turn(q, follow, ["c7"], wrong)
                    with self.assertRaises(Clarify):
                        self.turn(q, follow, ["c7"], EAST, measure=("c5", "avg"))

    def test_additive_breakdown_must_preserve_the_old_dimension(self):
        for q in (
            "Group by agency as well",
            "Group by agency too",
            "Keep department and group by agency",
            "Retain department and add agency",
            "By division and agency",
        ):
            for follow in (True, False):
                with self.subTest(q=q, follow=follow):
                    self.assertEqual(self.turn(q, follow, ["c3", "c7"]).dimensions, ["c3", "c7"])
                    for wrong in (["c3"], ["c7"]):
                        with self.assertRaises(Clarify):
                            self.turn(q, follow, wrong)

    def test_explicit_new_period_and_exclusion(self):
        west = [("c3", "ne", "West")]
        q = "Exclude West and change the year to 2043"
        for follow in (True, False):
            new = {"date": "c6", "start": "2043-01-01", "end_exclusive": "2044-01-01"}
            self.assertEqual(self.turn(q, follow, [], west, **new).dimensions, ["c3"])
            for wrong in ([], [("c3", "eq", "West")]):
                with self.assertRaises(Clarify):
                    self.turn(q, follow, [], wrong, **new)
            with self.assertRaises(Clarify):
                self.turn(q, follow, [], west)

    def test_comparison_requires_an_anchor_and_new_condition(self):
        for follow in (True, False):
            for q in (
                "पिछले साल से प्रतिशत बदलाव दिखाओ।",
                "pichhle saal se tulna karo",
                "Compare those totals with last year",
                "Compare with the previous year by agency, only East",
            ):
                with self.subTest(q=q, follow=follow):
                    groups, filters = (["c7"], EAST) if "East" in q else (["c3"], [])
                    plan = self.turn(q, follow, groups, filters, comparison="prior_year")
                    self.assertEqual(plan.comparison, "prior_year")
                    with self.assertRaises(Clarify):
                        self.turn(q, follow, groups, filters)

    def test_incomplete_period_edit_cannot_echo_the_previous_window(self):
        for text, groups, filters in (
            ("Exclude West and change the year", ["c3"], [("c3", "ne", "West")]),
            ("Group by agency and change the period", ["c7"], []),
            ("Now change to January", ["c3"], []),
        ):
            with self.subTest(text=text), self.assertRaises(Clarify):
                self.turn(text, True, groups, filters)

    def test_restatement_cannot_drop_scope_or_add_a_second_group(self):
        q = "Now sum hours by agency"
        self.assertEqual(self.turn(q, True, ["c7"]).dimensions, ["c7"])
        with self.assertRaises(Clarify):
            self.turn(q, False, ["c7"])
        with self.assertRaises(Clarify):
            self.turn(q, True, ["c3", "c7"])
