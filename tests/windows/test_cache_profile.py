"""K21 metadata and planning controls. No real GPU, engine, credential or model needed."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from deploy.windows import (cache_profile as profile, catalogue_tokens, compose,
                            engine_probe, gpu_kit, qualification_case, resident, runtime_check)


class CacheProfile(TestCase):
    def test_arithmetic_and_exact_response(self):
        expected = profile.reference()
        self.assertEqual(expected["state_bytes"], 2146304)
        self.assertEqual(expected["full_block"], 528)
        self.assertEqual(expected["blocks"], 16 + 3 + 1)
        self.assertEqual(expected["minimum_bytes"], 330 * profile.MIB)
        self.assertEqual(profile.validate(expected), expected)
        for key, item in expected.items():
            replacement = ("other" if type(item) is str else int(item) if type(item) is bool
                           else False if item == 0 else item - 1)
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                profile.validate(expected | {key: replacement})
        for row in (None, expected | dict(deployment=True), dict(list(expected.items())[1:])):
            with self.assertRaises(RuntimeError):
                profile.validate(row)

    def test_static_budget_never_claims_a_profiled_run_or_accepts_exhaustion(self):
        device = dict(total_mib=20475, free_mib=20169)
        reference = profile.reference()
        payload = 9_319_737_856
        report = profile.budget(reference, device, payload)
        self.assertIs(report["live_measured"], False)
        self.assertEqual(report["device_budget_bytes"], 16380 * profile.MIB)
        self.assertEqual(report["unprofiled_budget_bytes"], 16050 * profile.MIB - payload)
        for weight in (False, 0, -1, 16050 * profile.MIB, 20000 * profile.MIB):
            with self.assertRaises(RuntimeError):
                profile.budget(reference, device, weight)
        for invalid in (dict(total_mib=0), dict(free_mib=14000), dict(free_mib=True),
                        dict(total_mib=20475.0), dict(free_mib=20476)):
            with self.assertRaises(RuntimeError):
                profile.budget(reference, device | invalid, payload)

    def test_only_consistent_pinned_index_and_complete_shards(self):
        folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        shards = ["first.safetensors", "last.safetensors"]
        table = {}
        for i, name in enumerate(shards):
            rows = {f"w{i}_{j}": {"data_offsets": [2*j, 2*j+2], "dtype": "BF16", "shape": [1]}
                    for j in range(369)}
            table.update(dict.fromkeys(rows, name))
            raw = json.dumps(rows).encode()
            (folder / name).write_bytes(len(raw).to_bytes(8, "little") + raw + bytes(738))
        index = folder / profile.INDEX
        index.write_bytes(json.dumps(dict(metadata=dict(total_size=1476), weight_map=table)).encode())
        pins = {f.name: dict(bytes=f.stat().st_size, sha256=sha256(f.read_bytes()).hexdigest())
                for f in folder.iterdir()}
        with patch.object(profile.snapshot, "expected_files", return_value=pins):
            self.assertEqual(profile.payload_bytes(folder), 1476)
            raw = index.read_bytes()
            index.write_bytes(raw.replace(b"1476", b"1478"))
            with self.assertRaisesRegex(ValueError, "digest_mismatch"):
                profile.payload_bytes(folder)
            pins[profile.INDEX]["sha256"] = sha256(index.read_bytes()).hexdigest()
            with self.assertRaises(RuntimeError):
                profile.payload_bytes(folder)
            index.write_bytes(raw)
            pins[profile.INDEX]["sha256"] = sha256(raw).hexdigest()
            other = folder / shards[1]
            other.write_bytes((folder / shards[0]).read_bytes())
            with self.assertRaisesRegex(ValueError, "weight_index"):
                profile.payload_bytes(folder)

    def test_probe_never_stages_weights_or_a_model_request(self):
        base = Path.cwd()
        cmd = engine_probe.command("cache", base, cache=True)
        self.assertEqual(cmd[:-1], engine_probe.command("cache", base)[:-1])
        self.assertEqual(cmd[-1], "--cache-receiver")
        self.assertEqual(cmd.count(gpu_kit.DIGEST), 1)
        self.assertIn("--network=none", cmd)
        self.assertEqual(len([v for v in cmd if v.startswith("--mount=")]), 2)
        self.assertFalse(any("models/" in v or "docker.sock" in v or "safetensors" in v for v in cmd))

        with (patch.object(compose, "device_preflight", return_value=({}, "boot")),
              patch.object(resident, "check_machine"), patch.object(resident, "store", return_value=base),
              patch.object(runtime_check.kit, "require_local"), patch.object(resident, "pending", return_value=False),
              patch.object(resident, "existing", return_value=False), patch.object(gpu_kit, "inspect_local"),
              patch.object(qualification_case, "read") as projection, patch.object(catalogue_tokens, "copy_checked"),
              patch.object(profile, "payload_bytes", return_value=9_319_737_856),
              patch.object(engine_probe.subprocess, "run", side_effect=subprocess.TimeoutExpired("cache", 150)) as run,
              patch.object(runtime_check, "stop_own") as stop):
            with self.assertRaises(subprocess.TimeoutExpired):
                engine_probe.run(cache=True)
        projection.assert_not_called()
        stop.assert_called_once()
        self.assertIn("--name=" + stop.call_args.args[0], run.call_args.args[0])
        self.assertEqual(run.call_args.args[0][-1], "--cache-receiver")
