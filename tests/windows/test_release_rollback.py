"""Keep the rollback exercise CPU-only and refuse an unauthenticated or modified release."""
from hashlib import sha256
from pathlib import Path
from subprocess import CompletedProcess, DEVNULL, TimeoutExpired
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.windows import probe_release_rollback as drill

OK = dict(fixture_tokens=400, boundary_tokens=6144, completion_tokens=65,
          valid=3, invalid=5, protocol_failures=4, cancelled=1, processed=3, stopped_tokens=66)


def row(name, data):
    return drill.portable.member(name, len(data), sha256(data).hexdigest())


class ReleaseDrill(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.carrier = self.home / "carrier"
        media = self.carrier / "media"
        media.mkdir(parents=True)
        (media / "test.bin").write_bytes(b"constant")
        self.current = self.release("a")
        self.previous = self.release("b")
        self.enterContext(patch.object(drill, "RELEASES", (self.current, self.previous)))
        self.enterContext(patch.object(drill.portable.shutil, "disk_usage",
                                        return_value=SimpleNamespace(free=drill.portable.RESERVE + 100)))

    def release(self, letter, media=b"constant"):
        revision = letter * 40
        root = self.carrier / "releases" / revision
        (root / "source").mkdir(parents=True, exist_ok=True)
        (root / "source/item.txt").write_bytes(letter.encode())
        data = drill.check.encode(dict(format=drill.check.FORMAT, platform=drill.check.PLATFORM, revision=revision,
                                       source=[row("item.txt", letter.encode())], media=[row("test.bin", media)]))
        (root / "release.json").write_bytes(data)
        return revision, sha256(data).hexdigest()

    def test_ordered_fresh_copies_and_unchanged_releases(self):
        history = []

        def job(target, action):
            self.assertFalse(target.is_relative_to(self.carrier))
            history.append(((target / "item.txt").read_text(), action))
            return {"control": 1}

        with patch.object(drill, "idle") as idle, patch.object(drill, "job", side_effect=job):
            report = drill.run(self.carrier)
        self.assertEqual(history, [(letter, name) for letter in "ab" for name in ("transport", "stream")])
        self.assertEqual(idle.call_count, 4)
        self.assertEqual(report["media_bytes"], 8)
        self.assertFalse(report["model_loaded"] or report["paired"])
        self.assertTrue(report["synthetic"])
        drill.preflight(self.carrier)

    def test_tamper_in_either_release_or_media_prevents_first_execution(self):
        with patch.object(drill, "idle") as idle, patch.object(drill, "job") as job:
            for path in (self.carrier / "media/test.bin",
                         *(self.carrier / "releases" / rev / filename for rev, _ in drill.RELEASES
                           for filename in ("source/item.txt", "release.json"))):
                old = path.read_bytes()
                path.write_bytes(old[::-1] + b"x")
                with self.assertRaises(ValueError):
                    drill.run(self.carrier)
                path.write_bytes(old)
            idle.assert_not_called()
            job.assert_not_called()

    def test_incompatible_media_and_new_outputs_hold(self):
        with (patch.object(drill, "RELEASES", (self.current, self.release("b", b"different"))),
              patch.object(drill, "exercise") as exercise, self.assertRaisesRegex(ValueError, "media_change")):
            drill.run(self.carrier)
        exercise.assert_not_called()
        self.release("b")
        with (patch.object(drill, "exercise", side_effect=[({"requests": 1}, 1), ({"requests": 0}, 1)]),
              self.assertRaisesRegex(ValueError, "rollback_mismatch")):
            drill.run(self.carrier)

    def test_dirty_scratch_is_not_reused(self):
        def change(root, _):
            (root / "item.txt").write_bytes(b"drift")
            return {}

        with (patch.object(drill, "idle"), patch.object(drill, "job", side_effect=change) as job,
              self.assertRaises(ValueError)):
            drill.run(self.carrier)
        self.assertEqual(job.call_count, 1)
        drill.preflight(self.carrier)

    def test_no_pull_or_recovery_on_missing_images_or_uncertain_worker(self):
        with (patch.object(drill.portable, "local_images", return_value=set()) as images,
              patch.object(drill.resident, "existing", return_value="held") as existing,
              patch.object(drill.resident, "pending", return_value="open"),
              patch.object(drill.resident, "store"), patch.object(drill, "job") as job):
            for reason in ("missing_image", "occupied_slot", "occupied_slot"):
                with self.assertRaisesRegex(ValueError, reason):
                    drill.run(self.carrier)
                if reason == "missing_image":
                    images.return_value = {pin for pin, _ in drill.portable.IMAGES}
                else:
                    existing.return_value = None
        job.assert_not_called()

    def test_fixed_cpu_commands_only_no_automatic_retry(self):
        reply = CompletedProcess([], 0, drill.fixture.encode(OK), b"")
        with patch.object(drill.subprocess, "run", return_value=reply) as run:
            self.assertEqual(drill.job(self.home, "stream"), OK)
            run.assert_called_once_with([sys.executable, "-E", "-S", "-B", "-m", "deploy.windows.schema_probe",
                                         "--from-kit", "--stream"], cwd=self.home, shell=False,
                                        stdin=DEVNULL, capture_output=True, timeout=360)
            with self.assertRaises(KeyError):
                drill.job(self.home, "device")
            self.assertEqual(run.call_count, 1)
            self.assertEqual(drill.JOBS["transport"], ("deploy.windows.compose", "transport"))
            for change in (dict(valid=0), dict(unknown=1), dict(cancelled=True), dict(invalid=6, processed=4)):
                reply.stdout = drill.fixture.encode(dict(OK, **change))
                with self.assertRaises(ValueError):
                    drill.job(self.home, "stream")
            reply.stderr = b"unreviewed"
            with self.assertRaisesRegex(ValueError, "^control_failed$"):
                drill.job(self.home, "transport")
            run.reset_mock()
            run.side_effect = TimeoutExpired([], 360)
            with self.assertRaises(TimeoutExpired):
                drill.job(self.home, "transport")
            self.assertEqual(run.call_count, 1)
