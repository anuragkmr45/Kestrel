"""MAC-K25-006. Strict closure over a private ordered comparison."""

from dataclasses import replace
from hashlib import sha256
from unittest import TestCase
from uuid import uuid4

from checks.positive_delivery import Delivery, Receipt
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.http.contract import decode, encode


def fixture():
    run = uuid4()
    receipts = []
    for n in range(1, 11):
        key = uuid4()
        receipts.extend(
            (
                Receipt(n, 1, "health", "probe", key, run, uuid4()),
                Receipt(n, 2, "analysis", "answered", key, run, uuid4()),
            )
        )
    return Delivery(run, tuple(receipts), True)


class Settlement(TestCase):
    def test_ordered_digest_and_independent_coverage(self):
        trial = fixture()
        packet = decode(trial.packet())
        self.assertEqual(tuple(packet), ("result", "receipts"))
        self.assertLessEqual(len(trial.packet()), 4096)
        records = packet["receipts"]
        self.assertEqual(len(records), 20)
        for r in records:
            self.assertEqual(
                tuple(r), ("position", "transport", "call_kind", "status", "key", "runtime_id")
            )
        digest = sha256(encode(records)).hexdigest()
        close = {
            "run_id": str(trial.run),
            "receipts_sha256": digest,
            "transport_complete": True,
            "transport_prefix": 10,
            "arrivals": 20,
            "dispatches": 10,
            "unresolved": 0,
            "omitted": 0,
            "duplicate_generations": 0,
            "active_runtime": True,
            "gateway_covered": True,
            "empty": True,
        }
        trial.compare(encode(close))
        for k, value in close.items():
            changed = 1 if type(value) is bool else False if value == 0 else str(uuid4())
            with self.subTest(field=k), self.assertRaises(Unavailable):
                trial.compare(encode(close | {k: changed}))
        for wire in (
            encode(dict(reversed(list(close.items())))),
            encode(close) + b"\n",
            encode(close | {"receipts_sha256": sha256(encode(records) + b"\n").hexdigest()}),
        ):
            with self.assertRaises(Unavailable):
                trial.compare(wire)
        with self.assertRaises(Unavailable):
            replace(trial, matched=False).compare(encode(close))

    def test_partial_positions_duplicate_and_unresolved(self):
        trial = fixture()
        a, b, c, d = trial.receipts[:4]
        unknown = replace(b, status="unknown")
        for prefix in ((), (a,), (a, unknown), (a, b, c)):
            hold = Delivery(trial.run, prefix, False)
            self.assertEqual(decode(hold.packet())["result"], "held_reconcile")
            with self.assertRaises(Unavailable):
                replace(hold, matched=True).packet()
        for prefix in (
            (a, unknown, c),
            (a, b, a, b),
            (a, b, replace(c, correlation=a.correlation)),
            (a, replace(b, attempt=a.attempt)),
            (replace(a, position=True),),
            (a, replace(b, correlation=uuid4())),
            (a, b, c, replace(d, runtime=uuid4())),
            (a, b, c, replace(d, call_kind="repair")),
        ):
            with self.assertRaises(Unavailable):
                Delivery(trial.run, prefix, False).packet()
