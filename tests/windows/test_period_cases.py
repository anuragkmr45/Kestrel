"""Synthetic, independently pinned period fixtures. No holdout or peer repository required."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import unittest
from unittest.mock import patch

from deploy.windows import development_cases, fixture, period_cases as cases, proposal, runtime_worker as worker, schema_probe


def control():
    initial = development_cases.exclusion()
    initial["request"] = "Keep these " + "conditions for " + str(2024) + "."
    initial["aliases"] = ["e1", "e2", "e6", "e7", "e8"]
    initial["summary"] = fixture.encode([dict(source=1, topic="annual")]).decode()
    return proposal.request(initial)


def expected(year):
    return dict(fixture.FIXTURES["fixture:t4"], population="all_permitted", source=None,
                dimensions=[], period=cases.calendar(year))


def report():
    return dict(freeze=cases.FROZEN, mode="cpu_reference", families=1, history_calls=99, translations=10,
                rendered=[400] * 109, peak_recent=138, reference_matches=109,
                wrong_year_detected=109, invalid_outputs_rejected=10, output_reserve=2048)


class Projection(unittest.TestCase):
    def setUp(self):
        self.packet = control()
        pin = sha256(fixture.encode(self.packet) + b"\n").hexdigest()
        self.enterContext(patch.dict(cases.seed.HASHES, {"adapter": pin}))
        self.frames = list(cases.examples(self.packet))

    def test_ordered_cases_language_counts_and_protected_cues(self):
        self.assertEqual(len(self.frames), 109)
        self.assertEqual(Counter(r.language for r in self.frames[99:]), {"en": 7, "hi_en": 2, "hi": 1})
        self.assertEqual(self.frames[0].payload, self.packet)
        self.assertEqual(len({fixture.encode(r.payload) for r in self.frames[99:]}), 10)
        for n, frame in enumerate(self.frames[:99], start=2):
            context = proposal.servable(frame.payload)
            self.assertEqual(frame.position, n)
            self.assertEqual(frame.target, 2025 if n % 2 else 2024)
            self.assertNotEqual(context["state"]["year"], frame.target)
            self.assertEqual(context["state"]["excluded"], ["e8"])
            self.assertEqual(context["editable"], ["period"])
            cues = proposal.summary(context["summary"])
            self.assertTrue(1 <= len(cues) <= 11 and all(cue["source"] < n for cue in cues))
            self.assertEqual(cases.misses(frame, expected(frame.target)), ())
            self.assertEqual(cases.misses(frame, expected(context["state"]["year"])), ("period",))
            self.assertEqual(cases.misses(frame, dict(expected(frame.target), population="inherit",
                                                       comparison="inherit")), ())
        self.assertNotIn("conditions", repr(self.frames))

    def test_mask_is_detached_target_independent_and_never_replaces_the_renderer(self):
        for frame in self.frames:
            context = proposal.servable(frame.payload)
            schema = proposal.guided(context)
            original = fixture.encode(schema)
            self.assertEqual(sha256(original + b"\n").hexdigest(), cases.seed.HASHES["decoder"])
            job = proposal.Job(context, 2048, [], schema, {})
            spec = worker.sampler_schema(job)
            self.assertEqual(sha256(fixture.encode(spec)).hexdigest(), cases.ANNUAL_MASK)
            fields = spec["properties"]
            periods = fields["period"]["anyOf"]
            self.assertEqual([{k: v["const"] for k, v in p["properties"].items()} for p in periods],
                             [cases.calendar(2024), cases.calendar(2025)])
            self.assertEqual(fields["population"], {"enum": ["inherit", "all_permitted"]})
            self.assertEqual(fields["comparison"], {"enum": ["none", "inherit"]})
            self.assertEqual(fields["top_n"], {"enum": [None]})
            fields["dimensions"]["const"].append("e2")
            self.assertEqual(fixture.encode(job.schema), original)

    def test_no_target_in_mask_and_no_credit_for_opposite_period(self):
        for frame in self.frames[:2]:
            for year in (2024, 2025):
                for population in ("all_permitted", "inherit"):
                    for comparison in ("none", "inherit"):
                        candidate = dict(expected(year), population=population, comparison=comparison)
                        self.assertEqual(cases.misses(frame, candidate), () if year == frame.target else ("period",))
                bad = dict(expected(year), period=dict(cases.calendar(year), end_exclusive="2025-06-01"))
                with self.assertRaises(fixture.Rejected):
                    cases.misses(frame, bad)

    def test_changed_decoder_is_held_and_other_actions_keep_their_original_grammar(self):
        base = proposal.servable(self.packet)
        edited = proposal.guided(base)
        edited["additionalProperties"] = True
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            worker.sampler_schema(proposal.Job(base, 2048, [], edited, {}))
        original = proposal.guided(base)
        with patch.object(worker, "PERIODS", worker.PERIODS[:1]), self.assertRaisesRegex(RuntimeError, "unavailable"):
            worker.sampler_schema(proposal.Job(base, 2048, [], original, {}))
        for _, context, _ in development_cases.controls():
            if not proposal.year_only(context):
                schema = proposal.guided(context)
                copy = worker.sampler_schema(proposal.Job(context, 2048, [], schema, {}))
                self.assertEqual(copy, schema)
                self.assertIsNot(copy["properties"], schema["properties"])

    def test_freeze_detects_omission_reorder_language_or_state_change(self):
        pin = cases.digest(self.frames)
        with patch.object(cases, "FROZEN", pin):
            self.assertEqual(cases.frozen(self.packet), tuple(self.frames))
            modified = deepcopy(self.packet)
            modified["max_tokens"] = 1
            with self.assertRaises(ValueError):
                cases.frozen(modified)
        self.assertNotEqual(pin, cases.digest(self.frames[::-1]))
        self.assertNotEqual(pin, cases.digest(self.frames[:-1]))
        self.assertNotEqual(pin, cases.digest([replace(self.frames[0], language="hi"), *self.frames[1:]]))
        with patch.object(cases, "FROZEN", "0" * 64), self.assertRaisesRegex(ValueError, "drift"):
            cases.frozen(self.packet)

    def test_wrong_fields_numeric_claims_untrusted_summary_or_extra_alias(self):
        frame = self.frames[0]
        for delta in cases.adverse(expected(2024)):
            with self.assertRaises(fixture.Rejected):
                cases.misses(frame, delta)
        for patch_values in ({"summary": fixture.encode([dict(source=1, topic="publish")]).decode()},
                             {"aliases": ["e1", "e2", "e6", "e7", "unknown"]},
                             {"editable": ["products"]}):
            context = proposal.servable(frame.payload)
            payload = proposal.request(dict(context, **patch_values))
            with self.assertRaises(fixture.Rejected):
                cases.misses(replace(frame, payload=payload), expected(2024))

    def test_only_exact_non_live_measurement_allowed(self):
        value = report()
        pin = sha256(fixture.encode(value["rendered"])).hexdigest()
        with patch.object(cases, "TOKEN_COUNTS", pin):
            self.assertEqual(cases.report(value), value)
            for change in (dict(mode="live"), dict(freeze="wrong"), dict(families=True), dict(peak_recent=811),
                           dict(extra="x"), dict(rendered=[400] * 108), dict(rendered=[400] * 108 + [401]),
                           dict(rendered=[400] * 108 + [6145]), dict(peak_recent=137), dict(output_reserve=1024),
                           dict(history_calls=100), dict(wrong_year_detected=108)):
                with self.assertRaises(ValueError):
                    cases.report(value | change)
        with patch.object(schema_probe.gpu_kit, "inspect_local") as inspector:
            for args in (dict(limits=True), dict(paired=True)):
                with self.assertRaisesRegex(ValueError, "single_check"):
                    schema_probe.run(history=True, **args)
            inspector.assert_not_called()
