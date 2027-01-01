"""Bound the K32 foreground operator and keep the K25 denominator intact."""

import asyncio
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from uuid import uuid4

from apps.runtime import mode, model_route
from checks.browser_operator import BrowserDelivery
from checks.browser_worker import Channel
from checks.positive_delivery import Delivery
from src.kestrel.adapters.inference.analysis import BASELINE, Runtime
from src.kestrel.adapters.inference.private import TurnBudget, Unavailable
from src.kestrel.http.contract import ROOT, decode, encode
from src.kestrel.worker.model import Reservation
from tests.contract.test_positive_delivery import fixture


class Isolation(TestCase):
    def test_mode_requires_one_disposable_project_and_never_registers_by_name(self):
        project = "kestrel-qa-" + "a" * 16
        for qa, draft, accepted in (
            (None, None, False),
            ("shared", None, False),
            (project, project[:-1] + "b", False),
            (project, None, True),
            (None, project, True),
            (project, project, True),
        ):
            env = {"INFERENCE_MODE": "paired-qa"}
            if qa is not None:
                env["KESTREL_QA_PROJECT"] = qa
            if draft is not None:
                env["KESTREL_DRAFT_PROJECT"] = draft
            with patch.dict("os.environ", env, clear=True):
                if accepted:
                    self.assertEqual(mode(), "paired-qa")
                    self.assertIsNone(model_route())
                else:
                    with self.assertRaises(ValueError):
                        mode()

    def test_only_one_complete_pair_and_exact_peer_witness(self):
        full = fixture()
        delivery = BrowserDelivery(full.run, full.receipts[:2], True)
        digest = sha256(encode(decode(delivery.packet())["receipts"])).hexdigest()
        close = {
            "run_id": str(full.run),
            "receipts_sha256": digest,
            "transport_complete": True,
            "transport_prefix": 1,
            "arrivals": 2,
            "dispatches": 1,
            "unresolved": 0,
            "omitted": 0,
            "duplicate_generations": 0,
            "active_runtime": True,
            "gateway_covered": True,
            "empty": True,
        }
        delivery.compare(encode(close))
        for key, value in close.items():
            with self.assertRaises(Unavailable):
                delivery.compare(encode(close | {key: not value if type(value) is bool else None}))
        for invalid in (
            Delivery(full.run, full.receipts[:2], True),
            BrowserDelivery(full.run, full.receipts[:1], True),
            BrowserDelivery(full.run, full.receipts, True),
        ):
            with self.assertRaises(Unavailable):
                invalid.packet()


class Withdrawal(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.stop = datetime.now(UTC) + timedelta(minutes=2)
        self.lease = SimpleNamespace(turn_id=uuid4(), correlation=uuid4(), deadline=self.stop)
        self.runtime = Runtime(*BASELINE, self.stop, uuid4())
        self.topic = uuid4()
        self.auth = self.runtime.run_id
        self.sent = []
        self.observed = []
        self.worker = Channel(self.lease, self.send)
        self.budget = TurnBudget(
            self.lease.correlation, asyncio.get_running_loop().time() + 10, journal=self
        )
        self.wire = (ROOT / "eval/memory/v1/adapter.json").read_bytes()[:-1]
        self.worker.observe()

    def begin(self, generation):
        if generation:
            self.worker.reserve(
                Reservation(self.topic, self.lease.correlation, self.runtime.run_id, 2, BASELINE[0])
            )
            return self.topic

    def finish(self, key, outcome):
        self.assertEqual(key, self.topic)
        self.observed.append(outcome)

    def send(self, message, timeout):
        if message["action"] == "authority":
            return encode(
                {"run": str(self.auth), "expires": self.stop.isoformat(), "identity": list(BASELINE)}
            )
        self.sent.append(message["action"])
        if message["action"] == "generate":
            self.auth = uuid4()
        return b"{}"

    async def call(self, body):
        return await self.worker._call(self.budget, body, self.budget.deadline, decode)

    async def test_changed_identity_after_dispatch_is_uncertain_without_replay(self):
        await self.call(None)
        with self.assertRaises(Unavailable):
            await self.call(self.wire)
        self.assertTrue(self.budget.uncertain)
        self.assertEqual(self.worker.unsettled, self.lease.correlation)
        self.auth = self.runtime.run_id
        with self.assertRaises(Unavailable):
            await self.call(self.wire)
        self.assertEqual(self.sent, ["health", "generate"])
        self.assertEqual(self.observed, ["unknown"])

    async def test_wrong_projection_fails_before_reserving(self):
        await self.call(None)
        with self.assertRaises(Unavailable):
            await self.call(self.wire[:-1] + b"!")
        self.assertIsNone(self.worker.ticket)
        self.assertEqual(self.sent, ["health"])
        self.assertEqual(self.observed, [])
