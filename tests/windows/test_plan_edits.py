"""Cross-domain follow-ups with explicit deltas, period boundaries and independent negative plans."""
from copy import deepcopy
from unittest import TestCase

from deploy.windows import dynamic_plan as plan, plan_constraints as rules
from tests.windows import test_plan_fields as fields
from tests.windows.test_plan_fields import fragment, measure, predicate, query


def previous():
    return query(measure("c8", "sum"), dimensions=["c7"], links=["j1"],
                 date="c1", start="2028-01-01", end_exclusive="2029-01-01",
                 edit="add", filters=[predicate("c4", "eq", "v2")])


def delta(**edits):
    return dict(plan.DEFAULTS, follow_up=True) | edits


class Edits(TestCase):
    verify = fields.Contrasts.verify
    hold = fields.Contrasts.hold

    def test_terse_period_edits_must_inherit_the_accepted_fields(self):
        for ask in ("2029?", "And in 2029?", "For 2029.", "Now 2029", "Change to 2029",
                    "२०२९ में?", "2029 ke liye?"):
            ctx = fragment(ask, prior=previous())
            old = deepcopy(ctx["state"])
            right = delta(date="c1", start="2029-01-01", end_exclusive="2030-01-01")
            self.verify(ctx, right, dict(follow_up=False, source="t1", measures=old["measures"]),
                        dict(edit="clear"), dict(dimensions=["c4"]), dict(comparison="prior_year"),
                        dict(measures=[measure("c2", "max")]), dict(grain="day"))
            self.assertEqual(ctx["state"], old)
        self.verify(fragment("For 2029-03-21", prior=previous()),
                    delta(date="c1", start="2029-03-21", end_exclusive="2029-03-22"),
                    dict(start="2029-01-01", end_exclusive="2030-01-01"))
        for text in ("Batch size above 2029", "Shipments since 2029", "In fiscal 2029"):
            cue = rules.inspect(plan.Scope(fragment(text, prior=previous())))
            self.assertIsNone(cue.period)

    def test_equally_spelled_calendar_and_threshold_keep_distinct_roles(self):
        for preposition in ("in", "for", "during"):
            ctx = fragment(f"Average batch size {preposition} 2031 with batch size above 2031")
            ctx["values"][3]["label"] = "2031"
            right = query(measure("c8", "avg"), date="c1", start="2031-01-01", end_exclusive="2032-01-01",
                          edit="add", filters=[predicate("c8", "gt", "v4")])
            self.verify(ctx, right, dict(filters=[predicate("c8", "eq", "v4")]),
                        dict(start="", end_exclusive="", date=""), dict(filters=[], edit="inherit"))
        ctx = fragment("Minimum batch size for 2031.5 units")
        self.assertIsNone(rules.inspect(plan.Scope(ctx)).period)

    def test_named_grouping_compared_by_year_and_month(self):
        for ask in ("Compare average transit hours for 2029 with the previous year by vehicle",
                    "Average transit hours in 2029 vs 2028 by vehicle"):
            ctx = fragment(ask)
            right = query(measure("c2", "avg"), dimensions=["c3"], date="c1", comparison="prior_year",
                          start="2029-01-01", end_exclusive="2030-01-01")
            self.verify(ctx, right, dict(comparison="none"), dict(start="2028-01-01"),
                        dict(grain="year"))
        for ask in ("Monthly sum of batch size in 2032", "Sum batch size by month for 2032"):
            ctx = fragment(ask)
            right = query(measure("c8", "sum"), date="c1", grain="month",
                          start="2032-01-01", end_exclusive="2033-01-01")
            self.verify(ctx, right, dict(grain="none"), dict(grain="day"),
                        dict(start="2031-01-01"))
        self.hold(fragment("Average transit hours in 2031 versus 2027"))

    def test_comparison_is_relative_to_accepted_period_not_clock(self):
        prior = previous()
        for text, op in (("Compare that with the previous year", "prior_year"),
                         ("Compare with the preceding period", "prior_period"),
                         ("What was the percentage change?", "percent_change")):
            ctx = fragment(text, prior=prior)
            comparison = delta(date="c1", start=prior["start"], end_exclusive=prior["end_exclusive"], comparison=op)
            self.verify(ctx, comparison, dict(comparison="none"), dict(edit="clear"),
                        dict(start="2031-01-01", end_exclusive="2032-01-01"),
                        dict(measures=[measure("c2", "sum")]))
        no_time = previous() | dict(date="", start="", end_exclusive="")
        self.hold(fragment("Compare that with the preceding period", prior=no_time))

    def test_quarter_and_month_rollover_follow_gregorian_boundaries(self):
        for ask, start, end in (("And last quarter?", "2031-10-01", "2032-01-01"),
                                ("This quarter", "2032-01-01", "2032-04-01"),
                                ("Last month", "2032-01-01", "2032-02-01"),
                                ("पिछले साल", "2031-01-01", "2032-01-01"),
                                ("pichhle saal", "2031-01-01", "2032-01-01")):
            right = delta(date="c1", start=start, end_exclusive=end)
            ctx = fragment(ask, prior=previous())
            self.verify(ctx, right, dict(start="2031-05-20"), dict(edit="clear"), dict(grain="month"))

    def test_group_edit_is_distinct_from_adding_a_drill_down(self):
        for ask in ("Now group by vehicle", "By vehicle instead", "Break it down by vehicle"):
            ctx = fragment(ask, prior=previous())
            self.verify(ctx, delta(dimensions=["c3"]), dict(dimensions=["c7"]),
                        dict(measures=[measure("c8", "max")]), dict(edit="clear"),
                        dict(start="2021-01-01", end_exclusive="2022-01-01"))
        ctx = fragment("Drill further into that by vehicle", prior=previous())
        self.assertIn("drill", ctx["capabilities"])
        self.verify(ctx, delta(dimensions=["c3"], calculation="drill"), dict(calculation="none"))

    def test_top_k_explicit_direction_and_exact_membership(self):
        for ask, side, order in (("Top 4 carriers by sum of batch size", "top", "desc"),
                                 ("Bottom 4 carriers by sum of batch size", "bottom", "asc"),
                                 ("Show the 4 highest carriers by sum of batch size", "top", "desc")):
            row = query(measure("c8", "sum"), dimensions=["c7"], links=["j1"], rank=side, limit=4, order=order)
            self.verify(fragment(ask), row, dict(rank="none", limit=0), dict(dimensions=["c3"], links=[]),
                        dict(rank="bottom" if side == "top" else "top"))
        ranked = previous() | dict(rank="top", limit=4, order="desc")
        ctx = fragment("Use the same four groups in 2026", prior=ranked)
        self.verify(ctx, delta(date="c1", start="2026-01-01", end_exclusive="2027-01-01", rank="same"),
                    dict(rank="top", limit=4), dict(rank="none"))
        self.hold(fragment("Use the same four groups in 2026", prior=previous()))
