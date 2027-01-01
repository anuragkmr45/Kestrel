"""R14. Recompute a sealed, deterministic four-stage workload without host services."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.validation.compose_load import write
from scripts.validation.host_cpu import PROFILE, cpu_stage
from scripts.validation.load_report import (
    CASES,
    KINDS,
    MOCK,
    PAIRED,
    ROLES,
    STAGES,
    read_series,
    summary,
    verify_position,
)
from scripts.validation.load_score import Audit
from tests.contract.test_host_cpu import BASE
from tests.contract.test_load_score import sample, verify


def successful():
    row, control = sample()
    return verify(Audit(1), row, control)["positions"][0]


class Reports(unittest.TestCase):
    def test_no_substitution_across_slots(self):
        row = successful()
        seen = set()
        verify_position("T1", row, 1, seen, wall_ms=500)
        with self.assertRaises(RuntimeError):
            verify_position("T1", row, 1, seen, wall_ms=500)
        for name, change in (
            ("verified", 1),
            ("submission_ref", None),
            ("answered", True),
            ("admitted", False),
            ("first_ms", 701),
            ("queue_ms", -1),
            ("render_ms", 300),
            ("http", 503),
            ("status", "timeout"),
            ("customer_data", "unexpected"),
            ("generation_ms", 99),
            ("stages_ms", {}),
        ):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                verify_position("T1", row | {name: change}, 1, set(), wall_ms=500)

    def test_simulation_requires_separate_measurement(self):
        row = successful()
        row.update(answered=1, transports=2)
        row["stages_ms"].update(dict.fromkeys(MOCK, 37))
        for bad in (None, True, -1):
            with self.assertRaises(RuntimeError):
                verify_position("simulation", row | {"generation_ms": bad}, 1, set(), wall_ms=500)
        verify_position("simulation", row | {"generation_ms": 44}, 1, set(), wall_ms=500)

    def test_complete_series_must_match_and_remain_sealed(self):
        self.series(measured=False)

    def test_replay_host_counts_and_prohibit_cpu_downgrade(self):
        self.series(measured=True)

    def test_wait_within_host_span_on_sealed_readback(self):
        self.series(measured=True, duration=500)
        with self.assertRaisesRegex(RuntimeError, "trace clocks"):
            self.series(measured=True, duration=501)

    def test_paired_stop_must_match_recomputed_breach(self):
        stopped = self.series(measured=True, stages=(1,), breach=1)
        pin, rows = read_series(stopped, paired=True, stages=(1,))
        self.assertEqual(rows[0][1]["simple"]["decision"], "breach")
        self.assertEqual(len(pin), 64)
        for switches in ({}, {"paired": True}, {"stages": (1,)}, {"paired": True, "stages": (True,)}):
            with self.assertRaises(RuntimeError):
                read_series(stopped, **switches)
        with self.assertRaisesRegex(RuntimeError, "unexplained stop"):
            read_series(self.series(measured=True, stages=(1,)), paired=True, stages=(1,))
        with self.assertRaisesRegex(RuntimeError, "growth after breach"):
            read_series(self.series(measured=True, stages=(1, 5), breach=1), paired=True, stages=(1, 5))

    def series(self, *, measured, duration=370, stages=None, breach=None):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        baseline = {"free_percent": 70, "free_disk_mib": 29000, "swap_mib": 40}
        setup = {"users": STAGES, "cases": CASES, "baseline": baseline}
        if measured:
            setup["cpu_profile"] = PROFILE
        if stages:
            setup["route"] = "paired-qa"
        write(folder, "series.json", setup)
        for users in stages or STAGES:
            n = users * len(CASES)
            waves = []
            for case in CASES:
                slow = breach == users and case == "T1"
                positions = []
                for pos in range(1, users + 1):
                    row = successful()
                    row["position"] = pos
                    row["awaited_ms"] = duration
                    if slow:
                        row.update(response_ms=4990, render_ms=10, complete_ms=5000, awaited_ms=5000)
                    if case == "simulation":
                        row.update(answered=1, transports=2, generation_ms=27)
                        row["stages_ms"].update(dict.fromkeys(PAIRED if stages else MOCK, 15))
                    positions.append(row)
                wave = {
                    "case": case,
                    "class": KINDS[case],
                    "positions": positions,
                    "wall_ms": 5000 if slow else 500,
                    "services": {
                        k: {
                            "peak_bytes": 2048,
                            "maximum_bytes": 4096,
                            "swap_bytes": 0,
                            "end_bytes": 1024,
                        }
                        for k in ROLES
                        if not stages or k != "mock"
                    },
                    "warehouse": {"temp_bytes": 0},
                    "host": baseline,
                }
                if measured:
                    wave["host_cpu"] = BASE
                    if slow:
                        wave["host_cpu"] = {
                            "count": 4,
                            "span_us": 5_000_000,
                            "missing": False,
                            "points": [[i * 500_000, i * 500_000, 100 * i, 2000 * i] for i in range(11)],
                        }
                waves.append(wave)
                write(folder, f"u{users}-{case}.json", wave)
            result = {
                "classes": summary(users, waves),
                "intact": True,
                "route": "paired-qa" if stages else "cpu-mock",
                "users": users,
                "accepted": users != breach,
                "counts": [n] * 6 + [users * 2, 0] + [n] * 3,
                "host_after": baseline,
            }
            if measured:
                result["host_cpu"] = cpu_stage(waves)
            write(folder, f"u{users}-summary.json", result)
        if stages:
            return folder
        pin, output = read_series(folder)
        self.assertEqual(len(output), 4)
        if measured:
            totals = []
            self.assertEqual(read_series(folder, pin, require_host=True, cpu_rows=totals)[1], output)
            self.assertEqual([cpu["intervals"] for _, cpu in totals], [12] * 4)
        else:
            with self.assertRaises(RuntimeError):
                read_series(folder, pin, require_host=True)
        self.assertEqual(read_series(folder, pin)[1], output)
        with self.assertRaises(RuntimeError):
            read_series(folder, "0" * 64)
        file = folder / "u20-summary.json"
        file.chmod(0o600)
        with self.assertRaises(RuntimeError):
            read_series(folder)
        file.unlink()
        with self.assertRaises(RuntimeError):
            read_series(folder)
        changed = deepcopy(result)
        changed["classes"]["standard"]["timings"]["service_ms"]["p95_ms"] -= 1
        write(folder, file.name, changed)
        with self.assertRaisesRegex(RuntimeError, "summary mismatch"):
            read_series(folder)
