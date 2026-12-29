"""No timer or machine dependency. R14 holds missing or crossing observations."""

import unittest
from copy import deepcopy

from scripts.validation.host_cpu import clean, cpu_stage, cpu_wave

BASE = {
    "count": 4,
    "span_us": 500_000,
    "points": [[10, 50, 0, 0], [250_000, 250_050, 120, 1000], [499_600, 499_700, 570, 2000]],
    "missing": False,
}


class CPU(unittest.TestCase):
    def test_weight_by_observed_ticks_not_by_number_of_waves(self):
        short = BASE | {"span_us": 250_100, "points": BASE["points"][:2]}
        self.assertEqual(cpu_wave(BASE, 500)["intervals"], 2)
        self.assertEqual(
            cpu_stage([{"wall_ms": 500, "host_cpu": BASE}, {"wall_ms": 250, "host_cpu": short}]),
            {"intervals": 3, "busy_bp": 2300, "peak_bp": 4500},
        )

    def test_detect_crossing_stale_or_impossible_measurements(self):
        for index, column, value in (
            (0, 0, -1),
            (0, 2, 1),
            (1, 0, 20),
            (1, 1, 310_000),
            (2, 1, 500_001),
            (2, 2, 110),
            (2, 2, 1121),
            (2, 3, 1000),
            (2, 3, 2400),
            (2, 2, True),
        ):
            raw = deepcopy(BASE)
            raw["points"][index][column] = value
            with self.subTest(index=index, column=column, value=value), self.assertRaises(RuntimeError):
                cpu_wave(raw, 500)
        with self.assertRaises(RuntimeError):
            cpu_wave(BASE, 499)

    def test_no_missing_or_extra_data(self):
        for change in (
            {"missing": True},
            {"missing": 0},
            {"count": False},
            {"count": 0},
            {"points": BASE["points"][:1]},
            {"points": BASE["points"] * 161},
            {"detail": "do not retain"},
        ):
            with self.assertRaises(RuntimeError):
                cpu_wave(BASE | change, 500)
        self.assertIsNone(clean({"other": 3}))
        self.assertIsNone(clean(BASE | {"points": [["private"]]}))
        with self.assertRaises(RuntimeError):
            cpu_stage([{"wall_ms": 500}])
        with self.assertRaises(RuntimeError):
            cpu_stage([])
