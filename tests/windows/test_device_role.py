"""No device access. Test the K19 launch and measurement boundaries independently."""
import asyncio
from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from tests.windows import probe_device_role as probe
from tests.windows.test_cuda import inventory


def observed():
    return dict(torch="2.14.0+cu130", cuda="13.0", vllm="0.33.0", compute=[8, 9], bf16=True,
                free_mib=19000, total_mib=20474, tensor_bytes=0,
                guest=dict(samples=2, limit_mib=12288, min_available_mib=8321,
                           peak_working_mib=762, peak_charged_mib=981))


class DeviceRole(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.name, self.label = "kestrel-check-" + uuid4().hex, uuid4().hex

    def test_wrong_device_counter_drift_or_unexpected_output_is_held(self):
        self.assertEqual(probe.validate(observed(), inventory()), observed())
        for field, value in (("torch", "other"), ("cuda", "12.9"), ("vllm", "wrong"), ("compute", [8.0, 9]),
                             ("compute", [9, 0]), ("bf16", 1), ("tensor_bytes", False), ("tensor_bytes", 128),
                             ("total_mib", 21000), ("free_mib", 21100), ("free_mib", 14000), ("extra", True),
                             ("guest", dict(observed()["guest"], samples=1))):
            with self.subTest(field=field), self.assertRaises(ValueError):
                probe.validate(observed() | {field: value}, inventory())

    def test_stage_cannot_target_resident_or_reuse_scratch(self):
        with patch.object(probe.compose, "Project") as render:
            for name, label in ((probe.resident.NAME, self.label), (self.name, "unknown")):
                with self.assertRaisesRegex(ValueError, "control_identity"):
                    probe.stage(self.root, name, label)
            (self.root / "existing").touch()
            with self.assertRaisesRegex(ValueError, "private_scratch"):
                probe.stage(self.root, self.name, self.label)
            render.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "requires the local Windows Docker renderer")
    def test_device_uses_only_the_standin_and_three_support_modules(self):
        args, _, service = probe.stage(self.root, self.name, self.label)
        self.assertEqual(args[-1], "device-role")
        self.assertEqual(service["entrypoint"], ["python3", "-B", "/work/probe.py"])
        self.assertEqual(service["profiles"], ["test"])
        self.assertNotIn("ports", service)
        self.assertEqual(service["network_mode"], "none")
        self.assertEqual(service["deploy"]["resources"]["reservations"]["devices"], probe.compose.DEVICES)
        self.assertEqual([v["source"] for v in service["volumes"]],
                         [str(self.root / "work"), str(self.root / "empty")])
        probe.check_stage(self.root)
        extra = self.root / "empty" / "unexpected"
        extra.touch()
        with self.assertRaisesRegex(ValueError, "mount_contents"):
            probe.check_stage(self.root)
        extra.unlink()
        (self.root / "work" / "probe.py").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed_control"):
            probe.check_stage(self.root)

    async def test_earlier_gate_or_occupied_slot_never_starts_compose(self):
        with (patch.object(asyncio, "create_subprocess_exec") as spawn,
              patch.object(probe.compose, "device_preflight", side_effect=ValueError("held")),
              self.assertRaisesRegex(ValueError, "held")):
            await probe.run()
        spawn.assert_not_called()
        with (patch.object(probe, "stage", return_value=([], {}, {})),
              patch.object(probe.resident, "store", return_value=self.root),
              patch.object(probe.resident, "pending", return_value="active"),
              patch.object(asyncio, "create_subprocess_exec") as spawn,
              self.assertRaisesRegex(ValueError, "occupied_slot")):
            await probe.run_case(self.root, inventory())
        spawn.assert_not_called()

    async def test_failed_inspection_never_unlocks_the_probe(self):
        child = Mock(returncode=None)
        child.stdin.drain = AsyncMock()
        cid = "b" * 64
        with (patch.object(probe.resident, "docker", side_effect=[cid, '[{"Id":"different"}]']),
              self.assertRaisesRegex(ValueError, "device_identity")):
            await probe.exercise(child, self.root, self.name, self.label, {}, inventory())
        child.stdin.write.assert_not_called()

    async def test_bad_health_transition_cannot_permit_first_device_check(self):
        child = Mock(returncode=None)
        cid = "a" * 64
        data = dict(Id=cid, Config=dict(Labels={"org.kestrel.check": self.name}))
        with (patch.object(probe.resident, "docker", side_effect=[cid, probe.json.dumps([data])]),
              patch.object(probe.compose, "validate_running") as check,
              patch.object(probe, "check_stage"),
              patch.object(probe, "observe", side_effect=TimeoutError),
              self.assertRaises(TimeoutError)):
            await probe.exercise(child, self.root, self.name, self.label, {}, inventory())
        check.assert_called_once()
        child.stdin.write.assert_not_called()

    async def test_failed_probe_or_delayed_exit_retires_only_the_test_job(self):
        for delay, error in ((False, "inspection_failure"), (True, "device_shutdown")):
            with self.subTest(delayed=delay), TemporaryDirectory() as tmp:
                base = Path(tmp).resolve()
                (base / "role.json").write_text(probe.json.dumps({"services": {"device-role": {}}}))
                child = Mock(returncode=1)
                child.wait = AsyncMock(side_effect=[TimeoutError(), 1] if delay else [1])
                with (patch.object(probe, "stage", return_value=(["docker"], {}, {})) as build,
                      patch.object(probe, "check_stage"),
                      patch.object(probe.resident, "store", return_value=self.root),
                      patch.object(probe.resident, "pending", return_value=False),
                      patch.object(probe.resident, "existing", return_value=False),
                      patch.object(asyncio, "create_subprocess_exec", return_value=child),
                      patch.object(probe, "exercise", side_effect=ValueError("inspection_failure")),
                      patch.object(probe.compose, "finish_job") as finish,
                      self.assertRaisesRegex(ValueError, error)):
                    await probe.run_case(base, inventory())
                name = build.call_args.args[1]
                self.assertRegex(name, r"^kestrel-check-[a-f0-9]{32}$")
                child.stdin.close.assert_called_once()
                self.assertEqual(child.wait.await_count, 2 if delay else 1)
                finish.assert_called_once_with(name, "device", interrupted=True)
