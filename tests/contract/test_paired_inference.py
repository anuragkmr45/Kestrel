"""Synthetic counters, never input from the restricted service."""

import io
import json
import unittest
from contextlib import redirect_stdout

from checks.paired_inference import LIMIT, compare, main


class PairEvidence(unittest.TestCase):
    def setUp(self):
        self.mac = dict(result="passed", transports=5, fixtures=4)
        self.gpu = dict(
            successes=5, dispatches=4, distinct_fixtures=4, same_correlation=True, smoke_complete=True
        )

    def stream(self, *objects):
        return io.BytesIO(b"\n".join(json.dumps(item).encode() for item in objects))

    def test_match_is_only_a_counter_check(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(self.stream(self.mac, self.gpu)), 0)
        self.assertIn("counters only", output.getvalue())

    def test_late_withdrawal_requires_reconciliation_even_if_mac_received_every_reply(self):
        # GPU-R08-019. Health and three confirmed replies, but four dispatches.
        for completed in (False, True):
            counters = {**self.gpu, "successes": 4, "smoke_complete": completed}
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(self.stream(self.mac, counters)), 1)
            self.assertIn("without repeating", output.getvalue())

    def test_mismatch_missing_extra_and_wrong_types(self):
        for side in (0, 1):
            for field in (self.mac, self.gpu)[side]:
                for invalid in (None, 1, "passed-again", False, 6):
                    rows = [self.mac.copy(), self.gpu.copy()]
                    if invalid is None:
                        rows[side].pop(field)
                    else:
                        rows[side][field] = invalid
                    with self.subTest(side=side, field=field, value=invalid):
                        self.assertFalse(compare(self.stream(*rows)))
        for rows in (
            (),
            (self.mac,),
            (self.gpu, self.mac),
            (self.mac, self.gpu, self.gpu),
            (self.mac, []),
        ):
            self.assertFalse(compare(self.stream(*rows)))

    def test_fail_closed_without_echo_or_unbounded_reads(self):
        wire = self.stream(self.mac, self.gpu).getvalue()
        for invalid in (
            wire.replace(b"{", b'{"fixtures":4,', 1),
            wire.replace(b"5", b"5.0"),
            b"x" * (LIMIT * 4),
            b"\xff",
            self.stream(self.mac, dict(self.gpu, detail="never-echo-this")).getvalue(),
        ):
            source, output = io.BytesIO(invalid), io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(source), 1)
            self.assertLessEqual(source.tell(), 2 * LIMIT + 1)
            self.assertNotIn("never-echo", output.getvalue())
            self.assertIn("HOLD", output.getvalue())
