"""Run the actual Mac trial against a disposable ordered TLS peer."""

import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

from checks.install import CONTROL, connect
from checks.model_turn import _readback, run
from checks.ordered import TrialGrant
from src.kestrel.adapters.inference.analysis import BASELINE, Runtime
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.telemetry import span_line
from src.kestrel.worker.model import Reservation
from tests.paired.test_ordered import OrderedPeer


class TrialPeer(OrderedPeer):
    @property
    def challenges(self):
        row = self.admin.execute(
            """SELECT attempt_id,correlation_id,runtime_id,transport
               FROM kestrel.inference_attempts WHERE runtime_id=%s AND status='issued'""",
            (self.run,),
        ).fetchall()
        self.assertEqual(len(row), 1)
        return [Reservation(*row[0], BASELINE[0])]

    def holder(self, key):
        return self.admin.execute(
            "SELECT status FROM kestrel.inference_attempts WHERE attempt_id=%s", (key,)
        ).fetchone()[0]


class ApplicationTrial(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        TrialPeer.setUpClass()
        cls.addClassCleanup(TrialPeer.doClassCleanups)

    async def test_single_issued_reservation_and_independent_delivery_check(self):
        peer = TrialPeer()
        await peer.asyncSetUp()
        self.addAsyncCleanup(peer.asyncTearDown)
        peer.admin = self.enterContext(connect(CONTROL))
        peer.authorized = None
        peer.run = uuid4()
        runtime = Runtime(*BASELINE, datetime.now(UTC) + timedelta(minutes=2), run_id=peer.run)
        permitted = False
        grant = TrialGrant(peer.endpoint, runtime, lambda: permitted)
        with self.assertRaises(Unavailable):
            await run(grant, lambda: peer.current)
        self.assertEqual(peer.arrived, 0)
        permitted = True
        with patch("checks.model_turn._readback", wraps=_readback) as observed:
            receipt = await run(grant, lambda: peer.current)
        self.assertEqual(observed.call_count, 2)
        result, page, operations, report = observed.call_args.args
        expected = observed.call_args.kwargs
        self.assertEqual(expected, {"version": 2, "year": 2024, "amount": "180.00"})
        # Mutate the completed local observations only. Never dispatch another request.
        missing = dict(report["timings"])
        missing.pop("warehouse.execute")
        for args in (
            (
                result | {"answer": result["answer"].replace("180.00", "1180.00")},
                page,
                operations,
                report,
            ),
            (result, page | {"analysis": {}}, operations, report),
            (result, page | {"rows": [["180.00"], ["180.00"]]}, operations, report),
            (result, page, operations * 2, report),
            (result, page, [("query", "succeeded", uuid4())], report),
            (result, page, operations, report | {"timings": missing}),
            (result, page, operations, report | {"http": {}}),
            (result, page, operations, report | {"dropped": 1}),
        ):
            with self.assertRaises(Unavailable):
                _readback(*args, **expected)
        self.assertEqual((peer.arrived, peer.admitted), (3, 1))
        self.assertEqual([UUID(v) for _, v in peer.calls], [receipt.reserved.correlation] * 2)
        span = span_line(
            correlation_id=peer.calls[-1][1], stage="execute", outcome="ok", duration_ms=4
        ).encode()
        self.assertTrue(receipt.matches(peer.run, span))
        self.assertFalse(receipt.matches(uuid4(), span))
        with self.assertRaises(Unavailable):
            await run(grant, lambda: peer.current)
        self.assertEqual((peer.arrived, peer.admitted), (3, 1))
