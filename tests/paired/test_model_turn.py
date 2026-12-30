"""Run the actual Mac trial against a disposable ordered TLS peer."""

import unittest
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from checks.install import CONTROL, connect
from checks.model_turn import run
from checks.ordered import TrialGrant
from src.kestrel.adapters.inference.analysis import BASELINE, Runtime
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.domain.proposal import BYTE_FIXTURE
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
            await run(grant, lambda: peer.current, BYTE_FIXTURE)
        self.assertEqual(peer.arrived, 0)
        permitted = True
        receipt = await run(grant, lambda: peer.current, BYTE_FIXTURE)
        self.assertEqual((peer.arrived, peer.admitted), (3, 1))
        self.assertEqual([UUID(v) for _, v in peer.calls], [receipt.reserved.correlation] * 2)
        span = span_line(
            correlation_id=peer.calls[-1][1], stage="execute", outcome="ok", duration_ms=4
        ).encode()
        self.assertTrue(receipt.matches(peer.run, span))
        self.assertFalse(receipt.matches(uuid4(), span))
        with self.assertRaises(Unavailable):
            await run(grant, lambda: peer.current, BYTE_FIXTURE)
        self.assertEqual((peer.arrived, peer.admitted), (3, 1))
