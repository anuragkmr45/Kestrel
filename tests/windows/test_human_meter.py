"""MAC-HUMAN-001 metering guards. No actual user requests, peer contact or model."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from deploy.windows import fixture, human_meter as meter, period_cases, proposal, template_probe
from tests.windows.test_period_cases import control


class Meter(unittest.TestCase):
    def test_order_is_state_major_with_an_unchanged_exclusion(self):
        seed = control()
        pin = sha256(fixture.encode(seed) + b"\n").hexdigest()
        with patch.dict(period_cases.seed.HASHES, adapter=pin):
            family = tuple(period_cases.examples(seed))
        with patch.object(period_cases, "frozen", return_value=family):
            data = tuple(meter.positions(seed))
        self.assertEqual(len(data), 60)
        for i, (version, packet) in enumerate(data):
            state, variant = divmod(i, 10)
            self.assertEqual(version, state + 1)
            base = proposal.servable(family[state].payload)
            current = proposal.servable(packet)
            self.assertEqual(base, dict(current, request=base["request"]))
            self.assertEqual(current["state"]["excluded"], ["e8"])
            self.assertIn(str(2024 + state % 2), current["request"])
            self.assertNotIn(str(current["state"]["year"]), current["request"])
            self.assertEqual(meter.previous(state, variant) is not None, state == 0 or variant == 0)

    def test_exact_report_and_reject_count_drift(self):
        doc = meter.readings()
        rows = doc["rows"]
        self.assertEqual(len(rows), 60)
        self.assertEqual((min(r[-1] for r in rows), max(r[-1] for r in rows)), (400, 427))
        self.assertEqual([r[-1] for r in rows[::10]], list(meter.HISTORY_RENDERED))
        raw = fixture.encode(doc) + b"\n"
        self.assertEqual(sha256(raw).hexdigest(), meter.READINGS)
        with patch.object(template_probe, "invoke", return_value=raw):
            self.assertEqual(meter.run(), doc)
        rows[17][4] += 1
        with self.assertRaises(ValueError):
            meter.readings(fixture.encode(doc) + b"\n")
        for change in (rows[:-1], rows + [rows[1]], [[True] * 7, *rows[1:]]):
            with self.assertRaises(ValueError):
                meter.report({"rows": change})

    def test_bad_meter_inputs_fail_before_docker_or_tokenization(self):
        invalid = b"x" * (meter.COLUMN_BYTES + meter.WIRE_BYTES)
        with (patch.object(meter, "inputs", return_value=(invalid, b"")),
              patch.object(template_probe.subprocess, "run") as docker, self.assertRaises(ValueError)):
            template_probe.invoke("human_meter")
        docker.assert_not_called()
        for data in (invalid, invalid[:-1], invalid + b"\n"):
            with self.assertRaises(ValueError):
                meter.split(data)
        with self.assertRaises(ValueError):
            meter.checked_wires(invalid[:meter.WIRE_BYTES])
