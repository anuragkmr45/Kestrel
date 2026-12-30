"""Only pinned synthetic projection data may cross the Windows kit boundary."""
from hashlib import sha256
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import (coordination, development_cases, fixture, portable,
                            proposal, qualification_case as case, schema_probe)


class OfflineProjection(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(fixture, "ROOT", self.root))
        self.enterContext(patch.object(portable.shutil, "disk_usage",
                                       return_value=type("Space", (), {"free": portable.RESERVE + 4096})))
        context = development_cases.exclusion()
        context["aliases"] = ["e1", "e2", "e6", "e7", "e8"]
        self.data = {"adapter": proposal.request(context), "decoder": proposal.guided(context)}
        self.raw = {key: fixture.encode(value) + b"\n" for key, value in self.data.items()}
        self.enterContext(patch.dict(case.HASHES, adapter=sha256(self.raw["adapter"]).hexdigest()))
        self.folder = self.root / case.KIT_DIR

    def send(self):
        replies = [b""]
        for raw in self.raw.values():
            replies += [str(len(raw)).encode(), raw]
        with patch.object(coordination, "git", side_effect=replies):
            return portable.pack_control(self.root)

    def test_sender_bytes_receipt_and_offline_reader(self):
        rows, copied = self.send()
        self.assertEqual(rows, [portable.member(case.KIT_DIR + "/" + k + ".json", len(raw), case.HASHES[k])
                                for k, raw in sorted(self.raw.items())])
        self.assertEqual(copied, sum(map(len, self.raw.values())))
        self.assertEqual(self.send(), (rows, 0))
        with patch.object(coordination, "git", side_effect=ValueError("no_git")) as git:
            self.assertEqual(case.cpu_control(), self.data["adapter"])
            git.assert_not_called()
            with self.assertRaisesRegex(ValueError, "no_git"):
                case.read()
            with self.assertRaisesRegex(ValueError, "no_git"):
                schema_probe.run(stream=True)

    def test_changed_or_unavailable_files_stop_before_docker(self):
        with (patch.object(schema_probe.gpu_kit, "inspect_local") as inspect,
              patch.object(schema_probe.subprocess, "run") as engine):
            with self.assertRaisesRegex(ValueError, "control_required"):
                schema_probe.run(from_kit=True)
            with self.assertRaises(OSError):
                schema_probe.run(from_kit=True, history=True)
            self.send()
            for key in self.raw:
                path = self.folder / (key + ".json")
                for blob, error in [(b"{}", "fixture_identity"), (b"0" * 2049, "fixture_size")]:
                    path.write_bytes(blob)
                    with self.assertRaisesRegex(ValueError, error):
                        schema_probe.run(from_kit=True, paired=True)
                    with self.assertRaisesRegex(ValueError, "file_conflict"):
                        self.send()
                    self.assertEqual(path.read_bytes(), blob)
                path.write_bytes(self.raw[key])
            (self.folder / "extra").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "invalid_transfer"):
                schema_probe.run(from_kit=True, limits=True)
            inspect.assert_not_called()
            engine.assert_not_called()

    def test_dynamic_receiver_includes_the_complete_policy_and_no_assessment_files(self):
        from deploy.windows import dynamic_plan

        def inspect(command, **kwargs):
            mounts = [arg for arg in command if arg.startswith("--mount=") and ",target=/work," in arg]
            self.assertEqual(len(mounts), 1)
            work = Path(mounts[0].split("source=", 1)[1].split(",", 1)[0])
            inputs = {file.name for file in (work / "deploy/windows").glob("*.py")}
            self.assertTrue({"dynamic_probe.py", "dynamic_plan.py", "catalogue_scope.py", "plan_labels.py",
                             "plan_constraints.py", "plan_periods.py"} <= inputs)
            self.assertFalse(any((work / name).exists() for name in ("tests", "parallel", "requests.bin")))
            self.assertIn("--network=none", command)
            self.assertIn("--read-only", command)
            self.assertFalse(any(arg.startswith("--gpus") for arg in command))
            data = dict(mask=dynamic_plan.MASK, counts=[[123, 20]] * 5, rejections=5)
            return schema_probe.subprocess.CompletedProcess(command, 0, fixture.encode(data))

        with (patch.dict(os.environ, LOCALAPPDATA=str(self.root)),
              patch.object(schema_probe.gpu_kit, "inspect_local"),
              patch.object(schema_probe.catalogue_tokens, "copy_checked"),
              patch.object(schema_probe.subprocess, "run", side_effect=inspect)):
            self.assertEqual(schema_probe.run(dynamic=True)["mask"], dynamic_plan.MASK)
            with self.assertRaises(ValueError):
                schema_probe.run(dynamic=True, from_kit=True)

    def test_hard_link_and_decoder_drift_are_rejected(self):
        self.send()
        with patch.object(proposal, "guided", return_value={}):
            with self.assertRaisesRegex(ValueError, "decoder_mismatch"):
                case.cpu_control()
        os.link(self.folder / "adapter.json", self.root / "alias")
        with self.assertRaisesRegex(ValueError, "invalid_transfer"):
            case.cpu_control()

    def test_peer_must_match_independent_pin_before_copy(self):
        self.raw["decoder"] = b"{}\n"
        with self.assertRaisesRegex(ValueError, "fixture_identity"):
            self.send()
        self.assertEqual(list(self.root.iterdir()), [])
