"""MAC-K21-007 uses an independent run, one checked observation and no arbitrary payload."""
from datetime import datetime, timedelta, timezone
import unittest
from uuid import uuid4

from deploy.windows import fixture, private_record as records


class ProtectedRecords(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.run = uuid4()
        self.runtime = dict(records.pins(), run_id=str(self.run),
                            expires_at=(self.now + timedelta(seconds=300)).isoformat())
        self.span = dict(correlation_id=str(uuid4()), stage="execute", outcome="ok", duration_ms=15000)

    def packet(self, kind, item):
        return records.envelope(kind, self.run.hex, fixture.encode(item), self.now)

    def test_independent_run_and_only_the_two_protected_shapes(self):
        for kind, data in (("runtime", self.runtime), ("span", self.span)):
            packet = self.packet(kind, data)
            self.assertEqual(fixture.decode(packet, 2048), {"run_id": str(self.run), kind: data})
            for invalid in (dict(data, extra="other"), {}, {k: data[k] for k in list(data)[1:]}):
                with self.assertRaises(ValueError):
                    self.packet(kind, invalid)
            for raw in (fixture.encode(data) + b"\n", b'{"stage":1,"stage":1}', b" " * 2049):
                with self.assertRaises(ValueError):
                    records.envelope(kind, self.run.hex, raw, self.now)
        with self.assertRaises(ValueError):
            self.packet("binding", self.runtime)

    def test_refuse_other_run_modified_pins_and_unsafe_or_ambiguous_window(self):
        for key in (*records.pins(), "run_id"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.packet("runtime", dict(self.runtime, **{key: str(uuid4())}))
        for stamp in [self.now.isoformat(), self.now.replace(tzinfo=None).isoformat(), False,
                      (self.now + timedelta(seconds=60)).isoformat(),
                      (self.now + timedelta(seconds=301)).isoformat(),
                      (self.now + timedelta(seconds=240)).astimezone(timezone(timedelta(hours=1))).isoformat()]:
            with self.assertRaises(ValueError):
                self.packet("runtime", dict(self.runtime, expires_at=stamp))

    def test_refuse_failed_or_unrelated_execution(self):
        for change in (dict(stage="health"), dict(outcome="cancelled"), dict(duration_ms=15001),
                       dict(duration_ms=True), dict(correlation_id=str(self.run)), dict(correlation_id="unknown")):
            with self.assertRaises(ValueError):
                self.packet("span", dict(self.span, **change))
