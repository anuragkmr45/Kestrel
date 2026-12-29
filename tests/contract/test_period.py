import unittest
from dataclasses import replace
from uuid import uuid4

from apps.mock_runtime import proposal
from checks.period import VARIANTS, PeriodReplay
from src.kestrel.adapters.inference.projection import project
from src.kestrel.domain.analysis import Base, Explicit
from src.kestrel.domain.plan import SalesPlan, period
from src.kestrel.domain.proposal import BYTE_FIXTURE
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
