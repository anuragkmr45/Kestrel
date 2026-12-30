"""K25 keeps the local application and served projection independently pinned."""

from dataclasses import replace
from unittest import TestCase

from checks.positive_meter import Preflight
from tests.contract.test_projection import second


class PreflightChecks(TestCase):
    def test_no_measured_admission_from_an_index_or_incomplete_capture(self):
        for index in (0, True, 11, 1.0, "P01", 1, 10):
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "positive_meter_drift"):
                Preflight().meter(index)
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "positive_meter_drift"):
                Preflight().request_digest(index)

    def test_changed_local_measurement_stops_even_with_unchanged_request(self):
        capture = Preflight()
        issued = second()
        with self.assertRaisesRegex(ValueError, "positive_meter_drift"):
            capture.project(replace(issued, input_tokens=issued.input_tokens + 1))
        with self.assertRaisesRegex(ValueError, "positive_meter_drift"):
            capture.project(issued)

    def test_no_partial_or_substituted_evidence(self):
        issued = second()
        for size in (0, 1, 9, 10):
            with self.subTest(size=size):
                capture = Preflight()
                for _ in range(size):
                    capture.project(issued)
                with self.assertRaisesRegex(ValueError, "positive_meter_drift"):
                    capture.verify()
