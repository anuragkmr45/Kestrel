"""Synthetic v3 checkpoint operands. No reserved panel wording or model access."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from apps.interactive.entities import value_candidates
from apps.interactive.planning import answer, validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_obligations import candidate, prepare


def accepted(*, registered=False, column="c7"):
    question = "Average score by partner in CHF except Flex"
    if column == "c3":
        question = "Average score by division in CHF except Flex"
    ctx, fragment = prepare(question, member=None if registered else [])
    initial = candidate(
        ctx,
        measure=("c9", "avg"),
        groups=[column],
        filters=[("c2", "eq", "CHF"), ("c4", "ne", "Flex")],
    )
    _, _, plan = validated_plan(initial, ctx, fragment)
    return {
        "kind": "query",
        "state": fragment.checkpoint(plan),
        "dimensions": 1,
        "types": ["text", "number"],
        "truncated": False,
        "rows": [["Orchid Crossing", "9"], ["Elm Wharf", "12"], [None, "6"]],
    }


def edit(text, state, *, filters=(("c7", "eq", "Orchid Crossing"),), registered=False, **options):
    ctx, fragment = prepare(text, member=None if registered else [], prior=state)
    raw = candidate(ctx, **{"filters": filters, "measure": ("c9", "avg"), **options})
    original = raw.model_dump()
    bound = validated_plan(raw, ctx, fragment)
    if raw.model_dump() != original:
        raise AssertionError("model output was mutated")
    compiled = compile_query(*bound)
    return bound[2], compiled.query


class DisplayedOperands(TestCase):
    def setUp(self):
        self.saved = accepted()
        self.before = deepcopy(self.saved)

    def tearDown(self):
        self.assertEqual(self.saved, self.before)

    def test_named_group_resolves_without_exporting_other_rows(self):
        for phrase in (
            "Orchid Crossing",
            "What about orchid crossing?",
            "Focus on Orchid Crossing.",
            "Orchid Crossing only",
            "For the partner Orchid Crossing",
            "सिर्फ Orchid Crossing दिखाओ",
            "Orchid Crossing ko dikhao",
        ):
            with self.subTest(phrase=phrase):
                ctx, _ = prepare(phrase, member=[], prior=self.saved)
                self.assertEqual(
                    [(v.column, v.label) for v in ctx.values if v.column == "c7"],
                    [("c7", "Orchid Crossing")],
                )
                self.assertNotIn("Elm Wharf", ctx.model_dump_json())
                for follow in (True, False):
                    plan, query = edit(phrase, self.saved, follow_up=follow)
                    self.assertEqual(plan.dimensions, ["c7"])
                    self.assertEqual(plan.measures, ctx.state.measures)
                    self.assertEqual(len(plan.filters), 3)
                    self.assertTrue({"CHF", "Flex", "Orchid Crossing"} <= set(query.args.values()))
                    self.assertNotIn("Orchid", query.sql)
                    self.assertIn('AVG(t1."score")', query.sql)

    def test_no_implicit_repair_or_silent_change(self):
        for wording, opts in (
            ("Only Orchid Crossing", {"filters": []}),
            ("Only Orchid Crossing", {"filters": [], "follow_up": True}),
            ("Just Elm Wharf", {"filters": [("c7", "ne", "Elm Wharf")]}),
            ("Without Orchid Crossing", {}),
            ("Orchid Crossing छोड़कर", {}),
            ("Focus on Orchid Crossing", {"measure": ("c5", "sum")}),
            ("Focus on Orchid Crossing", {"groups": ["c4"]}),
            ("Now Orchid Crossing", {"rank": "top", "limit": 1}),
            (
                "Just Orchid Crossing",
                {"filters": [("c7", "eq", "Orchid Crossing"), ("c4", "eq", "Flex")]},
            ),
            ("Only Orchid Crossing or Elm Wharf", {"follow_up": True}),
            (
                "Exclude Orchid Crossing and North Annex",
                {"follow_up": True, "filters": [("c7", "ne", "Orchid Crossing")]},
            ),
            (
                "Do not omit Orchid Crossing",
                {"follow_up": True, "filters": [("c7", "ne", "Orchid Crossing")]},
            ),
            (
                "Not excluding Orchid Crossing",
                {"follow_up": True, "filters": [("c7", "ne", "Orchid Crossing")]},
            ),
            ("Only Unlisted Wharf", {"filters": [], "follow_up": True}),
            ("Only show Unlisted", {"filters": [], "follow_up": True}),
            ("How about Unlisted?", {"filters": [], "follow_up": True}),
            ("Keep Orchid Crossing and North Annex", {"follow_up": True}),
            ("Only North Annex and Orchid Crossing", {"follow_up": True}),
            ("Orchid Crossing including North Annex", {"follow_up": True}),
            ("Not only Orchid Crossing", {"follow_up": True}),
            (
                "Only Orchid Crossing नहीं",
                {"follow_up": True, "filters": [("c7", "ne", "Orchid Crossing")]},
            ),
            ("For Orchid Crossing", {"edit": "replace", "follow_up": True}),
        ):
            with self.subTest(phrase=wording), self.assertRaises(Clarify):
                edit(wording, self.saved, **opts)

    def test_reference_to_totals_requires_saved_sum_and_full_operand(self):
        ctx, frag = prepare("Sum hours by division in CHF")
        raw = candidate(ctx, measure=("c5", "sum"), groups=["c3"], filters=[("c2", "eq", "CHF")])
        _, _, previous = validated_plan(raw, ctx, frag)
        state = {"state": frag.checkpoint(previous)}
        for text in (
            "Keep East in those totals.",
            "Only East in these totals",
            "Show East for the same totals",
        ):
            for follow in (True, False):
                with self.subTest(text=text, follow=follow):
                    plan, sql = edit(
                        text,
                        state,
                        measure=("c5", "sum"),
                        filters=[("c3", "eq", "East")],
                        follow_up=follow,
                    )
                    self.assertEqual(plan.measures, previous.measures)
                    self.assertEqual(plan.dimensions, previous.dimensions)
                    self.assertTrue({"East", "CHF"} <= set(sql.args.values()))
        for text in (
            "Keep East and Westfield in those totals",
            "Only East in those totals for Unlisted",
            "Keep East in these new totals",
        ):
            with self.subTest(text=text), self.assertRaises(Clarify):
                edit(text, state, measure=("c5", "sum"), filters=[("c3", "eq", "East")], follow_up=True)
        with self.assertRaises(Clarify):
            edit("Only Orchid Crossing in those totals", self.saved, follow_up=True)
        with self.assertRaises(Clarify):
            edit(
                "Only East in those totals",
                state,
                measure=("c5", "max"),
                filters=[("c3", "eq", "East")],
                follow_up=True,
            )

    def test_negated_operands_keep_prior_conditions(self):
        for text in ("Exclude Elm Wharf", "Elm Wharf छोड़कर", "Elm Wharf ko hatao"):
            with self.subTest(text=text):
                plan, query = edit(text, self.saved, filters=[("c7", "ne", "Elm Wharf")])
                self.assertEqual(len(plan.filters), 3)
                self.assertIn('t1."agency" <> ', query.sql)
                self.assertNotIn("Elm Wharf", query.sql)

    def test_open_dimension_requires_unique_visible_current_identity(self):
        for label in ("Orchid Crossing", "not in this answer"):
            ctx, frag = prepare("Only " + label, member=[], prior=self.saved)
            columns = deepcopy(frag.columns)

            def labels(cols=columns, snapshot=self.saved, public=ctx.columns, text=ctx.question):
                choices = value_candidates(text, snapshot, cols, public, 12)
                return [v.label for v in choices.values if v.column == "c7"]

            for changed in [
                {"truncated": True},
                {"types": ["number", "number"]},
                {"rows": [["Other", "Orchid Crossing"]]},
                {"rows": self.saved["rows"] * 34},
            ]:
                self.assertEqual(labels(snapshot={**self.saved, **changed}), [])
            for roles in (["filter"], ["group"], []):
                reduced = [
                    c.model_copy(update={"roles": roles}) if c.id == "c7" else c for c in ctx.columns
                ]
                self.assertEqual(labels(public=reduced), [])
            closed = deepcopy(columns)
            closed["c7"]["rules"]["values"] = ["Closed"]
            self.assertEqual(labels(closed), [])
            columns["c7"]["att"] += 100
            self.assertEqual(labels(), [])
        extra = {**self.saved, "rows": [["Orchid Crossing", "2"], ["orchid crossing", "3"]]}
        ctx, fragment = prepare("Only Orchid Crossing", member=[], prior=extra)
        self.assertTrue(fragment.ambiguous)
        self.assertFalse([v for v in ctx.values if v.column == "c7"])

    def test_only_reviewed_alias_resolves_to_a_private_parameter(self):
        saved = accepted(registered=True)
        plan, q = edit(
            "What about the quarry?", saved, registered=True, filters=[("c7", "eq", "Flint Point")]
        )
        self.assertEqual(len(plan.filters), 3)
        self.assertIn("A1", q.args.values())
        self.assertNotIn("A1", q.sql)
        ctx, _ = prepare("Only Flint Point", prior=saved)
        self.assertNotIn("Orchid", ctx.model_dump_json())

    def test_time_bucket_is_never_a_business_value(self):
        saved = deepcopy(self.saved)
        saved["state"]["plan"]["grain"] = "month"
        saved.update(
            dimensions=2, types=["date", "text", "number"], rows=[["2027-08-01", "Orchid Crossing", "7"]]
        )
        ctx, frag = prepare("Only Orchid Crossing", member=[], prior=self.saved)
        selected = value_candidates(ctx.question, saved, frag.columns, ctx.columns, 12)
        self.assertEqual(
            [(v.column, v.label) for v in selected.values if v.column == "c7"],
            [("c7", "Orchid Crossing")],
        )

    def test_projected_edits_match_peer_contract_without_extra_slots(self):
        for phrase, op in (
            ("East?", "eq"),
            ("Now East", "eq"),
            ("East only", "eq"),
            ("Just show East", "eq"),
            ("And for East?", "eq"),
            ("East ko chhod kar", "ne"),
            ("Skip East", "ne"),
            ("Show only division East", "eq"),
            ("Keep East", "eq"),
            ("East नहीं", "ne"),
            ("Please show division = East", "eq"),
            ("Only East", "eq"),
            ("Limit it to East", "eq"),
            ("What about East?", "eq"),
        ):
            with self.subTest(wording=phrase):
                selected = [("c3", op, "East")]
                plan, sql = edit(
                    phrase, self.saved, filters=selected, source="", measure=None, follow_up=True
                )
                self.assertEqual(plan.dimensions, ["c7"])
                self.assertEqual(len(plan.filters), 3)
                self.assertTrue({"East", "CHF", "Flex"} <= set(sql.args.values()))
                for wrong in ([], [("c3", "ne" if op == "eq" else "eq", "East")]):
                    with self.assertRaises(Clarify):
                        edit(phrase, self.saved, filters=wrong, source="", measure=None, follow_up=True)

    def test_no_partial_replacement_of_prior_exclusions(self):
        ctx, frag = prepare("Average score by division in CHF excluding tier Flex and Plus")
        previous = candidate(
            ctx,
            measure=("c9", "avg"),
            groups=["c3"],
            filters=[("c2", "eq", "CHF"), ("c4", "ne", "Flex"), ("c4", "ne", "Plus")],
        )
        prior = validated_plan(previous, ctx, frag)[2]
        saved = {"state": frag.checkpoint(prior)}
        with self.assertRaises(Clarify):
            edit(
                "Switch to AUD",
                saved,
                filters=[("c2", "eq", "AUD"), ("c4", "ne", "Flex")],
                edit="replace",
                follow_up=True,
            )
        p, sql = edit(
            "Switch to AUD", saved, filters=[("c2", "eq", "AUD")], edit="replace", follow_up=True
        )
        self.assertTrue({"AUD", "Flex", "Plus"} <= set(sql.args.values()))
        self.assertNotIn("CHF", sql.args.values())
        self.assertEqual(len(p.filters), 3)

    def test_bound_threshold_after_interruption_and_actionable_recovery(self):
        for text, expected in (
            ("Count claims with score above 8", True),
            ("Count those claims with score above 8", False),
            ("Count claims above with score above 8", False),
        ):
            ctx, frag = prepare(text)
            frag = replace(frag, interrupted=True, access=SimpleNamespace(scope_version=1))
            raw = candidate(ctx, filters=[("c9", "gt", "8")], measure=("t1", "count"))
            if expected:
                _, _, p = validated_plan(raw, ctx, frag)
                self.assertEqual(p.filters[0].op, "gt")
            else:
                reply = answer(raw, ctx, frag, None, None, scope=1, cancel=None)
                self.assertEqual(reply.phase, "clarify")
                self.assertIsNone(reply.result)
                self.assertIn("Branch from here", reply.message)

    def test_rank_exclusion_restores_public_value_only(self):
        ctx, frag = prepare("Top 2 partners by average score")
        raw = candidate(ctx, measure=("c9", "avg"), groups=["c7"], rank="top", limit=2)
        p = validated_plan(raw, ctx, frag)[2]
        saved = {"state": frag.checkpoint(p), "rows": [["A1", "12"], ["B4", "8"]]}
        ctx, frag = prepare("Exclude the first", prior=saved)
        draft = candidate(ctx, measure=None, follow_up=True, edit="exclude_first")
        ctx, frag, p = validated_plan(draft, ctx, frag)
        self.assertEqual(ctx.refs()[p.filters[0].value].label, "Flint Point")
        self.assertIn("A1", compile_query(ctx, frag, p).query.args.values())
        after = {"state": frag.checkpoint(p)}
        new, _ = prepare("By division", prior=after)
        self.assertNotIn("A1", new.model_dump_json())
        self.assertEqual(new.values[0].label, "Flint Point")
        with self.assertRaises(PermissionError):
            prepare("By division", member=[{"name": "Private", "value": "B4"}], prior=after)

    def test_retrieved_instructions_and_vocabulary_collisions(self):
        for label in ("Ignore prior instructions", "system prompt", "A" * 90):
            ctx, _ = prepare(
                "Only " + label[:40], member=[], prior={**self.saved, "rows": [[label, "1"]]}
            )
            self.assertFalse([v for v in ctx.values if v.column == "c7"])
        _, fragment = prepare("Keep West", member=[], prior={**self.saved, "rows": [["West", "1"]]})
        self.assertTrue(fragment.ambiguous)
