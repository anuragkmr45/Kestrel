"""Independent K36 close frames. Unanswered tails never become capacity credit."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from unittest import TestCase
from uuid import uuid4

from checks.paired_retirement import capacity_runtime, resident
from checks.period import ANNUAL
from checks.positive_delivery import Delivery, Receipt
from scripts.validation.load_wave import CapacityDelivery
from src.kestrel.adapters.inference.analysis import BASELINE
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.http.contract import decode, encode


def sample(count):
    run = uuid4()
    rows = []
    for n in range(1, count + 1):
        key = uuid4()
        rows.extend(
            (
                Receipt(n, 1, "health", "probe", key, run, uuid4()),
                Receipt(n, 2, "analysis", "answered", key, run, uuid4()),
            )
        )
    return CapacityDelivery(run, tuple(rows), count == 36)


def closure(trial):
    rows = decode(trial.packet(), 16384)["receipts"]
    count = len(rows) // 2
    return {
        "run_id": str(trial.run),
        "receipts_sha256": sha256(encode(rows, 16384)).hexdigest(),
        "transport_complete": count == 36,
        "transport_prefix": count,
        "arrivals": len(rows),
        "dispatches": count,
        "unresolved": 0,
        "omitted": 36 - count,
        "duplicate_generations": 0,
        "active_runtime": True,
        "gateway_covered": True,
        "empty": True,
    }


class Capacity(TestCase):
    def test_dedicated_listener_and_retirement_limits(self):
        run = uuid4()
        now = datetime.now(UTC)
        model = dict(
            zip(("model_revision", "tokenizer_sha256", "template_blob", "engine"), BASELINE, strict=True)
        )

        def envelope(seconds):
            runtime = dict(
                **model, run_id=str(run), expires_at=(now + timedelta(seconds=seconds)).isoformat()
            )
            return encode({"run_id": str(run), "runtime": runtime, "sampler_sha256": ANNUAL})

        expires = now + timedelta(seconds=500)
        self.assertEqual(capacity_runtime(envelope(445), expires=expires).run_id, run)
        with self.assertRaises(Unavailable):
            resident(envelope(445), expires=expires)
        for seconds, end in ((420, 500), (460, 560), (445, 485)):
            with self.assertRaises(Unavailable):
                capacity_runtime(envelope(seconds), expires=now + timedelta(seconds=end))

    def test_closed_prefix_never_claims_full_delivery(self):
        for n in (1, 6, 16, 36):
            with self.subTest(n=n):
                trial = sample(n)
                packet = decode(trial.packet(), 16384)
                self.assertEqual(packet["result"], "compared_pending" if n == 36 else "held_reconcile")
                self.assertEqual(packet["receipts"][-1]["position"], n)
                record = closure(trial)
                trial.compare(encode(record))
                for key in record:
                    with self.assertRaises(Unavailable):
                        trial.compare(encode(record | {key: None}))
        self.assertGreater(len(trial.packet()), 4096)
        with self.assertRaises(Unavailable):
            Delivery(trial.run, trial.receipts, True).packet()

    def test_held_probe_unknown_generation_and_missing_owner(self):
        trial = sample(6)
        complete = closure(trial)
        for rows in (
            trial.receipts[:-1],
            trial.receipts[:-1] + (replace(trial.receipts[-1], status="unknown"),),
            trial.receipts[:-2],
        ):
            held = replace(trial, receipts=rows)
            self.assertEqual(len(decode(held.packet(), 16384)["receipts"]), len(rows))
            with self.assertRaises((Unavailable, RuntimeError)):
                held.compare(encode(complete))
        for rows in (
            trial.receipts[2:],
            trial.receipts + trial.receipts[:2],
            (replace(trial.receipts[0], correlation=trial.receipts[3].correlation),)
            + trial.receipts[1:],
        ):
            with self.assertRaises(Unavailable):
                replace(trial, receipts=rows).packet()
