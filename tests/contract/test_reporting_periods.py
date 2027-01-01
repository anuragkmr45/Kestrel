"""Calendar intent must match exact half-open query boundaries, across languages and state."""

import unittest
from datetime import date

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_obligations import candidate, prepare


class ReportingPeriod(unittest.TestCase):
    def ask(self, question, start, end, *, prior=None, comparison="none", **changes):
        ctx, fragment = prepare(question, prior=prior)
        raw = candidate(
            ctx,
            measure=None if prior else ("t1", "count"),
            follow_up=bool(prior),
            date="c6" if start else "",
            start=start,
            end_exclusive=end,
            comparison=comparison,
            **changes,
        )
        checked = validated_plan(raw, ctx, fragment)
        result = compile_query(*checked)
        if start:
            params = set(result.query.args.values())
            self.assertTrue({date.fromisoformat(start), date.fromisoformat(end)} <= params)
        return {"state": checked[1].checkpoint(checked[2])}

    def test_different_quarters_months_and_leap_day(self):
        for period, start, end in [
            ("May 2032", "2032-05-01", "2032-06-01"),
            ("2032-05", "2032-05-01", "2032-06-01"),
            ("मई २०३२", "2032-05-01", "2032-06-01"),
            ("2032 ki doosri timahi", "2032-04-01", "2032-07-01"),
            ("Q2 2032", "2032-04-01", "2032-07-01"),
            ("quarter 2 of 2032", "2032-04-01", "2032-07-01"),
            ("2032 की दूसरी तिमाही", "2032-04-01", "2032-07-01"),
            ("the second quarter of 2032", "2032-04-01", "2032-07-01"),
            ("29th February 2032", "2032-02-29", "2032-03-01"),
            ("Feb 29, 2032", "2032-02-29", "2032-03-01"),
            ("2032-02-29", "2032-02-29", "2032-03-01"),
        ]:
            prompt = "Count claims for " + period
            with self.subTest(period=period):
                self.ask(prompt, start, end)
                with self.assertRaises(Clarify):
                    self.ask(prompt, "2032-01-01", "2033-01-01")
                with self.assertRaises(Clarify):
                    self.ask(prompt, "", "")

    def test_exact_date_range_and_end_conventions(self):
        for text in [
            "between 2032-02-01 and 2032-02-29",
            "from 2032-02-01 to 2032-02-29",
            "2032-02-01 through 2032-02-29",
            "2032-02-01 to before 2032-03-01",
            "2032-02-01 से 2032-02-29 तक",
            "from 2032-02-01 to but not including 2032-03-01",
        ]:
            prompt = "Count claims " + text
            with self.subTest(period=text):
                self.ask(prompt, "2032-02-01", "2032-03-01")
                with self.assertRaises(Clarify):
                    self.ask(prompt, "2032-02-01", "2032-02-29")
        self.ask("Count claims from 2031 through 2033", "2031-01-01", "2034-01-01")
        self.ask("Count claims from 2031 to 2032", "2031-01-01", "2033-01-01")
        self.ask("Count claims from 2031 to 2032 by division", "2031-01-01", "2033-01-01", groups=["c3"])

    def test_relative_change_and_inherited_dates_use_current_checkpoint(self):
        for text, start, end in [
            ("last year", "2031-01-01", "2032-01-01"),
            ("previous quarter", "2032-01-01", "2032-04-01"),
            ("pichhle mahine", "2032-05-01", "2032-06-01"),
            ("पिछले साल", "2031-01-01", "2032-01-01"),
            ("this week", "2032-05-31", "2032-06-07"),
            ("yesterday", "2032-05-31", "2032-06-01"),
            ("last 7 days", "2032-05-26", "2032-06-02"),
            ("YTD", "2032-01-01", "2032-06-02"),
        ]:
            with self.subTest(text=text):
                self.ask("Count claims " + text, start, end)
                with self.assertRaises(Clarify):
                    self.ask("Count claims " + text, "2030-01-01", "2031-01-01")
        prior = self.ask("Count claims for Q1 2027", "2027-01-01", "2027-04-01")
        self.ask("Change to last quarter", "2032-01-01", "2032-04-01", prior=prior)
        self.ask(
            "Compare this with the previous quarter", "", "", prior=prior, comparison="prior_period"
        )
        self.ask("Compare this with last year", "", "", prior=prior, comparison="prior_year")
        with self.assertRaises(Clarify):
            self.ask(
                "Compare this with the previous quarter", "", "", prior=prior, comparison="prior_year"
            )
        with self.assertRaises(Clarify):
            self.ask(
                "Compare this with the previous quarter",
                "2032-04-01",
                "2032-07-01",
                prior=prior,
                comparison="prior_period",
            )

    def test_comparisons_are_not_merged_ranges(self):
        for report, earlier, later in [
            ("2031 vs 2032", "2032-01-01", "2033-01-01"),
            ("Compare 2032 with 2031", "2032-01-01", "2033-01-01"),
            ("Q1 2032 versus Q2 2032", "2032-04-01", "2032-07-01"),
            ("this quarter compared with last quarter", "2032-04-01", "2032-07-01"),
        ]:
            with self.subTest(report=report):
                prompt = "Count claims " + report
                self.ask(prompt, earlier, later, comparison="prior_period")
                with self.assertRaises(Clarify):
                    self.ask(prompt, earlier, later)
        with self.assertRaises(Clarify):
            self.ask("Count claims in 2030 vs 2032", "2032-01-01", "2033-01-01", comparison="prior_year")

    def test_identical_year_and_threshold_cannot_cancel(self):
        for text in [
            "Count claims with duration over 2032 in 2032",
            "Count claims for 2032 with duration > 2032",
        ]:
            conditions = [("c5", "gt", "2032")]
            self.ask(text, "2032-01-01", "2033-01-01", filters=conditions)
            with self.assertRaises(Clarify):
                self.ask(text, "", "", filters=conditions)
            with self.assertRaises(Clarify):
                self.ask(text, "2032-01-01", "2033-01-01")
        self.ask("Count claims for duration over 2088", "", "", filters=[("c5", "gt", "2088")])
        self.ask(
            "Count claims with premium above 2032.2032", "", "", filters=[("c1", "gt", "2032.2032")]
        )
        with self.assertRaises(Clarify):
            self.ask(
                "Count claims with duration over 2032",
                "2032-01-01",
                "2033-01-01",
                filters=[("c5", "gt", "2032")],
            )

    def test_competing_date_fields_require_an_explicit_name_or_metric_default(self):
        for suffix, selected, valid in [
            ("using dispatched", "c10", True),
            ("using start date", "c10", False),
            ("", "c6", False),
        ]:
            with self.subTest(suffix=suffix):
                ctx, frag = prepare("Count claims for 2032 " + suffix)
                second = ctx.refs()["c6"].model_copy(update={"id": "c10", "name": "dispatched"})
                ctx = type(ctx).model_validate({**ctx.model_dump(), "columns": [*ctx.columns, second]})
                frag.columns["c10"] = {
                    **frag.columns["c6"],
                    "name": "dispatched",
                    "att": 10,
                    "rules": {},
                }
                frag.keys["c10"] = ["c", 1, 10]
                raw = candidate(
                    ctx,
                    measure=("t1", "count"),
                    date=selected,
                    start="2032-01-01",
                    end_exclusive="2033-01-01",
                )
                if valid:
                    self.assertIn(
                        '"dispatched"', compile_query(*validated_plan(raw, ctx, frag)).query.sql
                    )
                else:
                    with self.assertRaises(Clarify):
                        validated_plan(raw, ctx, frag)

    def test_ambiguous_invalid_and_unavailable_periods_fail_closed(self):
        for period in (
            "Q1",
            "FY 2032",
            "July and August 2032",
            "March 2032 and May 2032",
            "fiscal year 2032",
            "March 3, 2032",
            "2032-2-1",
            "2032-02-30",
            "2032-13",
            "02/03/2032",
            "next 4 quarters",
            "since 2032",
            "before 2032",
            "after 2032",
            "2032 onwards",
            "third half of 2032",
            "from 2032-05-02 to 2032-04-23",
        ):
            with self.subTest(period=period), self.assertRaises(Clarify):
                self.ask("Count claims " + period, "2032-01-01", "2033-01-01")
        with self.assertRaises(Clarify):
            self.ask("Count claims today", "", "")
        with self.assertRaises(Clarify):
            self.ask("Count claims by division", "2032-01-01", "2033-01-01", groups=["c3"])
