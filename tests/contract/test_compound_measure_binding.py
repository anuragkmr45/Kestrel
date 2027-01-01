"""A confirmed single measure can change alongside an independently bound predicate."""

from copy import deepcopy
from unittest import TestCase

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_obligations import candidate, prepare, validate


class CompoundMeasureBinding(TestCase):
    def setUp(self):
        _, fragment, prior = validate(
            "Minimum premium by division in AUD excluding Flex for 2033",
            groups=["c3"],
            measure=("c1", "min"),
            filters=[("c2", "eq", "AUD"), ("c4", "ne", "Flex")],
            date="c6",
            start="2033-01-01",
            end_exclusive="2034-01-01",
        )
        self.saved = {"state": fragment.checkpoint(prior)}
        self.original = deepcopy(self.saved)

    def tearDown(self):
        self.assertEqual(self.saved, self.original)

    def resolve(self, wording, **changes):
        ctx, fragment = prepare(wording, prior=self.saved)
        raw = candidate(
            ctx,
            **{
                "groups": ["c3"],
                "measure": ("c1", "max"),
                "filters": [("c3", "eq", "West")],
                "follow_up": True,
                **changes,
            },
        )
        before = raw.model_dump()
        actual, bound, plan = validated_plan(raw, ctx, fragment)
        self.assertEqual(raw.model_dump(), before)
        return plan, compile_query(actual, bound, plan).query

    def test_one_bound_operation_and_selection_in_either_order(self):
        for text in (
            "Only West and use the maximum",
            "Use the maximum and only West",
            "Only West and use maximum premium",
            "Use maximum premium and only West",
        ):
            with self.subTest(text=text):
                plan, sql = self.resolve(text)
                self.assertEqual([(m.ref, m.aggregate) for m in plan.measures], [("c1", "max")])
                self.assertEqual(plan.dimensions, ["c3"])
                self.assertEqual((plan.start, plan.end_exclusive), ("2033-01-01", "2034-01-01"))
                self.assertEqual(len(plan.filters), 3)
                self.assertTrue({"AUD", "Flex", "West"} <= set(sql.args.values()))
                self.assertIn('MAX(t1."premium")', sql.sql)
                for mutation in (
                    {"measure": ("c1", "avg")},
                    {"measure": ("c9", "max")},
                    {"filters": [("c3", "ne", "West")]},
                    {"groups": ["c4"]},
                    {"measures": [{"ref": "c1", "aggregate": "max"}, {"ref": "c9", "aggregate": "max"}]},
                ):
                    with self.subTest(mutation=mutation), self.assertRaises(Clarify):
                        self.resolve(text, **mutation)

    def test_other_subjects_or_changes_are_not_masked_out(self):
        for text in (
            "Only West and use the maximum undisclosed_value",
            "Only West and use the maximum and minimum",
            "Only West and use the maximum and remove the year filter",
            "Only West and use the maximum and show every tier",
            "Only West and use the maximum and guess missing values",
        ):
            with self.subTest(text=text), self.assertRaises(Clarify):
                self.resolve(text)
