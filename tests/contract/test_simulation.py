"""The CPU replay must not qualify production, change a filter or accept an unbound generation."""

import os
import secrets
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

import httpx

from apps.mock_runtime import fixture, proposal
from apps.runtime import mode, model_route
from src.kestrel.adapters.inference.analysis import BASELINE, AnalysisClient, Runtime
from src.kestrel.adapters.inference.private import TurnBudget, Unavailable
from src.kestrel.adapters.inference.projection import project, read_output
from src.kestrel.adapters.inference.simulated import HEALTH, REVISIONS, SimulatedClient, Simulation
from src.kestrel.control.termination import validate
from src.kestrel.domain.proposal import BYTE_FIXTURE
from src.kestrel.http.contract import decode, encode
from tests.contract.test_projection import second
from tests.contract.test_termination import ISSUER, evidence


class CPU(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.secret = secrets.token_hex(32)
        self.run_id = uuid4()
        self.until = datetime.now(UTC) + timedelta(minutes=1)
        service = fixture(self.secret, self.run_id, self.until)
        self.api = await self.enterAsyncContext(
            httpx.AsyncClient(base_url="https://127.0.0.1", transport=httpx.ASGITransport(app=service))
        )
        self.headers = {
            "Authorization": "Bearer " + self.secret,
            "X-Correlation-ID": str(uuid4()),
            "Content-Type": "application/json",
        }
        self.ticket = {"transport": 2, "challenge": str(uuid4()), "run": str(self.run_id)}
        self.call = project(second(), BYTE_FIXTURE)
        self.reserve = "/_fixture/reserve"
        self.generate = "/v1/chat/completions"

    async def test_isolated_live_gate(self):
        sample = Simulation(*REVISIONS, self.until, self.run_id)
        sample.verify()
        record, observation = evidence()
        with self.assertRaisesRegex(PermissionError, "untrusted_termination"):
            validate(
                encode(record),
                ISSUER,
                lambda _: replace(observation, runtime=replace(sample, run_id=observation.replacement)),
            )
        for cls, rt in (
            (AnalysisClient, sample),
            (SimulatedClient, Runtime(*BASELINE, self.until, self.run_id)),
        ):
            # Base constructor is intentionally used to inject a test double for offline checks.
            client = cls.__new__(cls)
            AnalysisClient.__init__(client, None, lambda: rt, BYTE_FIXTURE)
            with self.assertRaisesRegex(Unavailable, "unqualified_runtime"):
                await client.probe(TurnBudget(uuid4(), monotonic() + 1))
        with patch.dict(os.environ, INFERENCE_MODE="remote"):
            self.assertEqual(mode(), "remote-unavailable")
            self.assertIsNone(model_route())
        with patch.dict(os.environ, INFERENCE_MODE="wrong"):
            with self.assertRaises(ValueError):
                model_route()

    async def test_one_reservation_one_generation(self):
        self.assertEqual((await self.api.get("/health")).status_code, 401)
        self.assertEqual(
            (
                await self.api.get("/health", headers={"Authorization": self.headers["Authorization"]})
            ).status_code,
            400,
        )
        self.api.headers.update(self.headers)
        self.assertEqual((await self.api.get("/health")).json(), HEALTH)
        self.assertEqual((await self.api.post(self.generate, content=self.call.wire)).status_code, 403)
        for delta in (
            {"transport": True},
            {"challenge": "bad"},
            {"run": str(uuid4())},
            {"authority": "admin"},
        ):
            self.assertEqual(
                (await self.api.post(self.reserve, json=self.ticket | delta)).status_code, 422
            )
        accepted = await self.api.post(self.reserve, json=self.ticket)
        self.assertEqual(accepted.status_code, 204)
        self.assertEqual(accepted.headers["x-reservation-id"], self.ticket["challenge"])
        self.assertEqual((await self.api.post(self.reserve, json=self.ticket)).status_code, 429)
        wrong = await self.api.post(
            self.generate, content=self.call.wire, headers={"X-Correlation-ID": str(uuid4())}
        )
        self.assertEqual(wrong.status_code, 403)
        completed = await self.api.post(self.generate, content=self.call.wire)
        result = decode(read_output(self.call, completed.content, BYTE_FIXTURE))
        self.assertEqual(result["changes"], [])
        self.assertEqual(result["period"]["start"], "2024-01-01")
        self.assertEqual((await self.api.post(self.generate, content=self.call.wire)).status_code, 403)
        self.assertEqual((await self.api.post(self.reserve, json=self.ticket)).status_code, 409)

    def test_projection_boundaries(self):
        base = decode(self.call.wire)
        inner = decode(base["messages"][0]["content"].encode())
        for change in (
            {"model": "unqualified"},
            {"temperature": False},
            {"max_tokens": 2049},
            {"max_tokens": 2},
            {"extra": 0},
            {"stream": 0},
            {"messages": [{}, {}]},
        ):
            with self.assertRaises(ValueError):
                proposal(base | change)
        for fields in (
            {"state": inner["state"] | {"excluded": ["e9"]}},
            {"request": "Remove my product exclusion."},
            {"editable": ["period", "products"]},
            {"summary": "x" * 4000},
            {"summary": '[{"source":1,"topic":"change"}]'},
            {"action": "edit_draft"},
            {"aliases": ["e1", "e2", "e6", "e7", "e8", "e10"]},
        ):
            message = {"role": "user", "content": encode(inner | fields).decode()}
            with self.assertRaises(ValueError):
                proposal(base | {"messages": [message]})
