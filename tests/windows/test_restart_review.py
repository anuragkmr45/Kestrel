"""K19 boot-event reconciliation. Synthetic event projections only."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from deploy.windows import qualify_cuda as cuda, windows_probe as win
from tests.windows.test_cuda import device, healthy, inventory


BOOT = datetime(2026, 1, 1, 1, tzinfo=timezone.utc)
FIRST = BOOT - timedelta(minutes=50)
BEFORE = BOOT - timedelta(minutes=40)
KERNEL = "Microsoft-Windows-Kernel-General"
POWER = "Microsoft-Windows-Kernel-Power"


def event(provider, code, offset):
    return dict(ProviderName=provider, Id=code,
                utc=(BOOT + timedelta(seconds=offset)).isoformat().replace("+00:00", "Z"))


def orderly():
    # Log insertion order can differ from actual event times.
    return [event(KERNEL, 12, 1), event(KERNEL, 13, -18), event("EventLog", 6009, 24),
            event("User32", 1074, -26)]


class RestartReview(unittest.TestCase):
    def history(self, rows, seen=BEFORE):
        with patch.object(win, "query", return_value=rows) as query:
            result = win.restart_history(BOOT, seen)
            query.assert_called_once_with("restart")
            return result

    def test_current_boot_only_and_request_must_follow_observation(self):
        rows = orderly() + [event(POWER, 41, -1050), event("EventLog", 6008, -1000),
                            event(KERNEL, 12, -1051), event(KERNEL, 13, -1100),
                            event("User32", 1074, -1200)]
        self.assertEqual(self.history(rows), dict(orderly_sequence=True, unexpected_events=0,
                                                requested_after_observation=True))
        for gap in (-26, -10, 0, 600):
            self.assertFalse(self.history(rows, BOOT + timedelta(seconds=gap))["requested_after_observation"])

    def test_incomplete_or_wrong_provider_and_out_of_order_boot_cannot_qualify(self):
        for i in range(4):
            rows = orderly()
            rows[i]["ProviderName"] = "other"
            self.assertFalse(self.history(rows)["orderly_sequence"])
        for bad in (event(KERNEL, 13, -43), event("User32", 1074, -15), event(KERNEL, 12, -25)):
            self.assertFalse(self.history(orderly() + [bad])["orderly_sequence"])

    def test_unexpected_boot_survives_delay_and_unrelated_providers_do_not_count(self):
        rows = orderly() + [event(KERNEL, 41, 1)]
        self.assertEqual(self.history(rows)["unexpected_events"], 0)
        for fault in (event(POWER, 41, 2), event("EventLog", 6008, 35)):
            rows.append(fault)
            self.assertEqual(self.history(rows)["unexpected_events"], len(rows) - 5)

    def test_bad_clocks_overflow_and_unrequested_data_hold(self):
        for rows in (None, [], orderly() * 17, [event(KERNEL, 12, 603)], [event(KERNEL, 13, -3601)],
                     [dict(orderly()[0], utc="2026-01-01")], [dict(orderly()[0], body="private")],
                     [dict(orderly()[0], Id=True)]):
            with self.assertRaises(ValueError):
                self.history(rows)

    def setUp(self):
        self.store = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.folder = self.store / "evidence"
        self.folder.mkdir()
        self.first = self.folder / ("cuda-" + "a" * 32 + "-before.json")
        self.last = self.first.with_name(self.first.name.replace("before", "after"))
        self.entry = dict(image=cuda.gpu_kit.IMAGE, script_sha256=cuda.engine.hash_file(cuda.SMOKE),
                          device=device(), phase="before", boot_utc=FIRST.isoformat(), observed=BEFORE.isoformat())
        self.first.write_text(json.dumps(self.entry))
        self.rows = orderly()
        self.time = int(BOOT.timestamp() * 1000)
        self.enterContext(patch.object(win, "query", side_effect=lambda k:
                                     {"restart": self.rows, "os": {"LastBootUpTime": f"/Date({self.time})/"}}[k]))
        self.enterContext(patch.object(cuda.driver_media, "probe", side_effect=lambda k:
                                     inventory() if k == "host" else healthy() | {"boot_utc": "2026-01-01T01:00:00Z"}))

    def test_review_is_read_only_and_does_not_confuse_clean_boot_and_completed_pair(self):
        with patch.object(cuda, "run_device") as launch:
            result = cuda.restart_review(self.store)
            self.assertTrue(result["orderly_sequence"] and result["later_than_observation"])
            self.assertFalse(result["after_present"] or result["clean_repeat"])
            self.assertEqual(list(self.folder.iterdir()), [self.first])
            last = dict(self.entry, phase="after", boot_utc=BOOT.isoformat(),
                        observed=(BOOT + timedelta(minutes=5)).isoformat(),
                        device=dict(device(), free_before_mib=16111, operation_ns=321, peak_tensor_bytes=456))
            self.last.write_text(json.dumps(last))
            report = cuda.restart_review(self.store)
            self.assertTrue(report["matched_current_boot"] and report["clean_repeat"])
            self.assertTrue(all(type(v) in (int, bool) for v in report.values()))
            self.rows.append(event("EventLog", 6008, 12))
            self.assertFalse(cuda.restart_review(self.store)["clean_repeat"])
            self.assertEqual(cuda.read_record(self.first), self.entry)
            self.assertEqual(cuda.read_record(self.last), last)
            launch.assert_not_called()

    def test_changed_boot_or_ambiguous_pair_never_yields_review(self):
        self.time += 1000
        with self.assertRaisesRegex(ValueError, "review_changed"):
            cuda.restart_review(self.store)
        (self.folder / ("cuda-" + "e" * 32 + "-before.json")).write_bytes(self.first.read_bytes())
        with self.assertRaisesRegex(ValueError, "ambiguous_records"):
            cuda.restart_review(self.store)

    def test_later_dirty_boot_cannot_consume_the_single_repeat(self):
        original = self.first.read_bytes()
        with (patch.object(cuda.pilot_gates, "check"), patch.object(cuda.driver_media, "check") as media,
              patch.object(cuda, "run_device", return_value=device()) as launch):
            self.assertEqual(cuda.restart_status(self.store)["next"], "resume_existing_pair")
            for rows in (orderly()[::2], orderly() + [event(POWER, 41, 6)],
                         orderly() + [event("EventLog", 6008, 20)]):
                self.rows = rows
                status = cuda.restart_status(self.store)
                self.assertTrue(status["later_than_observation"])
                self.assertNotEqual(status["next"], "resume_existing_pair")
                for operation in (lambda: cuda.resume(self.store), lambda: cuda.qualify(self.store, "a" * 32)):
                    with self.assertRaisesRegex(ValueError, "clean_restart_required"):
                        operation()
                self.assertFalse(self.last.exists())
                self.assertEqual(self.first.read_bytes(), original)
            media.assert_not_called()
            launch.assert_not_called()
            self.rows = orderly() + [event(POWER, 41, -600), event("EventLog", 6008, -590)]
            self.assertTrue(cuda.resume(self.store)["restart_observed"])
            self.assertTrue(cuda.restart_review(self.store)["clean_repeat"])
            launch.assert_called_once_with()

    def test_different_compatible_api_kept_for_reconciliation_not_repeated(self):
        with (patch.object(cuda.pilot_gates, "check"), patch.object(cuda.driver_media, "check"),
              patch.object(cuda, "run_device", return_value=dict(device(), cuda_api=13040)) as launch):
            with self.assertRaisesRegex(ValueError, "changed_runtime"):
                cuda.resume(self.store)
            self.assertEqual(cuda.read_record(self.last)["device"]["cuda_api"], 13040)
            self.assertEqual(cuda.read_record(self.first), self.entry)
            with self.assertRaisesRegex(ValueError, "changed_runtime"):
                cuda.restart_review(self.store)
            with self.assertRaisesRegex(ValueError, "need_one_open_pair"):
                cuda.resume(self.store)
            launch.assert_called_once_with()
