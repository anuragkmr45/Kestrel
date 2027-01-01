"""Windows-host source and protocol review. Actual tokenizer controls are separate."""
import ast
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest import TestCase

from jsonschema import Draft202012Validator

from deploy.windows import alias_context_v4 as v4, alias_context_v5 as v5, dynamic_plan as plan, fixture
from tests.windows.test_runtime_worker import Counter
from native_cases import (answer, base, body_pressure, collision, column, inner, maximum,
                          metric, positive_cases, replaced, wrap)


class NativeReview(TestCase):
    def test_sampler_rechecks_both_alias_maps_and_rejects_changed_binding(self):
        payload = positive_cases()[2][1]
        job = plan.prepare(Counter(), payload)
        spec = plan.sampler(job)
        self.assertEqual(spec, job.schema)
        self.assertIsNot(spec, job.schema)
        changed = replace(job, metric_aliases={})
        with self.assertRaises(fixture.Rejected):
            plan.sampler(changed)

    def test_original_question_and_canonical_ids_survive_all_versions_and_renames(self):
        for name, payload, expected in positive_cases():
            with self.subTest(case=name):
                before = deepcopy(payload)
                context = plan.parse(payload)
                job = plan.prepare(Counter(), payload)
                self.assertEqual(plan.sampler(job), job.schema)
                self.assertEqual(context["question"], job.context["question"])
                self.assertEqual(payload, before)
                scope = plan.Scope(context, field_aliases=job.field_aliases, metric_aliases=job.metric_aliases)
                self.assertEqual(plan.validate(deepcopy(expected), scope), expected)
                self.assertTrue(Draft202012Validator(job.schema).is_valid(expected))
                for ref in expected["measures"]:
                    authorized = {item["id"] for kind in ("tables", "columns", "metrics")
                                  for item in context[kind]}
                    self.assertIn(ref["ref"], authorized)
                    if ref["ref"] in {item["id"] for item in context["tables"]}:
                        self.assertEqual(ref["aggregate"], "count")

    def test_column_and_metric_collisions_remain_ambiguous(self):
        payload = collision()
        job = plan.prepare(Counter(), payload)
        self.assertEqual(job.metric_aliases, {"settled reading": ["m1", "m2"]})
        self.assertEqual(plan.sampler(job), job.schema)
        scope = plan.Scope(job.context, field_aliases=job.field_aliases, metric_aliases=job.metric_aliases)
        self.assertFalse(list(plan.query_shapes(scope)))
        for candidate in (answer(), answer("m2")):
            with self.assertRaises(fixture.Rejected):
                plan.validate(candidate, scope)
        context = base()
        context["columns"].append(context["columns"][1] | {"id": "c4", "name": "alternate_extent"})
        context["question"] = "Minimum gauge level"
        job = plan.prepare(Counter(), wrap(context, [column(), column(key="c4")], version=4))
        self.assertEqual(job.field_aliases, {"gauge level": ["c2", "c4"]})
        self.assertFalse(list(plan.query_shapes(plan.Scope(job.context, field_aliases=job.field_aliases))))

    def test_v5_shape_unknown_fields_and_versions_are_strict(self):
        payload = wrap(base(), metrics=[metric()])
        envelope = inner(payload)
        mutations = [envelope | {"version": v} for v in (3, 4, 5.0, True, "5", None)]
        mutations += [envelope | {"extra": 1}, {k: v for k, v in envelope.items() if k != "metric_aliases"}]
        mutations += [envelope | {"base_v4": dict(envelope["base_v4"], version=v)} for v in (3, 4.0, True)]
        mutations += [envelope | {"base_v4": envelope["base_v4"]["context"]},
                      envelope | {"metric_aliases": {}}, envelope | {"base_v4": []}]
        for changed in mutations:
            with self.subTest(change=changed.get("version")), self.assertRaises(fixture.Rejected):
                plan.parse(replaced(payload, changed))

    def test_alias_authority_provenance_identity_and_label_negatives(self):
        for rows in ([metric(key="m99")], [metric() | {"sql": "unapproved"}],
                     [metric() | {"provenance": "inferred"}], [metric() | {"metric": True}]):
            payload = wrap(base(), metrics=rows)
            with self.assertRaises(fixture.Rejected):
                plan.parse(payload)
        for label in (None, True, 12, "", "sum", "averaged", "q" * 65, "bad.label", "bad<label>"):
            with self.subTest(label=label), self.assertRaises(fixture.Rejected):
                plan.parse(wrap(base(), metrics=[metric(label)]))
        for rows in ([metric(), metric()], [metric("registered reading")]):
            with self.assertRaises(fixture.Rejected):
                plan.parse(wrap(base(), metrics=rows))

    def test_stale_binding_and_internal_v3_alias_injection_are_held(self):
        payload = wrap(base(), [column()], [metric()])
        with self.assertRaises(fixture.Rejected):
            v5.parse(inner(payload), expected_snapshot="retired-snapshot")
        with self.assertRaises(fixture.Rejected):
            v4.parse(inner(payload)["base_v4"], expected_snapshot="retired-snapshot")
        for name in ("field_aliases", "metric_aliases", "aliases"):
            context = base() | {name: {"bad": ["m1"]}}
            with self.assertRaises(fixture.Rejected):
                plan.parse(wrap(context, version=3))

    def test_maximum_relevant_alias_counts_and_one_above_are_separate_from_tokens(self):
        payload = maximum()
        envelope = inner(payload)
        context, columns, metrics = v5.parse(envelope, expected_snapshot="sample-1")
        self.assertEqual(sum(map(len, columns.values())), 96)
        self.assertEqual(sum(map(len, metrics.values())), 48)
        self.assertEqual(context["question"], envelope["base_v4"]["context"]["question"])
        for target, row in (("metric_aliases", metric("one extra")), ("column_aliases", column("one extra", "c3"))):
            changed = deepcopy(envelope)
            (changed if target == "metric_aliases" else changed["base_v4"])[target].append(row)
            with self.assertRaises(fixture.Rejected):
                plan.parse(replaced(payload, changed))

    def test_wrong_operations_forged_identifiers_and_changed_schema_are_held(self):
        for name, payload, expected in positive_cases():
            with self.subTest(case=name):
                job = plan.prepare(Counter(), payload)
                scope = plan.Scope(job.context, field_aliases=job.field_aliases, metric_aliases=job.metric_aliases)
                bad = deepcopy(expected)
                bad["measures"][0]["aggregate"] = "avg" if expected["measures"][0]["aggregate"] == "metric" else "metric"
                for changed in (bad, expected | {"source": "t999"}, expected | {"dimensions": ["c99"]}):
                    with self.assertRaises(fixture.Rejected):
                        plan.validate(changed, scope)

    def test_inner_bytes_and_outer_bytes_are_independent_caps(self):
        payload = wrap(base(), metrics=[metric()])
        content = payload["messages"][0]["content"]
        size = len(content.encode())
        padded = deepcopy(payload)
        padded["messages"][0]["content"] = content + " " * (24000 - size)
        self.assertLessEqual(len(fixture.encode(padded)), 32768)
        self.assertEqual(plan.parse(padded)["question"], base()["question"])
        padded["messages"][0]["content"] += " "
        with self.assertRaises(fixture.Rejected):
            plan.parse(padded)
        pressure = body_pressure()
        self.assertLessEqual(len(pressure["messages"][0]["content"].encode()), 24000)
        self.assertGreater(len(fixture.encode(pressure)), 32768)
        with self.assertRaises(fixture.Rejected):
            plan.parse(pressure)

    def test_staged_module_inventory_includes_every_policy_dependency(self):
        for module in ("resident", "schema_probe"):
            tree = ast.parse(Path("deploy/windows/" + module + ".py").read_text())
            words = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
                     and type(node.value) is str}
            for name in ("alias_context_v4", "alias_context_v5"):
                self.assertTrue(name in words or "deploy/windows/" + name + ".py" in words)
