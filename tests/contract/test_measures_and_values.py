"""Independent measure, interval, value and rejection controls for dynamic plans."""

import unittest
from copy import deepcopy

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from apps.interactive.wire import Metric
from tests.contract.test_obligations import candidate, prepare, validate


def check_many(question, *pairs, groups=(), conditions=()):
    ctx, frag = prepare(question)
    raw = candidate(
        ctx, groups=groups, filters=conditions, measures=[{"ref": r, "aggregate": op} for r, op in pairs]
    )
    return compile_query(*validated_plan(raw, ctx, frag)).query


def certified(question, pair, *, conditional=True):
    ctx, frag = prepare(question)
    source = Metric(
        id="m1",
        table="t1",
        name="covered_hours",
        definition="Sum of duration on eligible claims",
        dimensions=["c3"],
        date="c6",
        unit="",
    )
    ctx = type(ctx).model_validate({**ctx.model_dump(), "metrics": [source]})
    frag.keys["m1"] = ["m", 1, "covered_hours", 2]
    frag.metrics["m1"] = {
        "operation": "sum",
        "description": source.definition,
        "field": "duration",
        "grain": "claim",
        "requires": ["duration", "opened", "division"],
        "calendar": "gregorian",
        "unit": "",
        "timezone": "UTC",
        "aliases": ["covered time"],
        "where": {"division": "East"} if conditional else {},
    }
    proposal = candidate(ctx, measure=pair)
    return compile_query(*validated_plan(proposal, ctx, frag)).query


class MeasureAndValueTests(unittest.TestCase):
    def test_distinct_operations_must_stay_on_their_own_subject(self):
        valid = (("c5", "sum"), ("c9", "avg"))
        for wording in (
            "Sum of hours and mean score",
            "Sum duration and the average score",
            "कुल घंटे और औसत score",
            "kul hours aur ausat score",
            "Duration sum and score average",
        ):
            with self.subTest(wording=wording):
                q = check_many(wording, *valid)
                self.assertIn('SUM((t1."duration")', q.sql)
                self.assertIn('AVG(t1."score")', q.sql)
                for wrong in (
                    valid[:1],
                    valid[1:],
                    (("c5", "avg"), ("c9", "sum")),
                    (("c5", "avg"), ("c5", "sum")),
                    (*valid, ("t1", "count")),
                ):
                    with self.assertRaises(Clarify):
                        check_many(wording, *wrong)

    def test_multiple_aggregates_one_field_and_shared_operation(self):
        for text, requested in [
            ("Sum and maximum score", (("c9", "sum"), ("c9", "max"))),
            ("Sum duration and score", (("c5", "sum"), ("c9", "sum"))),
            ("Count claims and average duration", (("t1", "count"), ("c5", "avg"))),
            ("Count distinct agencies and sum hours", (("c7", "count_distinct"), ("c5", "sum"))),
            (
                "Mean score, minimum duration and count claims",
                (("c9", "avg"), ("c5", "min"), ("t1", "count")),
            ),
        ]:
            with self.subTest(text=text):
                check_many(text + " by department", *requested, groups=["c3"])
                with self.assertRaises(Clarify):
                    check_many(text + " by department", *requested[:-1], groups=["c3"])

    def test_group_label_does_not_authorize_an_unbound_second_count(self):
        pairs = (("c7", "count"), ("c3", "count"))
        with self.assertRaises(Clarify):
            check_many("Count registered agencies by division", *pairs, groups=["c3"])
        # An explicit shared operation on two named subjects remains valid.
        check_many("Count agencies and divisions by division", *pairs, groups=["c3"])
        _, frag, prior = self._count_pair()
        ctx, current = prepare("Only East", prior={"state": frag.checkpoint(prior)})
        edit = candidate(ctx, filters=[("c3", "eq", "East")], measure=None, follow_up=True)
        self.assertEqual(validated_plan(edit, ctx, current)[2].measures, prior.measures)

    def _count_pair(self):
        ctx, frag = prepare("Count agencies and divisions by division")
        return validated_plan(
            candidate(
                ctx,
                groups=["c3"],
                measures=[{"ref": key, "aggregate": "count"} for key in ("c7", "c3")],
            ),
            ctx,
            frag,
        )

    def test_certified_and_direct_measure_are_not_interchangeable(self):
        for term in ("Covered hours", "Sum of covered time"):
            with self.subTest(term=term):
                out = certified(term, ("m1", "metric"))
                self.assertIn("East", out.args.values())
                with self.assertRaises(Clarify):
                    certified(term, ("c5", "sum"))
        with self.assertRaises(Clarify):
            certified("Sum of duration", ("m1", "metric"))
        with self.assertRaises(Clarify):
            certified("Mean covered hours", ("m1", "metric"))
        equivalent = certified("Sum duration", ("m1", "metric"), conditional=False)
        self.assertNotIn("East", equivalent.args.values())

    def test_unresolved_value_does_not_turn_into_unfiltered_data(self):
        for phrase in (
            "from agency Unlisted",
            "where agency is Unlisted",
            "where agency != Unlisted",
            "excluding Unlisted",
            "without partner Outer",
            "excluding partner Unlisted",
            "with division Unpublished",
            "with agency = UnrecordedName",
            "for tier NeverSeen",
            "from agency is Neworg",
        ):
            with self.subTest(phrase=phrase), self.assertRaises(Clarify):
                validate("Count claims " + phrase, measure=("t1", "count"))
        for phrase in ("excluding West and Unlisted", "excluding division West and Unlisted"):
            with self.subTest(phrase=phrase), self.assertRaises(Clarify):
                validate(
                    "Count claims " + phrase, measure=("t1", "count"), filters=[("c3", "ne", "West")]
                )
        with self.assertRaises(Clarify):
            validate("Minimum fee in XYZ by currency", groups=["c2"])
        for prefix in ("where agency is", "from agency", "for partner"):
            validate(
                "Count claims " + prefix + " Flint Point",
                measure=("t1", "count"),
                filters=[("c7", "eq", "Flint Point")],
            )

    def test_compound_range_and_exclusions_are_bound_individually(self):
        expected = [("c5", "ge", "9"), ("c5", "le", "18"), ("c9", "gt", "7"), ("c3", "ne", "West")]
        for phrase in ("between 9 and 18", "from 9 to 18", "from 9 through 18"):
            text = f"Count claims with duration {phrase} and score over 7 excluding West"
            with self.subTest(phrase=phrase):
                check_many(text, ("t1", "count"), conditions=expected)
                for i in range(len(expected)):
                    with self.assertRaises(Clarify):
                        check_many(text, ("t1", "count"), conditions=expected[:i] + expected[i + 1 :])
                    wrong = deepcopy(expected)
                    k, op, v = wrong[i]
                    wrong[i] = (k, "lt" if op == "le" else "eq", v)
                    with self.assertRaises(Clarify):
                        check_many(text, ("t1", "count"), conditions=wrong)
        with self.assertRaises(Clarify):
            check_many(
                "Count claims where duration is not between 9 and 18",
                ("t1", "count"),
                conditions=expected[:2],
            )
