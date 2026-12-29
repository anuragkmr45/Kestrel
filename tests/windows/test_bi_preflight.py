"""K27 placement is advisory, with separate Windows and WSL2 limits."""
from datetime import UTC, datetime
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest

from deploy.windows import bi_preflight as bi


NOW = datetime(2026, 12, 29, 12, 30, tzinfo=UTC)


class Placement(unittest.TestCase):
    def setUp(self):
        self.guest = dict(os="linux", arch="amd64", cpus=16, memory_bytes=16 * 1024**3, kernel="WSL2")
        self.host = dict(schema=1, observed_utc="2026-12-29T12:30:00Z", ram_gib=32, threads=16,
                         available_gib=8, free_gib=180, engine=self.guest, desktop_wsl2=True,
                         unrelated="do not record")
        self.peaks = dict(measured_utc="2026-12-29T12:20:00Z", resident_4b=True,
                          model_revision=bi.readiness.RUNTIME["models"]["primary"]["revision"],
                          runtime=bi.readiness.RUNTIME["image"],
                          superset=bi.offline_manifest.bi_spec()["images"][0]["origin"],
                          guest_memory_bytes=self.guest["memory_bytes"], guest_cpus=16,
                          host_min_available_mib=6144, host_margin_mib=2048, guest_margin_mib=1024,
                          guest_peak_used_mib=11264, bi_peak_mib=4096,
                          cpu_min_available_millicores=1500, bi_peak_millicores=1500,
                          bi_storage_mib=512, transfer_mib=1024, pending_other_storage_mib=0)

    def test_inventory_alone_cannot_accept_placement(self):
        result = bi.estimate(self.host, now=NOW)
        self.assertEqual(result["reasons"], ["missing_residency_and_bi_peaks"])
        self.assertEqual(result["placement"], "hold")
        self.assertFalse(result["qualified"])
        self.assertEqual(result["storage_floor_mib"], 70 * 1024)
        self.assertNotIn("do not record", json.dumps(result))

    def test_boundary_fit_is_only_a_candidate(self):
        result = bi.estimate(self.host, self.peaks, now=NOW)
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["placement"], "candidate_for_joint_test")
        self.assertFalse(result["qualified"])
        self.assertEqual(result["host_slack_mib"], 0)
        self.assertEqual(result["guest_slack_mib"], 0)
        self.assertEqual(result["cpu_slack_millicores"], 0)

    def test_each_resource_is_independent(self):
        for delta, reason in (({"guest_peak_used_mib": 11265}, "guest_slack_mib"),
                              ({"host_min_available_mib": 6143}, "host_slack_mib"),
                              ({"bi_peak_millicores": 1501}, "cpu_slack_millicores"),
                              ({"transfer_mib": 151 * 1024}, "storage"),
                              ({"pending_other_storage_mib": 110 * 1024}, "storage")):
            with self.subTest(reason=reason):
                result = bi.estimate(self.host, self.peaks | delta, now=NOW)
                self.assertEqual(result["reasons"], ["insufficient_" + reason])
                self.assertEqual(result["placement"], "hold")
        result = bi.estimate(self.host | {"available_gib": 6}, self.peaks, now=NOW)
        self.assertLess(result["host_slack_mib"], 0)  # Protect rounded observations at the margin.
        result = bi.estimate(self.host | {"free_gib": 69}, now=NOW)
        self.assertIn("insufficient_storage", result["reasons"])

    def test_measured_profile_is_bound_and_fresh(self):
        for delta in ({"measured_utc": "2026-12-29T12:19:59Z"}, {"measured_utc": "2026-12-29T12:30:01Z"},
                      {"resident_4b": 1}, {"model_revision": "other"}, {"runtime": "other"},
                      {"superset": "unknown"}, {"guest_memory_bytes": 8 * 1024**3},
                      {"guest_cpus": 8}, {"unexpected": "private"}):
            with self.subTest(changed=list(delta)):
                with self.assertRaises(ValueError):
                    bi.estimate(self.host, self.peaks | delta, now=NOW)
        for key in self.peaks:
            with self.assertRaises(ValueError):
                bi.estimate(self.host, {k: v for k, v in self.peaks.items() if k != key}, now=NOW)

    def test_invalid_resources_and_host(self):
        for value in (0, -5, 1.0, True, None, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                bi.estimate(self.host, self.peaks | {"guest_margin_mib": value}, now=NOW)
        for delta in ({"schema": True}, {"available_gib": 60}, {"ram_gib": 1}, {"engine": {}},
                      {"desktop_wsl2": False}, {"free_gib": float("nan")}, {"threads": 0},
                      {"observed_utc": "old"}, {"observed_utc": "2026-12-29T12:19:59Z"},
                      {"engine": self.guest | {"arch": "arm64"}}):
            with self.assertRaises(ValueError):
                bi.estimate(self.host | delta, self.peaks, now=NOW)

    def test_duplicate_oversize_or_private_error_is_bounded(self):
        for raw in (b'{"schema":1,"schema":2}', b" " * 65537):
            with self.assertRaises(ValueError):
                bi.read_bounded(io.BytesIO(raw))
        proc = subprocess.run([sys.executable, "-B", "-m", "deploy.windows.bi_preflight"],
                              cwd=Path(__file__).resolve().parents[2], input=b"private test marker",
                              timeout=10, capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)["placement"], "hold")
        self.assertNotIn(b"private test marker", proc.stdout + proc.stderr)
