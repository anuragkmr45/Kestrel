import json
import secrets
import unittest
from inspect import getmembers, isfunction
from uuid import uuid4

import httpx

from src.kestrel.http.contract import OPERATIONS, ROOT, InvalidWire, decode, encode, validate
from src.kestrel.http.generated.client import KestrelClient
from src.kestrel.http.transport import APIError

CASES = json.loads((ROOT / "examples/api/cohort.json").read_text())
TURN = CASES[0]["request"]["payload"]
TICKET = CASES[0]["response"]["payload"]


class Clients(unittest.IsolatedAsyncioTestCase):
    def test_operation_parity(self):
        methods = {k for k, fn in getmembers(KestrelClient, isfunction) if not k.startswith("_")}
        self.assertEqual(methods, OPERATIONS.keys())
        self.assertEqual(len(methods), 15)
        validate("CreateBranch", {})

    def test_malformed_wire(self):
        for raw in (
            b'{"a":1,"a":1}',
            b'{"b":{"x":"\\u0000"}}',
            b'"\\ud800"',
            b"1.5",
            b"NaN",
            b" " * 65537,
            b"\xff",
            b"[" * 3000,
        ):
            with self.assertRaises(InvalidWire):
                decode(raw)
        self.assertEqual(decode(encode({"text": "भारत"})), {"text": "भारत"})
        with self.assertRaises(InvalidWire):
            validate("TurnTicket", TICKET | {"turn_id": str(uuid4())})
        with self.assertRaises(ValueError):
            KestrelClient("http://external.invalid", lambda: "")
        with self.assertRaises(ValueError):
            KestrelClient("https://example.invalid/v1", lambda: "")

    async def test_turn_and_problem(self):
        secret = secrets.token_hex()
        calls = []

        def handler(request: httpx.Request):
            self.assertEqual(request.headers["Authorization"], "Bearer " + secret)
            self.assertEqual(request.headers["Idempotency-Key"], CASES[0]["key"])
            self.assertEqual(request.url.path, "/v1/threads/" + TICKET["thread_id"] + "/turns")
            self.assertEqual(request.method, "POST")
            self.assertEqual(decode(request.content), TURN)
            calls.append(request.method)
            if len(calls) == 1:
                return httpx.Response(202, json=TICKET)
            return httpx.Response(409, json=CASES[5]["response"]["payload"])

        async with KestrelClient(
            "http://localhost", lambda: secret, transport=httpx.MockTransport(handler)
        ) as client:
            args = {"thread_id": TICKET["thread_id"], "idempotency_key": CASES[0]["key"]}
            for change in (
                {"text": "   "},
                {"text": "\0"},
                {"text": "a" * 8001},
                {"sql": "x"},
                {"branch_id": "bad"},
                {"expected_version": True},
                {"expected_version": 2**53},
                {"expected_version": -1},
                {"tenant_id": str(uuid4())},
            ):
                with self.assertRaises(InvalidWire):
                    await client.createTurn(**args, body=TURN | change)
            self.assertEqual(calls, [])
            self.assertEqual(await client.createTurn(**args, body=TURN), TICKET)
            with self.assertRaises(APIError) as problem:
                await client.createTurn(**args, body=TURN)
            self.assertEqual(
                (problem.exception.status, str(problem.exception)), (409, "version_conflict")
            )
            self.assertEqual(len(calls), 2)

    async def test_bound_response_and_stream(self):
        def handler(request):
            if request.url.path.endswith("events"):
                self.assertEqual(request.headers["Last-Event-ID"], "6")
                self.assertEqual(request.headers["Accept"], "text/event-stream")
                return httpx.Response(204)
            return httpx.Response(
                200, content=b" " * 1048577, headers={"Content-Type": "application/json"}
            )

        async with KestrelClient(
            "http://localhost", lambda: secrets.token_hex(), transport=httpx.MockTransport(handler)
        ) as client:
            with self.assertRaisesRegex(InvalidWire, "payload_too_large"):
                await client.listThreads()
            async with client.getTurnEvents(turn_id=TICKET["turn_id"], last_event_id=6) as response:
                self.assertEqual(response.status_code, 204)
