import unittest
from dataclasses import replace
from itertools import product
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker

from apps.mock_runtime import proposal
from checks.period import ANNUAL, DECODER, VARIANTS, PeriodReplay, review_sampler
from src.kestrel.adapters.inference.projection import project, year_decoder
from src.kestrel.domain.analysis import Base, Explicit
from src.kestrel.domain.plan import SalesPlan, period
from src.kestrel.domain.proposal import BYTE_FIXTURE, Cue, History, prepare, validate_reply
from src.kestrel.http.contract import decode, encode
from src.kestrel.worker.deterministic import request
from tests.contract.test_projection import second


class PeriodLanguage(unittest.TestCase):
    def setUp(self):
        self.base = Base(uuid4(), uuid4(), 1, SalesPlan(excluded=("F",)), uuid4())

    def simulated(self, phrase):
        body = decode(project(second(), BYTE_FIXTURE).wire)
        user = body["messages"][0]
        doc = decode(user["content"].encode())
        user["content"] = encode(doc | {"request": phrase}).decode()
        return proposal(body)

    def test_year_only(self):
        for year in (2024, 2025):
            for language, phrase in VARIANTS:
                with self.subTest(language=language, year=year):
                    text = phrase.replace("2024", str(year))
                    change = request(self.base, text, None)
                    self.assertEqual(change, Explicit(year=year))
                    prediction = self.simulated(text)
                    self.assertEqual(prediction["period"], period(year))
                    self.assertEqual(prediction["changes"], [])

    def test_unsupported_edits_never_inferred(self):
        for _, text in VARIANTS:
            for bad in (
                text.replace("2024", "2023"),
                text + " Remove my product exclusion.",
                text + "?",
                text.replace("2024", "２０２４"),
                '"' + text + '"',
                text.replace("2024", "2024\u200b"),
                text + "\n",
                text + " और फ़िल्टर हटाएँ।",
            ):
                with self.assertRaises(ValueError):
                    request(self.base, bad, None)
                with self.assertRaises(ValueError):
                    self.simulated(bad)
            for plan in (
                None,
                SalesPlan(population="rank", top_n=5),
                SalesPlan(comparison="prior_year"),
            ):
                with self.assertRaises(ValueError):
                    request(replace(self.base, plan=plan), text, None)

    def test_changed_or_partial_projections_fail(self):
        actual = PeriodReplay()
        packet = second()
        actual.observe(packet)
        with self.assertRaisesRegex(ValueError, "period_projection_drift"):
            actual.verify()
        for _ in range(108):
            actual.observe(packet)
        with self.assertRaisesRegex(ValueError, "period_projection_drift"):
            actual.verify()
        with self.assertRaisesRegex(ValueError, "extra_projection"):
            actual.observe(packet)

    def test_distinct_annual_sampler_leaves_both_directions_to_intent_validation(self):
        for wrong in (DECODER, ANNUAL.upper(), None, ANNUAL + "\n"):
            with self.assertRaisesRegex(ValueError, "sampler_drift"):
                review_sampler(wrong)
        sampling = Draft202012Validator(review_sampler(ANNUAL), format_checker=FormatChecker())
        original = second()
        prior = original.binding.evidence
        base = replace(prior.base, version=2, plan=SalesPlan(year=2024, excluded=("F",)))
        reverse = prepare(
            replace(
                original.binding,
                evidence=replace(prior, base=base),
                request=Explicit(year=2025),
                utterance="Keep these filters for 2025.",
            ),
            BYTE_FIXTURE,
            History((Cue(2, "annual"), Cue(1, "annual"))),
        )
        self.assertEqual(year_decoder(original), year_decoder(reverse))
        renderer = Draft202012Validator(year_decoder(original), format_checker=FormatChecker())
        sample = proposal(decode(project(original, BYTE_FIXTURE).wire))
        for prompt in (original, reverse):
            allowed = accepted = 0
            for start, end, mode, compare, count in product(
                (2024, 2025),
                (2025, 2026),
                ("inherit", "fixed", "rank", "all_permitted"),
                ("inherit", "none", "prior_year"),
                (None, 1),
            ):
                raw = sample | {
                    "period": {"start": f"{start}-01-01", "end_exclusive": f"{end}-01-01"},
                    "population": mode,
                    "comparison": compare,
                    "top_n": count,
                }
                self.assertTrue(renderer.is_valid(raw))
                valid = (
                    end == start + 1
                    and mode in ("inherit", "all_permitted")
                    and compare in ("inherit", "none")
                    and count is None
                )
                self.assertEqual(sampling.is_valid(raw), valid)
                allowed += valid
                if valid and start == prompt.binding.request.year:
                    plan = validate_reply(prompt, prompt.binding, encode(raw), BYTE_FIXTURE)
                    self.assertEqual(plan, SalesPlan(year=start, excluded=("F",)))
                    accepted += 1
                else:
                    with self.assertRaises(ValueError):
                        validate_reply(prompt, prompt.binding, encode(raw), BYTE_FIXTURE)
            self.assertEqual((allowed, accepted), (8, 4))
