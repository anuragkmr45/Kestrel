"""Bounded local diagnostics must never contain the exception, input, process args or stderr."""
from contextlib import redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import qualify_cuda, runtime_log as log


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_bad_hook_does_not_expose_raw_diagnostics(self):
        stderr = b"prestart hook exit status 2 SIGSEGV nvidia-container-runtime-hook HasNvml private"
        bad = subprocess.CalledProcessError(125, ["docker", "private"], stderr=stderr)
        with (patch.object(log, "evidence", return_value=self.root),
              patch.object(qualify_cuda.gpu_kit, "inspect_local"),
              patch.object(subprocess, "run", side_effect=bad),
              self.assertRaisesRegex(ValueError, "^nvml_prestart_fault$"), log.measure("cuda_before")):
            qualify_cuda.run_device()
        row, = log.read(self.root)
        self.assertEqual(set(row), {"utc", "action", "outcome", "elapsed_ms"})
        self.assertEqual(row["outcome"], "nvml_prestart_fault")
        self.assertNotIn("private", (self.root / log.LOG).read_text())

    def test_device_categories_require_specific_evidence(self):
        for raw, expected in ((None, "docker_failed"), (b"prestart hook", "oci_prestart_fault"),
                              (b"unknown private message", "docker_failed"),
                              (b"unsatisfied condition: cuda", "driver_requirement"),
                              (b"could not select device driver", "gpu_unavailable"),
                              (b"CUDA out of memory", "device_memory")):
            self.assertEqual(log.device_error(raw), expected)

    def test_size_bound_and_no_foreign_record(self):
        with patch.object(log, "KEEP", 4):
            for n in range(10):
                log.record(self.root, "compose_validate", "passed", n)
            rows = log.read(self.root)
            self.assertEqual([r["elapsed_ms"] for r in rows], [6, 7, 8, 9])
            self.assertEqual(log.summary(self.root),
                             dict(retained=4, limit=4, actions={"compose_validate": 4}, outcomes={"passed": 4}))
            self.assertLessEqual((self.root / log.LOG).stat().st_size, 4 * log.LINE)
        for fields in (dict(token="private"), dict(action="arbitrary"), dict(outcome="identifier"),
                       dict(elapsed_ms=True), dict(elapsed_ms=-1), dict(utc="unknown")):
            with self.assertRaises(ValueError):
                log.encode({**rows[0], **fields})

    def test_damaged_or_redirected_log_is_preserved(self):
        path = self.root / log.LOG
        for original in (b"other", b"x" * (log.KEEP * log.LINE + 1), b'{"private":1}\n', b""):
            path.write_bytes(original)
            with self.assertRaises(ValueError):
                log.record(self.root, "r08_loopback", "passed", 2)
            self.assertEqual(path.read_bytes(), original)
        os.link(path, self.root / "alias")
        with self.assertRaisesRegex(ValueError, "unsafe_or_missing_file"):
            log.record(self.root, "r08_pair", "passed", 3)

    def test_locked_log_does_not_change_failure_or_acceptance(self):
        error = StringIO()
        with (log.exclusive(self.root), patch.object(log, "evidence", return_value=self.root),
              redirect_stderr(error)):
            with log.measure("compose_validate"):
                pass
            with self.assertRaisesRegex(ValueError, "original"), log.measure("compose_validate"):
                raise ValueError("original")
        self.assertEqual(error.getvalue().count("log unavailable"), 2)
        self.assertNotIn("original", error.getvalue())
        self.assertEqual(log.read(self.root), [])

    def test_interruption_pressure_and_dependency_denials_are_distinct(self):
        with patch.object(log, "evidence", return_value=self.root):
            for exc in (KeyboardInterrupt(), TimeoutError("private"), ValueError("manual_restart_required"),
                        ValueError("waiting_for K19/gpu"), ValueError("device_headroom"), OSError("private")):
                with self.assertRaises(type(exc)), log.measure("model_smoke"):
                    raise exc
        self.assertEqual([row["outcome"] for row in log.read(self.root)],
                         ["interrupted", "timeout", "restart_required", "prerequisites", "pressure", "failed"])
        self.assertNotIn("private", json.dumps(log.summary(self.root)))
