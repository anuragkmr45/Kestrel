import json
import unittest
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from checks.paired_model import match_delivery, observation
from src.kestrel.adapters.inference.analysis import BASELINE
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.telemetry import span_line
from src.kestrel.worker.model import Reservation


class PairedModel(unittest.TestCase):
    def test_private_runtime_requires_an_independent_run_and_all_four_pins(self):
        run = uuid4()
        now = datetime.now(UTC)
        names = ("model_revision", "tokenizer_sha256", "template_blob", "engine")
        original = {
            **dict(zip(names, BASELINE, strict=True)),
            "run_id": str(run),
            "expires_at": (now + timedelta(minutes=5)).isoformat(),
        }
        data = json.dumps(original).encode()
        self.assertEqual(observation(data, trusted_run=run).run_id, run)
        for other in (uuid4(), UUID(int=0), None):
            with self.assertRaises(Unavailable):
                observation(data, trusted_run=other)
        for bad in (
            *[original | {key: "changed"} for key in original],
            *[{k: v for k, v in original.items() if k != key} for key in original],
            original | {"expires_at": now.isoformat()},
            original | {"expires_at": (now + timedelta(hours=1)).isoformat()},
            original | {"expires_at": now.replace(tzinfo=None).isoformat()},
            original | {"extra": True},
            [],
        ):
            with self.assertRaisesRegex(Unavailable, "^unqualified_runtime$"):
                observation(json.dumps(bad).encode(), trusted_run=run)
        for bad in (data[:-1] + b',"engine":"0.33.0"}', data.ljust(2049), b"\xff"):
            with self.assertRaises(Unavailable):
                observation(bad, trusted_run=run)

    def test_delivery_matches_only_the_ordered_reservation_and_private_spans(self):
        run, turn, probe, key = (uuid4() for _ in range(4))
        reservation = Reservation(key, turn, run, 2, BASELINE[0])
        rows = [
            (probe, run, turn, 1, "health", "probe"),
            (key, run, turn, 2, "analysis", "answered"),
        ]

        def event(stage="execute", duration=1, correlation=turn):
            return span_line(
                correlation_id=str(correlation), stage=stage, outcome="ok", duration_ms=duration
            )

        mac = [event("resolve"), event()]
        peer = event(duration=3).encode()

        def match(attempts=rows, worker=mac, execution=peer):
            return match_delivery(
                reservation, attempts=attempts, worker=worker, peer_run=run, execution=execution
            )

        self.assertTrue(match())
        for bad in (rows[::-1], rows[:1], [*rows, rows[1]]):
            self.assertFalse(match(attempts=bad))
        for i, changes in enumerate(
            (
                (key, uuid4(), uuid4(), True, "ready", "unknown"),
                (uuid4(), uuid4(), uuid4(), 2.0, "repair", "unknown"),
            )
        ):
            for col, wrong in enumerate(changes):
                bad = rows.copy()
                bad[i] = (*rows[i][:col], wrong, *rows[i][col + 1 :])
                self.assertFalse(match(attempts=bad))
        for bad in (mac[::-1], mac[:1], [*mac, event()], [event("resolve", 3001), mac[1]]):
            self.assertFalse(match(worker=bad))
        for bad in (
            event(correlation=uuid4()).encode(),
            event(duration=15001).encode(),
            event("resolve").encode(),
            peer[:-1] + b',"stage":"execute"}',
            peer[:-1] + b',"extra":true}',
            peer.ljust(257),
            b"[]",
            b"\xff",
        ):
            self.assertFalse(match(execution=bad))
