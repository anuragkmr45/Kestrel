from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from deploy.windows import compose, engine_probe as engine, gpu_kit, grammar_probe as probe, runtime_check


class GrammarProbe(TestCase):
    def test_earlier_runner_and_missing_wire_evidence_cannot_qualify(self):
        status = dict(probe.EXPECTED, peak_allocated_bytes=3 << 20, free_mib=19100,
                      total_mib=20475, operation_ns=300_000_000)
        legacy = {k: v for k, v in status.items() if k not in {"runner", "core_roundtrip"}}
        with self.assertRaises(RuntimeError):
            probe.validate(legacy)
        for bad in (dict(runner="v1"), dict(core_roundtrip=False), dict(core_roundtrip=1)):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                probe.validate(status | bad)

    def test_score_and_stop_accounting(self):
        status = dict(probe.EXPECTED, peak_allocated_bytes=1 << 20, free_mib=19100,
                      total_mib=20475, operation_ns=300_000_000)
        self.assertEqual(status["scores"], 16_389_120)
        self.assertEqual(status, probe.validate(status))
        runtime_check.validate_bounds(status, {"gpu": [{"total_mib": 20475}]})
        for bad in (dict(steps=65), dict(scores=65 * probe.VOCAB), dict(vocab=248044),
                    dict(pad_denials=65), dict(early_stop_denials=64), dict(stop=1), dict(stop=False),
                    dict(backend="auto"), dict(device="cpu"), dict(engine_started=True), dict(weights=True),
                    dict(operation_ns=True), dict(operation_ns=60 * 10**9 + 1), dict(peak_allocated_bytes=0),
                    dict(peak_allocated_bytes=probe.VOCAB), dict(peak_allocated_bytes=(32 << 20) + 1),
                    dict(free_mib=21200), dict(free_mib=15400), dict(content="discard")):
            with self.subTest(keys=list(bad)), self.assertRaises(RuntimeError):
                probe.validate(status | bad)
        with self.assertRaises(RuntimeError):
            probe.validate({k: v for k, v in status.items() if k != "pad_denials"})
        with self.assertRaises(ValueError):
            runtime_check.validate_bounds(status, {"gpu": [{"total_mib": 22000}]})

    def test_missing_mask_wrong_token_pad_and_premature_stop(self):
        allowed = bytearray(probe.VOCAB)
        normal, eos, pad = 21, 34, 42
        allowed[normal] = 1
        for position in range(65):
            probe.check_position(allowed, position, normal, eos, pad)
        for index, token in ((-1, normal), (0, -1), (0, probe.VOCAB), (64, eos), (12, 19), (65, normal)):
            with self.assertRaises(RuntimeError):
                probe.check_position(allowed, index, token, eos, pad)
        allowed[eos] = 1
        probe.check_position(allowed, 65, eos, eos, pad)
        for index, token in ((0, normal), (64, eos), (65, normal), (66, eos)):
            with self.assertRaises(RuntimeError):
                probe.check_position(allowed, index, token, eos, pad)
        allowed[pad] = 1
        for row in (allowed, allowed[:-1], bytes([1]) * probe.VOCAB):
            with self.assertRaises(RuntimeError):
                probe.check_position(row, 65, eos, eos, pad)

    def test_no_combined_or_unguarded_launch(self):
        stage = Path.cwd() / "staged"
        cmd = engine.command("test", stage, mask=True)
        self.assertEqual(cmd[:-1], engine.command("test", stage)[:-1])
        self.assertEqual(cmd[-1], "--mask-receiver")
        self.assertEqual(cmd.count(gpu_kit.DIGEST), 1)
        with self.assertRaises(RuntimeError):
            engine.command("test", stage, cache=True, mask=True)
        with (patch.object(compose, "device_preflight", side_effect=ValueError("busy")) as check,
              patch.object(engine.subprocess, "run") as run):
            with self.assertRaises(RuntimeError):
                engine.run(cache=True, mask=True)
            check.assert_not_called()
            with self.assertRaisesRegex(ValueError, "busy"):
                engine.run(mask=True)
            run.assert_not_called()
