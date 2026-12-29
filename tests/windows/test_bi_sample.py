"""Independent counter arithmetic. No GPU, Docker, Windows privileges or LAN needed."""
import subprocess
import unittest
from unittest.mock import patch

from deploy.windows import bi_sample as probe
from deploy.windows.bi_sample import MIB


class Observer(unittest.TestCase):
    def setUp(self):
        self.windows = [(0, 8, 100, 20, 100 * MIB, 20 * MIB),
                        (1000, 8, 103, 21, 100 * MIB, 18 * MIB + 1)]
        self.linux = [(10, 4, 100, 30, 48 * MIB, 12 * MIB),
                      (1030, 4, 110, 35, 48 * MIB, 11 * MIB - 1)]
        self.gpu = [(20475, 16000, 7), (20475, 16100, 30)]
        self.engine = (4, 48 * MIB)

    def test_conservative_separate_host_guest_and_device(self):
        report = probe.summarize(self.windows, self.linux, self.gpu, self.engine)
        self.assertEqual(report["cpu_min_available_millicores"], 2000)
        self.assertEqual(report["host_min_available_mib"], 18)
        self.assertEqual(report["guest_peak_used_mib"], 38)
        self.assertEqual(report["gpu_min_free_mib"], 16000)
        self.assertEqual(report["gpu_peak_busy_pct"], 30)
        self.assertEqual(report["max_interval_ms"], 1020)
        self.assertFalse(report["residency_verified"] or report["qualified"])
        self.assertEqual(report["placement"], "hold")
        self.assertNotIn("resident_4b", report)
        self.assertEqual(probe.capacity(self.windows)[0], 2666)

    def test_peak_over_multiple_intervals_including_zero_spare(self):
        self.windows.append((2100, 8, 109, 21, 100 * MIB, 20 * MIB))
        self.assertEqual(probe.capacity(self.windows), (0, 18, 82, 1100))

    def test_reject_missing_reset_stalled_inconsistent_or_delayed_samples(self):
        for field, value in ((0, 0), (0, 2501), (1, 16), (2, 99), (2, 100), (3, 19),
                             (3, 24), (4, 110 * MIB), (5, -1), (5, 101 * MIB), (5, True)):
            row = list(self.windows[-1])
            row[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                probe.capacity([self.windows[0], row])
        for partial in ([], self.windows[:1], [self.windows[0], ()]):
            with self.assertRaises(ValueError):
                probe.capacity(partial)

    def test_reject_guest_changed_or_gpu_missing(self):
        for machine, gpu in (((8, 48 * MIB), self.gpu), ((4, 80 * MIB), self.gpu),
                             (self.engine, []), (self.engine, [self.gpu[0], (10, 5, 0)]),
                             (self.engine, [(20, 21, 1)] * 2), (self.engine, [(20, 5, 101)] * 2)):
            with self.assertRaises(ValueError):
                probe.summarize(self.windows, self.linux, gpu, machine)

    def test_guest_is_bounded_pinned_and_offline(self):
        with patch.object(probe, "run", return_value="0 4 2 1 8 4\n1000 4 4 2 8 3") as launch:
            self.assertEqual(len(probe.guest(1)), 2)
            args, timeout = launch.call_args.args
            self.assertEqual(timeout, 16)
            for required in (probe.offline.BASE, "--rm", "--cap-drop=ALL", "--network=none",
                             "--pull=never", "--read-only", "--user=65534:65534"):
                self.assertIn(required, args)
            self.assertFalse(any(s.startswith(("--gpus", "--mount", "--volume", "--privileged"))
                                 for s in args))
            with self.assertRaisesRegex(ValueError, "incomplete_guest"):
                probe.guest(2)
            for value in (0, 301, True, "10", 0.1):
                with self.assertRaisesRegex(ValueError, "invalid_duration"):
                    probe.guest(value)
            self.assertEqual(launch.call_count, 2)

    def test_reject_ambiguous_device_and_engine(self):
        with patch.object(probe, "run") as read, patch.object(probe.offline.kit, "require_local") as local:
            for value in ("", "8, 6, N/A", "8, 7, 3\n8, 6, 0"):
                read.return_value = value
                with self.assertRaisesRegex(ValueError, "single_gpu_required"):
                    probe.device()
            read.return_value = "4 1234 6.18-linux"
            with self.assertRaisesRegex(ValueError, "local_wsl2_required"):
                probe.engine()
            local.assert_called_once()
            read.return_value = "4 1234 6.18-microsoft-standard-WSL2"
            self.assertEqual(probe.engine(), (4, 1234))

    def test_engine_change_before_finish_and_timeout_fail_closed(self):
        with (patch.object(probe.os, "name", "nt"),
              patch.object(probe, "engine", side_effect=[self.engine, (1, 1)]),
              patch.object(probe, "guest", return_value=self.linux),
              patch.object(probe, "device", return_value=self.gpu[0]),
              patch.object(probe, "host", return_value=self.windows[0]),
              patch.object(probe, "sleep")):
            with self.assertRaisesRegex(ValueError, "guest_changed"):
                probe.sample(1)
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("marker", 4)) as call:
            with self.assertRaises(subprocess.TimeoutExpired):
                probe.device()
            self.assertEqual(call.call_args.kwargs["timeout"], 4)
            self.assertEqual(call.call_args.kwargs["stderr"], subprocess.DEVNULL)
