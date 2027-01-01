"""Native inventory boundary. Synthetic counters and identities only."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import driver_media, windows_probe as win


class ReadOnly(unittest.TestCase):
    def test_host_parser_accepts_fractional_temperatures_and_refuses_extra_values(self):
        gpu = win.SPEC["product"] + ", 621.47, 8.9, 20475, 20169, 0, "
        for value in ("31", "31.99"):
            sample, = win.gpu_rows(gpu + value)
            self.assertEqual(sample["temperature_c"], float(value))
            self.assertEqual(sample["driver"], "621.47")
        for value in ("", "32.1, data", "NaN", "0\ninvalid"):
            with self.assertRaises(ValueError):
                win.gpu_rows(gpu + value)

    def test_native_inventory_has_no_remote_fallback(self):
        with patch.dict(os.environ, {"DOCKER_HOST": "tcp://invalid.invalid:1234"}), \
                patch.object(win.checks_image, "docker") as call:
            self.assertIsNone(win.engine())
            call.assert_not_called()

    def test_boot_utc_has_whole_seconds_without_guessing_an_unavailable_clock(self):
        self.assertEqual(win.boot({"LastBootUpTime": "/Date(1767225600999)/"}).isoformat(),
                         "2026-01-01T00:00:00+00:00")
        with self.assertRaises(ValueError):
            win.boot({"LastBootUpTime": "2026-01-01"})

    def test_event_severity_filter_and_no_details_exported(self):
        def row(provider, code, level):
            return (f'<Event xmlns="urn:system"><System><Provider Name="{provider}"/>'
                    f'<EventID>{code}</EventID><Level>{level}</Level></System><EventData>private</EventData></Event>')

        group = [("Display", 4101, 3), ("nvlddmkm", 22, 2), ("nvlddmkm", 22, 3),
                 ("Microsoft-Windows-Kernel-Power", 41, 1), ("Microsoft-Windows-WHEA-Logger", 9, 1),
                 ("Microsoft-Windows-Kernel-Power", 23, 2), ("Microsoft-Windows-WHEA-Logger", 6, 3)]
        self.assertEqual(win.count_events("<Events>" + "".join(row(*r) for r in group) + "</Events>"), (2, 2))
        self.assertEqual(win.count_events("<Events/>"), (0, 0))
        with self.assertRaisesRegex(ValueError, "event_window"):
            win.count_events("<Events>" + "<Event/>" * 2001 + "</Events>")

    def test_unknown_command_and_error_paths_cannot_return_diagnostics(self):
        with patch.object(win, "run") as command:
            with self.assertRaises(ValueError):
                win.query("not a command")
            with self.assertRaises(ValueError):
                win.query("os", "file")
            with self.assertRaises(ValueError):
                driver_media.probe("arbitrary")
            command.assert_not_called()
        with patch.object(win, "stability", side_effect=RuntimeError("private")):
            with self.assertRaisesRegex(ValueError, "^windows_stability_query_failed$"):
                driver_media.probe("stability")

    def test_exact_signature_and_timestamp_required(self):
        publisher = "NVIDIA Corporation"
        valid = {"Status": 0, "SignerCertificate": {"Subject": "CN=" + publisher + ", O=Test"},
                 "TimeStamperCertificate": {"Subject": "clock"}}
        with patch.object(win.gpu_kit, "regular"), patch.object(win, "query", return_value=valid) as query:
            self.assertTrue(win.signed("fixture", publisher, True))
            self.assertFalse(win.signed("fixture", win.WHQL))
            for change in (dict(Status=1), dict(Status=False), dict(TimeStamperCertificate=None),
                           dict(SignerCertificate={"Subject": "CN=" + publisher + " OTHER, O=Test"})):
                query.return_value = valid | change
                self.assertFalse(win.signed("fixture", publisher, True))

    def test_inf_compares_adapter_product_and_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp).resolve() / "sample.inf"
            for encoding in ("utf-16", "latin-1"):
                file.write_text("DriverVer=01/01/2026,1.2.3.4\nAdapter\n" + win.SPEC["product"], encoding=encoding)
                self.assertTrue(win.inf(file, "Adapter", "1.2.3.4"))
                self.assertFalse(win.inf(file, "Other", "1.2.3.4"))
                self.assertFalse(win.inf(file, "Adapter", "1.2.3.5"))
