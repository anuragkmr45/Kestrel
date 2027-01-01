import unittest
from unittest.mock import patch

from deploy.windows import development_cases as cases, fixture, proposal, qualification_case as control


class MacProjection(unittest.TestCase):
    def test_decoder_matches_mac_byte_pin_without_target_dates(self):
        context = cases.exclusion()
        context["aliases"] = ["e1", "e2", "e6", "e7", "e8"]
        grammar = proposal.guided(context)
        raw = fixture.encode(grammar) + b"\n"
        self.assertEqual(control.validate(raw, "decoder"), grammar)
        self.assertNotIn(b"2024", raw)
        self.assertNotIn(b"2025", raw)
        with self.assertRaisesRegex(ValueError, "fixture_identity"):
            control.validate(raw[:-1], "decoder")
        with self.assertRaisesRegex(ValueError, "fixture_identity"):
            control.validate(raw, "adapter")

    def test_no_untrusted_mac_blob_or_unbounded_read(self):
        with patch("deploy.windows.coordination.git", side_effect=(b"", b"100000")) as peer:
            with self.assertRaisesRegex(ValueError, "fixture_size"):
                control.read()
            self.assertEqual(peer.call_count, 2)
        with patch("deploy.windows.coordination.git", side_effect=(b"", b"2", b"{}")):
            with self.assertRaisesRegex(ValueError, "fixture_identity"):
                control.read()

    def test_semantic_reference_scoring_is_separate_from_shape(self):
        prior = fixture.FIXTURES["fixture:t4"]
        self.assertFalse(control.assess(prior))
        year = dict(prior, dimensions=[], population="all_permitted", source=None)
        self.assertTrue(control.assess(year))
        self.assertFalse(control.assess(dict(year, publish=True)))
        self.assertFalse(control.assess({k: v for k, v in year.items() if k != "source"}))
        self.assertTrue(control.assess(dict(year, population="inherit", comparison="inherit")))
        self.assertFalse(control.assess(dict(year, changes=[{"operation": "remove"}])))
        self.assertFalse(control.assess(dict(year, comparison="prior_year")))
        self.assertFalse(control.assess(dict(year, period={"start": "2025-01-01", "end_exclusive": "2026-01-01"})))

    def test_measurement_projection_rejects_records_and_payloads(self):
        row = dict(rendered=400, decoder=120, reference_tokens=40, reserve=2048,
                   template_overhead=10, instructions_and_state=100, schema=150, recent_and_summary=140)
        self.assertEqual(control.report(row), row)
        for invalid in (dict(row, reserve=True), dict(row, reserve=2500), dict(row, rendered=6145),
                        dict(row, raw="sensitive"), dict(row, schema=2049), dict(row, recent_and_summary=811)):
            with self.assertRaises(ValueError):
                control.report(invalid)
