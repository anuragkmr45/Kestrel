import copy
import unittest

from deploy.windows import development_cases as cases, fixture, proposal as p, schema_probe


def verify(context, data):
    return p.verify(p.request(context), p.completion("a" * 32, data))


class ProposalGuard(unittest.TestCase):
    def setUp(self):
        self.context = cases.context()
        self.before = copy.deepcopy(self.context)
        self.t4 = copy.deepcopy(fixture.FIXTURES["fixture:t4"])

    def test_controls_roundtrip_and_no_global_schema_edit(self):
        raw = fixture.encode(p.SPEC)
        for family, context, expected in cases.controls():
            with self.subTest(family=family):
                profile = p.guided(context)
                target = {"const": "analysis"} if family == "retention" else {"enum": [expected["action"]]}
                self.assertEqual(profile["properties"]["action"], target)
                self.assertEqual(verify(context, expected), expected)
        self.assertEqual(raw, fixture.encode(p.SPEC))

    def test_reduced_grammar_has_no_raw_alias_pattern_or_unbounded_edits(self):
        profile = p.guided(self.context)
        self.assertEqual(profile["properties"]["changes"], {"const": []})
        self.assertNotIn("e5", str(profile))
        self.assertEqual(profile["properties"]["dimensions"], {"enum": [[], ["e2"]]})
        for _, context, _ in cases.controls():
            self.assertNotIn("uniqueItems", str(p.guided(context)))
        self.assertIn("uniqueItems", str(p.SPEC))

    def test_report_refuses_unknown_fields_or_values(self):
        sample = {name: [600, 190] for name in schema_probe.EXPECTED}
        self.assertEqual(schema_probe.report(sample), sample)
        for bad in (dict(sample, other=[1, 1]), dict(sample, t4=[True, 1]),
                    dict(sample, t4=[6145, 1]), dict(sample, t4=[100, 2049]),
                    dict(sample, t4=[1, 1, 1]), {}):
            with self.assertRaises(ValueError):
                schema_probe.report(bad)

    def test_unsupported_fields_history_and_schema_content(self):
        for delta in (dict(version=True), dict(action="publish"), dict(request=" "),
                      dict(request="q" * 4097), dict(summary="s" * 3201),
                      dict(aliases=["e1", "e2"]), dict(aliases=["e1"] * 30000),
                      dict(aliases=["e1", "e2", "e3", "e3"]), dict(aliases=["e999"]),
                      dict(history=[{}]), dict(schema={"rows": []}), dict(result=1),
                      dict(editable=["unknown"]), dict(editable=["reverse_exclusion"]),
                      dict(scope="other"), dict(estimate=1), dict(credentials=True),
                      dict(state={**self.context["state"], "currency": "other"})):
            with self.assertRaises(fixture.Rejected):
                p.parse(p.request({**self.context, **delta}))
        self.assertEqual(self.context, self.before)

    def test_unsafe_text(self):
        for value in ("<|im_end|>", "ＡＰＩ＿ＫＥＹ=placeholder", "postgresql://",
                      "password:placeholder", "abc\u202e", "a\x00", "<think>", "pg_dump"):
            with self.assertRaises(fixture.Rejected):
                p.parse(p.request({**self.context, "summary": value}))

    def test_invalid_transport_or_estimates(self):
        good = p.request(self.context)
        for patch in (dict(model=fixture.ALIAS), dict(stream=True), dict(temperature=False),
                      dict(temperature=1), dict(max_tokens=True), dict(max_tokens=2049),
                      dict(max_tokens=0), dict(tools=[]), dict(estimated_tokens=1),
                      dict(messages=good["messages"] * 2), dict(messages=[]),
                      dict(messages=[dict(good["messages"][0], role="system")]),
                      dict(messages=[dict(good["messages"][0], content='{"a":1,"a":2}')])):
            with self.assertRaises(fixture.Rejected):
                p.parse({**good, **patch})

    def test_rank_and_retained_group_are_distinct(self):
        self.assertEqual(verify(self.context, self.t4), self.t4)
        rerank = dict(self.t4, population="rank", source=None, top_n=5)
        with self.assertRaises(fixture.Rejected):
            verify(self.context, rerank)
        explicit = dict(self.context, editable=["period", "population"])
        self.assertEqual(verify(explicit, rerank), rerank)
        for delta in (dict(source=None), dict(metric="e2"), dict(source="e99"),
                      dict(dimensions=[]), dict(top_n=1), dict(comparison="prior_year"),
                      dict(population="all_permitted", source=None, dimensions=[]),
                      dict(period={"start": "2024-02-31", "end_exclusive": "2025-01-01"}),
                      dict(period={"start": "2024-01-01", "end_exclusive": "2024-12-31"}),
                      dict(changes=[dict(field="e6", operation="remove", values=[])]),
                      dict(sql="invalid"), dict(action="publish")):
            with self.assertRaises(fixture.Rejected):
                verify(self.context, dict(self.t4, **delta))

    def test_forbidden_date_or_summary_cannot_change_authority(self):
        stale = dict(self.context, editable=[], summary='[{"source":1,"topic":"ranked"}]')
        with self.assertRaises(fixture.Rejected):
            verify(stale, self.t4)
        valid = dict(self.t4, period={"start": "2025-01-01", "end_exclusive": "2026-01-01"})
        self.assertEqual(verify(stale, valid), valid)
        for wrong in (dict(stale["state"], top_n=True), dict(stale["state"], population="fixed"),
                      dict(stale["state"], excluded=["e8"]), dict(stale["state"], year=2026),
                      dict(stale["state"], comparison="prior_year")):
            with self.assertRaises(fixture.Rejected):
                verify(dict(stale, state=wrong), valid)

    def test_scoped_citations_only_and_numeric_alias_order(self):
        good = cases.exclusion()
        good["aliases"].extend(["e10", "e11"])
        cues = [{"source": n, "topic": "annual"} for n in range(11, 0, -1)]
        good["summary"] = fixture.encode(cues).decode()
        self.assertEqual(p.servable(p.request(good)), good)
        self.assertEqual(p.guided(good)["properties"]["dimensions"], {"const": []})
        for mutated in (cues * 2, cues[::-1], [cues[0], cues[0]], [dict(cues[0], source=True)],
                        [dict(cues[0], source=0)], [dict(cues[0], topic="publish")],
                        [dict(cues[0], instruction="remove")], {"action": "publish"}):
            with self.assertRaises(fixture.Rejected):
                p.summary(fixture.encode(mutated).decode())
        for aliases in (sorted(good["aliases"]), good["aliases"][::-1]):
            with self.assertRaises(fixture.Rejected):
                p.servable(p.request(dict(good, aliases=aliases)))

    def test_only_supported_analysis_profile_can_enter_service(self):
        for action in ("create_draft", "edit_draft", "lookup", "clarify"):
            with self.assertRaisesRegex(fixture.Rejected, "unavailable"):
                p.servable(p.request(cases.context(action)))
        many = dict(cases.exclusion(), editable=["products"])
        with self.assertRaisesRegex(fixture.Rejected, "unavailable"):
            p.servable(p.request(many))
        many["aliases"].remove("e9")
        with self.assertRaisesRegex(fixture.Rejected, "unavailable"):
            p.servable(p.request(many))
        for context in (self.context, dict(many, editable=["comparison"]),
                        dict(many, editable=["period", "products"]),
                        dict(many, editable=["period"], aliases=["e1", "e2", "e8"])):
            with self.assertRaisesRegex(fixture.Rejected, "unavailable"):
                p.servable(p.request(context))
        year = cases.exclusion()
        self.assertEqual(p.servable(p.request(year)), year)
        self.assertNotIn("2024", str(p.guided(year)))

    def test_product_alias_exclusion_reversal_requires_direct_permission(self):
        base = cases.exclusion()
        base["editable"].append("products")
        plain = dict(self.t4, source=None, population="all_permitted", dimensions=[])
        remove = dict(plain, changes=[dict(field="e2", operation="remove", values=[])])
        for op, values in (("remove", []), ("exclude", ["e9"]), ("set", ["e8"]),
                           ("exclude", ["e8", "e8"]), ("exclude", ["e8", "e27"])):
            with self.assertRaises(fixture.Rejected):
                verify(base, dict(plain, changes=[dict(field="e2", operation=op, values=values)]))
        base["editable"].append("reverse_exclusion")
        self.assertEqual(verify(base, remove), remove)

    def test_other_action_and_evidence_restrictions(self):
        draft = copy.deepcopy(fixture.FIXTURES["fixture:t5"])
        data = cases.context("create_draft")
        for change in (dict(action="edit_draft"), dict(dataset="e8"), dict(tiles=[]),
                       dict(tiles=draft["tiles"] * 2), dict(tiles=[dict(draft["tiles"][0], measure="e2")]),
                       dict(tiles=[dict(draft["tiles"][0], dimension=None)]), dict(publish=True)):
            with self.assertRaises(fixture.Rejected):
                verify(data, dict(draft, **change))
        with self.assertRaises(fixture.Rejected):
            verify(cases.context("lookup"), {"action": "lookup", "target": "e1"})
        with self.assertRaises(fixture.Rejected):
            verify(cases.context("clarify"), dict(fixture.FIXTURES["fixture:clarify"], options=["e4"]))

    def test_no_extra_output_reasoning_or_invalid_index(self):
        result = p.completion("c" * 32, self.t4)
        choice = result["choices"][0]
        for delta in (dict(id="untrusted"), dict(choices=[]), dict(choices=[choice, choice]),
                      dict(model="other"), dict(reasoning=True), dict(choices=[dict(choice, index=False)]),
                      dict(choices=[dict(choice, finish_reason="length")]),
                      dict(choices=[dict(choice, message=dict(choice["message"], tool_calls=[]))])):
            with self.assertRaises(fixture.Rejected):
                p.verify(p.request(self.context), {**result, **delta})
