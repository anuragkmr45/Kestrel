"""Independent analytical obligations. All words, labels and aliases here are synthetic."""

import unittest
from copy import deepcopy

from apps.interactive.constraints import check_conjunction
from apps.interactive.context import Fragment
from apps.interactive.entities import value_candidates
from apps.interactive.planning import resolve, semantic_check, validated_plan
from apps.interactive.query import Clarify, compile_query
from apps.interactive.wire import Column, Context, Table
from tests.contract.test_interactive import context, plan


def prepare(text, *, member=None, members_by_column=None, prior=None):
    columns = []
    details = {}
    for index, (name, dtype, aliases, values) in enumerate(
        [
            ("premium", "number", ["fee", "शुल्क"], []),
            ("tender", "text", ["currency", "मुद्रा"], ["AUD", "CHF"]),
            ("division", "text", ["department", "विभाग"], ["East", "West"]),
            ("tier", "text", ["category", "श्रेणी"], ["Core", "Flex", "Plus"]),
            ("duration", "integer", ["hours", "घंटे"], []),
            ("opened", "date", ["start date"], []),
            ("agency", "text", ["partner"], []),
            ("class", "text", [], ["Core", "Ultra"]),
            ("score", "integer", [], []),
        ],
        1,
    ):
        key = f"c{index}"
        numeric = dtype in ("number", "integer")
        extra = {"currency": "tender"} if index == 1 else {}
        if members_by_column and key in members_by_column:
            extra["members"] = members_by_column[key]
        elif index == 7:
            extra["members"] = (
                member
                if member is not None
                else [
                    {"name": "Flint Point", "value": "A1", "aliases": ["the quarry", "पत्थर"]},
                    {"name": "Kirkby", "value": "B4", "aliases": ["North base"]},
                    {"name": "Not assigned", "value": "~", "aliases": ["unknown"]},
                    {"name": "Empty text", "value": "", "aliases": ["blank", "empty"]},
                ]
            )
        roles = ["filter"] + ([] if numeric else ["group"]) + (["date"] if dtype == "date" else [])
        rules = dict(extra, aliases=aliases, values=values)
        columns.append(
            Column(
                id=key,
                table="t1",
                name=name,
                type=dtype,
                description="",
                unit="",
                roles=roles,
                aggregates=["count", "count_distinct"]
                + (["sum", "min", "max", "avg"] if numeric else []),
            )
        )
        details[key] = {
            "id": 1,
            "att": index,
            "name": name,
            "table": "t1",
            "type": dtype,
            "rules": rules,
        }
    choices = value_candidates(text, prior, details, columns, 20)
    keys = {"t1": ["t", 1], **{x.id: ["c", 1, i] for i, x in enumerate(columns, 1)}}
    keys.update({x.id: ["v", 1, int(x.column[1:]), x.label] for x in choices.values})
    fragment = Fragment(
        None,
        {"t1": {"id": 1, "schema": "care", "name": "claims"}},
        details,
        {},
        keys,
        prior,
        (1,),
        parameters=choices.parameters,
        mentions=choices.mentions,
        ambiguous=choices.ambiguous,
    )
    request = Context.model_validate(
        {
            **context().model_dump(),
            "question": text,
            "tables": [Table(id="t1", name="care.claims", description="", kind="table")],
            "columns": columns,
            "links": [],
            "values": choices.values,
            "state": fragment.restore(),
        }
    )
    return request, fragment


def candidate(request, filters=(), groups=(), measure=("c1", "min"), **overrides):
    def val(key, label):
        return (
            next(v.id for v in request.values if v.column == key and v.label == label) if label else ""
        )

    return plan(
        **dict(
            {
                "source": "t1",
                "links": [],
                "chart": "auto",
                "dimensions": list(groups),
                "edit": "add" if filters else "inherit",
                "measures": [{"ref": measure[0], "aggregate": measure[1]}] if measure else [],
                "filters": [
                    {"column": key, "op": op, "value": val(key, label)} for key, op, label in filters
                ],
            },
            **overrides,
        )
    ).scoped(request)


def validate(q, *, member=None, prior=None, **kwargs):
    request, fragment = prepare(q, member=member, prior=prior)
    raw = candidate(request, **kwargs)
    ctx, fragment, p = resolve(raw, request, fragment)
    semantic_check(ctx, fragment, p, raw)
    return ctx, fragment, p


def run_query(q, **kwargs):
    return compile_query(*validate(q, **kwargs)).query


class Obligations(unittest.TestCase):
    def test_bound_filter_change_does_not_trust_the_model_flag(self):
        _, frag, initial = validate(
            "Minimum premium by division in AUD",
            filters=[("c2", "eq", "AUD")],
            groups=["c3"],
        )
        saved = {"state": frag.checkpoint(initial)}
        original = deepcopy(saved)
        for q in (
            "Narrow those results to East",
            "Only East please",
            "sirf East dikhao",
            "केवल East दिखाओ",
        ):
            request, fragment = prepare(q, prior=saved)
            for follow in (False, True):
                raw = candidate(request, filters=[("c3", "eq", "East")], groups=["c3"], follow_up=follow)
                context, active, plan = validated_plan(raw, request, fragment)
                result = compile_query(context, active, plan).query
                self.assertTrue({"AUD", "East"} <= set(result.args.values()))
                self.assertEqual(plan.measures, initial.measures)
                self.assertEqual(plan.dimensions, initial.dimensions)
                self.assertIs(raw.follow_up, follow)
            for change in (
                {"measure": ("c1", "max")},
                {"groups": ["c2"]},
                {"rank": "top", "limit": 2},
                {"filters": [("c3", "ne", "East")]},
                {"calculation": "percent_of_total"},
                {"date": "c6", "start": "2025-01-01", "end_exclusive": "2026-01-01"},
                {"filters": []},
            ):
                with self.subTest(change=change), self.assertRaises(Clarify):
                    bad = candidate(
                        request, **dict({"filters": [("c3", "eq", "East")], "groups": ["c3"]}, **change)
                    )
                    validated_plan(bad, request, fragment)
            self.assertEqual(saved, original)
        request, fragment = prepare("Maximum fee for East in CHF", prior=saved)
        next_plan = candidate(
            request, filters=[("c3", "eq", "East"), ("c2", "eq", "CHF")], measure=("c1", "max")
        )
        statement = compile_query(*validated_plan(next_plan, request, fragment)).query
        self.assertNotIn("AUD", statement.args.values())
        self.assertNotIn("GROUP BY", statement.sql)
        self.assertIn("MAX(", statement.sql)

    def test_predicate_only_follow_up_preserves_period_and_rank(self):
        _, frag, initial = validate(
            "Top 2 divisions by maximum duration in 2025",
            groups=["c3"],
            measure=("c5", "max"),
            rank="top",
            limit=2,
            date="c6",
            start="2025-01-01",
            end_exclusive="2026-01-01",
        )
        request, fragment = prepare(
            "Omit Flex from those rows", prior={"state": frag.checkpoint(initial)}
        )
        raw = candidate(request, measure=("c5", "max"), filters=[("c4", "ne", "Flex")])
        _, _, plan = validated_plan(raw, request, fragment)
        self.assertEqual(
            (plan.rank, plan.limit, plan.start, plan.end_exclusive),
            ("top", 2, "2025-01-01", "2026-01-01"),
        )
        self.assertEqual(plan.dimensions, ["c3"])
        for q in ("Keep only Flex for profit", "New domain only Flex", "Keep only Flex for last year"):
            request, fragment = prepare(q, prior={"state": frag.checkpoint(initial)})
            with self.subTest(q=q), self.assertRaises(Clarify):
                validated_plan(
                    candidate(request, measure=("c5", "max"), filters=[("c4", "eq", "Flex")]),
                    request,
                    fragment,
                )

    def test_currency_and_grouping_are_independent(self):
        aud = ("c2", "eq", "AUD")
        lower = ("c4", "ne", "Flex")
        for text, filters, groups in [
            ("Minimum premium in AUD", [aud], []),
            ("Minimum fee per currency", [], ["c2"]),
            ("Minimum fee for each department in AUD", [aud], ["c3"]),
            ("Minimum fee for each department and currency excluding Flex", [lower], ["c3", "c2"]),
            ("Minimum fee for each department excluding Flex in AUD", [lower, aud], ["c3"]),
        ]:
            with self.subTest(text=text):
                out = run_query(text, filters=filters, groups=groups)
                self.assertEqual(set(out.args.values()) & {"AUD", "Flex"}, {f[2] for f in filters})
                self.assertEqual("GROUP BY" in out.sql, bool(groups))
                if filters:
                    with self.assertRaises(Clarify):
                        validate(text, filters=filters[1:], groups=groups)
                if groups:
                    with self.assertRaises(Clarify):
                        validate(text, filters=filters, groups=groups[1:])
        for text, groups in [
            ("Minimum fee in AUD", ["c2"]),
            ("Minimum premium in AUD by division", ["c3", "c2"]),
        ]:
            with self.assertRaises(Clarify):
                validate(text, groups=groups)

    def test_conjunction_and_local_polarity(self):
        text = "Minimum fee in CHF for East, excluding tier Flex and Plus"
        filters = [("c2", "eq", "CHF"), ("c3", "eq", "East"), ("c4", "ne", "Flex"), ("c4", "ne", "Plus")]
        run_query(text, filters=filters)
        for i, (key, op, label) in enumerate(filters):
            for patch in ([], [(key, "ne" if op == "eq" else "eq", label)]):
                with self.subTest(i=i, op=op), self.assertRaises(Clarify):
                    validate(text, filters=filters[:i] + patch + filters[i + 1 :])
        with self.assertRaises(Clarify):
            validate("Minimum fee in CHF or East", filters=filters[:2])
        for q in ("Count claims with Core", "Count claims where tier is Core"):
            with self.assertRaises(Clarify):
                validate(q, filters=[("c8", "eq", "Core")], measure=("t1", "count"))
        run_query(
            "Count claims where tier is Core", filters=[("c4", "eq", "Core")], measure=("t1", "count")
        )

    def test_numeric_operators_and_intervals(self):
        q = "Count claims with duration at least 15 and score below 19"
        both = [("c5", "ge", "15"), ("c9", "lt", "19")]
        run_query(q, filters=both, measure=("t1", "count"))
        for first in [("c5", "gt", "15"), ("c9", "ge", "15"), ("c5", "ge", "19")]:
            with self.assertRaises(Clarify):
                validate(q, filters=[first, both[1]], measure=("t1", "count"))
        request, _ = prepare("duration over 12 and below 13")
        for ops in (("gt", "lt"), ("ge", "lt"), ("eq", "ne")):
            pair = [("c5", ops[0], "12"), ("c5", ops[1], "13" if ops[0] == "gt" else "12")]
            with self.assertRaises(Clarify):
                check_conjunction(request, candidate(request, filters=pair).filters)

    def test_null_target_and_grain(self):
        count = ("t1", "count")
        col = ("c5", "count")
        missing = [("c5", "is_null", "")]
        for text, measure, filters, word in [
            ("Count claims", count, [], "COUNT(*)"),
            ("Count duration", col, [], 'COUNT(t1."duration")'),
            ("Count unique duration", ("c5", "count_distinct"), [], 'COUNT(DISTINCT t1."duration")'),
            ("Count claims with missing duration", count, missing, "IS NULL"),
            ("Count claims where duration is not null", count, [("c5", "not_null", "")], "IS NOT NULL"),
            ("Count claims where agency is empty", count, [("c7", "eq", "Empty text")], " = "),
            ("Count claims where agency is unknown", count, [("c7", "eq", "Not assigned")], " = "),
        ]:
            with self.subTest(text=text):
                out = run_query(text, measure=measure, filters=filters)
                self.assertIn(word, out.sql)
                if "agency" in text:
                    self.assertIn("~" if "unknown" in text else "", out.args.values())
        for text, measure, filters in [
            ("Count claims with missing duration", col, missing),
            ("Count duration", count, []),
            ("Count duration", ("c5", "count_distinct"), []),
            ("Count claims", col, []),
            ("Count claims with missing duration", count, [("c9", "is_null", "")]),
            ("Count claims with missing duration", count, [("c5", "not_null", "")]),
            ("Count claims where agency is empty", count, [("c7", "is_null", "")]),
            ("Count claims where agency is unknown", count, [("c7", "is_null", "")]),
        ]:
            with self.subTest(text=text, measure=measure), self.assertRaises(Clarify):
                validate(text, measure=measure, filters=filters)

    def test_scoped_aliases(self):
        for wording, name, param in [
            ("flint POINT", "Flint Point", "A1"),
            ("the quarry", "Flint Point", "A1"),
            ("Kirbky", "Kirkby", "B4"),
            ("North base", "Kirkby", "B4"),
        ]:
            text = f"Count claims for {wording}"
            out = run_query(text, filters=[("c7", "eq", name)], measure=("t1", "count"))
            self.assertIn(param, out.args.values())
            self.assertNotIn(param, out.sql)
        for members in [
            [
                {"name": name, "value": v, "aliases": ["Depot"]}
                for v, name in [("X", "Blue"), ("Y", "Green")]
            ],
            [{"name": "Depot", "value": v} for v in ("X", "Y")],
        ]:
            with self.assertRaises(Clarify):
                validate(
                    "Count claims from Depot",
                    filters=[("c7", "eq", members[0]["name"])],
                    measure=("t1", "count"),
                    member=members,
                )

    def test_multilingual_agreement(self):
        for text in (
            "Minimum fee by department in AUD excluding Plus",
            "हर विभाग का न्यूनतम शुल्क AUD में Plus को छोड़कर",
            "har department ka minimum fee AUD mein Plus ko chhodkar",
        ):
            with self.subTest(text=text):
                common = {"groups": ["c3"], "filters": [("c2", "eq", "AUD"), ("c4", "ne", "Plus")]}
                run_query(text, **common)
                with self.assertRaises(Clarify):
                    validate(text, groups=["c3"], filters=[("c2", "eq", "AUD"), ("c4", "eq", "Plus")])
