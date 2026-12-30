"""Private K24 field and clock checks. All observations here are synthetic."""
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import unittest
from uuid import uuid4

from deploy.windows import fixture, interruption, private_record, runtime_worker, termination_record as wire, trace
from tests.windows import test_termination as contract


class Frames(unittest.TestCase):
    def setUp(self):
        self.run, self.next = uuid4().hex, uuid4().hex
        self.res = interruption.Reservation(str(uuid4()), str(uuid4()), 2, private_record.external_id(self.run),
                                             runtime_worker.PIN["revision"])
        self.res_raw = fixture.encode(asdict(self.res))
        key = uuid4()
        self.command = str(key)
        self.marker = fixture.encode(self.res.bind(self.run, key.hex))
        self.event = trace.Span(self.res.correlation, "execute", "cancelled", 16)
        self.dates = tuple(datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=i) for i in range(12))
        self.fences = dict.fromkeys(contract.FENCES, True)
        self.replacement = private_record.external_id(self.next)
        self.observed = dict(command=self.command, replacement=self.replacement, checked_at=self.dates[7],
                             retired=True, service_identity_verified=True, empty=True)
        self.bracket = self.dates[8], self.dates[9].isoformat(), self.dates[9], 1

    def original(self, **changes):
        fields = dict(reservation=self.res, run=self.run, marker=self.marker, event=self.event,
                      command=self.command, counts=(1, 0, 0), fences=self.fences, times=self.dates[:5])
        return wire.disposition(**(fields | changes))

    def close(self, **changes):
        args = dict(original=self.original(), replacement=self.replacement, restarted=self.dates[5],
                    probe_at=self.dates[6], checked=self.dates[7], observed=self.observed, bracket=self.bracket,
                    now=self.dates[10])
        return wire.close(**(args | changes))

    def test_exact_frames_and_protected_receipt_order(self):
        seen = (self.marker, self.marker)
        data = wire.read(wire.reserved(self.res_raw, seen, self.command), ("binding", "reserved", "command"))
        self.assertEqual(fixture.encode(data["binding"]), self.marker)
        self.assertEqual(data["reserved"], data["binding"])
        receipt, witness = self.close()
        fields = ("challenge", "correlation", "original", "command", "replacement", "proof",
                  "model_revision", "transport", "admissions", "active", "queued") + contract.FENCES + contract.TIMES
        value = wire.read(receipt, fields)
        self.assertEqual(set(value), contract.SHAPE)
        self.assertEqual(len({value[k] for k in contract.IDENTIFIERS}), 6)
        self.assertEqual(value["original"], self.res.worker)
        self.assertEqual(value["transport"], 2)
        checked = wire.read(witness, ("receipt_sha256", "command", "replacement", "checked_at", "clocks_agree",
                                      "retired", "service_identity_verified", "empty", "utc_now"))
        self.assertEqual(checked["receipt_sha256"], sha256(receipt[:-1]).hexdigest())
        self.assertNotEqual(checked["receipt_sha256"], sha256(receipt).hexdigest())
        for item in (self.original(), receipt, witness):
            self.assertLessEqual(len(item), 2049)
            self.assertEqual(item.count(b"\n"), 1)

    def test_malformed_duplicate_expanded_or_uncertain_operator_fields(self):
        line = wire.frame({"result": "unknown"})
        for bad in (line + line, line[:-1], line[:-1] + b"\r\n", b" " + line, b"{}\n", b"x" * 2050,
                    b'{"result":"unknown","result":"unknown"}\n'):
            with self.assertRaises((ValueError, fixture.Rejected)):
                wire.read(bad, ("result",))
        for command, seen in ((str(uuid4()), (self.marker,) * 2), (self.command, (self.marker, b" " + self.marker)),
                              (self.command, (self.marker,))):
            with self.assertRaises(ValueError):
                wire.reserved(self.res_raw, seen, command)

    def test_partial_replaced_or_unfenced_original_is_held(self):
        for change in (dict(event=replace(self.event, outcome="ok")), dict(marker=b"{}"), dict(run=self.next),
                       dict(command=str(uuid4())), dict(counts=(True, 0, 0)), dict(counts=(1, 0, 1)),
                       dict(times=self.dates[:5][::-1]), dict(fences=self.fences | {"sender_fenced": False})):
            with self.assertRaises(ValueError):
                self.original(**change)
        original = self.original()
        for bad in (original.replace(b"true", b"false"), original.replace(b'"active":0', b'"active":1'),
                    original.replace(b'"ordinal":2', b'"ordinal":3')):
            with self.assertRaises(ValueError):
                self.close(original=bad)

    def test_clock_staleness_or_mismatched_independent_observations(self):
        for change in (dict(restarted=self.dates[4]), dict(probe_at=self.dates[4]), dict(now=self.dates[8]),
                       dict(bracket=(*self.bracket[:3], .1)), dict(bracket=self.bracket[:1] + (
                           self.dates[3].isoformat(), *self.bracket[2:])), dict(now=self.dates[11]+timedelta(seconds=25)),
                       dict(observed=self.observed | {"empty": 1}), dict(observed=self.observed | {"retired": False}),
                       dict(observed=self.observed | {"command": str(uuid4())}), dict(replacement=self.res.worker)):
            with self.assertRaises(ValueError):
                self.close(**change)

    def test_new_series_limit_is_exclusive_to_the_nonreplacement_frame(self):
        now = self.dates[6]

        def envelope(seconds, **options):
            data = dict(private_record.pins(), expires_at=(now + timedelta(seconds=seconds)).isoformat(),
                        run_id=self.replacement)
            return wire.runtime(self.next, fixture.encode(data), now, runtime_worker.ANNUAL_MASK, **options)

        from deploy.windows import dynamic_plan
        data = dict(private_record.pins(), expires_at=(now + timedelta(seconds=445)).isoformat(),
                    run_id=self.replacement)
        for options in ({}, {"series": True}, {"dynamic": True}, {"series": True, "dynamic": 1}):
            with self.assertRaises(ValueError):
                wire.runtime(self.next, fixture.encode(data), now, dynamic_plan.MASK, **options)
        with self.assertRaisesRegex(ValueError, "sampler_changed"):
            envelope(445, dynamic=True, series=True)
        self.assertTrue(wire.runtime(self.next, fixture.encode(data), now, dynamic_plan.MASK,
                                     series=True, dynamic=True))

        for seconds in (420.001, 450):
            self.assertTrue(envelope(seconds, series=True))
            with self.assertRaisesRegex(ValueError, "runtime_window"):
                envelope(seconds)
            with self.assertRaisesRegex(ValueError, "series_has_no_replacement"):
                envelope(seconds, series=True, restarted=now)
        for seconds in (300, 420, 450.001):
            with self.assertRaisesRegex(ValueError, "runtime_window"):
                envelope(seconds, series=True)
        with self.assertRaisesRegex(ValueError, "runtime_scope"):
            envelope(445, series=1)

    def test_runtime_pin_is_separate_from_both_envelopes_and_model_request(self):
        run = self.next
        data = dict(private_record.pins(), expires_at=(self.dates[0]+timedelta(seconds=200)).isoformat(),
                    run_id=self.replacement)
        raw = fixture.encode(data)
        for start in (None, self.dates[5]):
            frame = wire.runtime(run, raw, self.dates[6], runtime_worker.ANNUAL_MASK, restarted=start)
            expected = ("run_id", "runtime", "sampler_sha256") + (() if start is None else ("restarted_at",))
            self.assertEqual(wire.read(frame, expected)["runtime"], data)
        with self.assertRaises(ValueError):
            wire.runtime(run, raw, self.dates[6], "0" * 64)
