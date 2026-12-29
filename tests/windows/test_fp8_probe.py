"""R11 device admission stays off until the verified baseline and paired prerequisites exist."""
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from deploy.windows import fp8_probe as fp8, resident, runtime_check as check

HOST = {"gpu": [{"total_mib": 20475}]}
REFERENCE = dict(packages=fp8.VERSIONS, mode="cpu_reference", exact=True, model_loaded=False,
                 fit_tested=False, files=4, matrices=2, device=None)
MEASUREMENT = dict(total_mib=20474, free_mib=19000, operation_ns=1500000, peak_allocated_bytes=10000)
SAMPLE = dict(REFERENCE, mode="cutlass_sm89", device=MEASUREMENT)


class Eligibility(unittest.TestCase):
    def test_probe_mounts_only_two_python_files_and_never_a_model(self):
        for device in (False, True):
            cmd = check.command("test", device, fp8=True)
            self.assertEqual([v for v in cmd if v.startswith("--mount=")],
                             [check.kit.mount(check.PROBE, "/probe.py"), check.kit.mount(check.FP8, "/fp8.py")])
            self.assertEqual(cmd[-3:], ["-B", "/fp8.py", "--device" if device else "--cpu"])
            self.assertEqual([v for v in cmd if v.startswith("--gpus")], ["--gpus=device=0"] if device else [])
            self.assertFalse(any("models/" in v or "docker.sock" in v or "publish" in v for v in cmd))
            self.assertTrue({"--pull=never", "--network=none", "--read-only", "--user=65534:65534",
                             "--memory=5g", "--memory-swap=5g", "--log-driver=none", "--cap-drop=ALL"} <= set(cmd))

    def test_cpu_metadata_and_arithmetic_never_qualify_device_or_fit(self):
        self.assertEqual(check.validate_fp8(REFERENCE), REFERENCE)
        self.assertEqual(check.validate_fp8(SAMPLE, HOST), SAMPLE)
        for report, host in ((REFERENCE, HOST), (SAMPLE, None), (dict(SAMPLE, mode="cpu_reference"), HOST)):
            with self.assertRaises(ValueError):
                check.validate_fp8(report, host)
        for edits in (dict(files=3), dict(matrices=True), dict(exact=1), dict(model_loaded=True),
                      dict(fit_tested=0), dict(packages=dict(fp8.VERSIONS, torch="different")),
                      dict(device=None), dict(metadata="untrusted")):
            with self.assertRaises(ValueError):
                check.validate_fp8(dict(SAMPLE, **edits), HOST)
        for edits in (dict(peak_allocated_bytes=2**30), dict(free_mib=16000), dict(total_mib=40000),
                      dict(operation_ns=True), dict(operation_ns=60 * 10**9 + 1), dict(detail="unexpected")):
            with self.assertRaises(ValueError):
                check.validate_fp8(dict(SAMPLE, device=dict(MEASUREMENT, **edits)), HOST)

    def test_missing_r11_stops_before_media_docker_or_device(self):
        with (patch.object(check.runtime_log, "measure", return_value=nullcontext()),
              patch.object(check.pilot_gates, "check", side_effect=ValueError("hold")) as gate,
              patch.object(resident, "preflight") as preflight, patch.object(check, "execute") as start):
            with self.assertRaisesRegex(ValueError, "hold"):
                check.fp8_check(True)
            preflight.assert_not_called()
            start.assert_not_called()
            gate.assert_called_once_with("R11")

    def test_open_or_new_residency_or_boot_change_prevents_result(self):
        for pending, boot, ran in (([True], "one", False), ([False, True], "one", True),
                                   ([False], "two", True), ([False, False], "one", True)):
            with (patch.object(check.runtime_log, "measure", return_value=nullcontext()),
                  patch.object(check.pilot_gates, "check"), patch.object(resident, "preflight"),
                  patch.object(check.compose, "device_preflight", return_value=(HOST, "one")),
                  patch.object(resident, "check_machine"), patch.object(resident, "pending", side_effect=pending),
                  patch.object(resident, "existing", return_value=None),
                  patch.object(check, "execute", return_value=SAMPLE) as start,
                  patch.object(check.driver_media, "probe"),
                  patch.object(check.qualify_cuda, "check_stability", return_value=boot)):
                if pending == [False, False]:
                    self.assertEqual(check.fp8_check(True), SAMPLE)
                else:
                    with self.assertRaises(ValueError):
                        check.fp8_check(True)
                self.assertEqual(start.called, ran)

    def test_wrong_distribution_or_changed_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            entry = root / "object"
            entry.write_bytes(b"approved")
            fake = Mock()
            fake.locate_file.return_value = root
            with (patch.object(fp8.metadata, "distribution", return_value=fake),
                  patch.object(fp8.metadata, "version", side_effect=fp8.VERSIONS.__getitem__),
                  patch.object(fp8, "PINS", {"object": sha256(entry.read_bytes()).hexdigest()})):
                fp8.inventory()
                with patch.object(fp8.metadata, "version", return_value="unknown"), self.assertRaises(ValueError):
                    fp8.inventory()
                entry.write_bytes(b"different")
                with self.assertRaisesRegex(ValueError, "fp8_unverified"):
                    fp8.inventory()
