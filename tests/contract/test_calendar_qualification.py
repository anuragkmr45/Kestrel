"""An adjacent calendar qualifier cannot hide an operand or replace a date check."""

from unittest import TestCase

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_obligations import candidate, prepare


class CalendarQualification(TestCase):
    def resolve(self, wording, *, renamed=False, **changes):
        ctx, fragment = prepare(wording)
        if renamed:
            ctx = ctx.model_copy(
                update={"tables": [ctx.tables[0].model_copy(update={"name": "audit.incidents"})]}
            )
            fragment.tables["t1"].update(schema="audit", name="incidents")
        raw = candidate(
            ctx,
            measure=("t1", "count"),
            **{
                "date": "c6",
                "start": "2032-01-01",
                "end_exclusive": "2033-01-01",
                **changes,
            },
        )
        return compile_query(*validated_plan(raw, ctx, fragment)).query

    def test_adjacent_calendar_year_is_not_an_unbound_member(self):
        for renamed, subject in ((False, "claims"), (True, "incidents")):
            for qualifier in ("year", "calendar year", "the calendar year"):
                wording = f"Count {subject} for {qualifier} 2032"
                with self.subTest(wording=wording):
                    sql = self.resolve(wording, renamed=renamed)
                    self.assertIn("COUNT(*)", sql.sql)
                    self.assertIn('"opened"', sql.sql)
                    for altered in (
                        {"start": "2031-01-01", "end_exclusive": "2032-01-01"},
                        {"start": "2032-01-01", "end_exclusive": "2032-06-01"},
                        {"date": "", "start": "", "end_exclusive": ""},
                    ):
                        with self.subTest(altered=altered), self.assertRaises(Clarify):
                            self.resolve(wording, renamed=renamed, **altered)

    def test_unknown_and_separate_operands_are_not_skipped(self):
        for wording in (
            "Count claims for unregistered calendar year 2032",
            "Count claims for calendar year 2032 and for UnlistedPlace",
            "Count claims for calendar year UnlistedPlace in 2032",
            "Count claims for calendar year",
            "Count claims for fiscal year 2032",
            "Count claims for calendar year 2032 onwards",
        ):
            with self.subTest(wording=wording), self.assertRaises(Clarify):
                self.resolve(wording)
