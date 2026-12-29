import json
import secrets
import unittest

import httpx

from apps.mock_inference import create_mock
from src.kestrel.adapters.inference.fixture import ALIAS, FIXTURES, Chat, complete, read_fixture
from src.kestrel.http.contract import InvalidWire, encode


def request_content(key):
    return {"model": ALIAS, "messages": [{"role": "user", "content": key}], "max_tokens": 2048}


class MockInference(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        token = secrets.token_hex(32)
        self.client = httpx.AsyncClient(
            base_url="http://localhost",
            trust_env=False,
            transport=httpx.ASGITransport(app=create_mock(token)),
        )
        self.addAsyncCleanup(self.client.aclose)
        self.headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        self.target = "/v1/chat/completions"

    async def test_all_shapes(self):
        result = await self.client.get("/health", headers=self.headers)
        self.assertEqual(result.json()["fixtures"], 4)
        for key, proposal in FIXTURES.items():
            data = request_content(key)
            response = await self.client.post(self.target, json=data, headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "private, no-store")
            self.assertEqual(read_fixture(Chat.model_validate(data), response.content), proposal)

    async def test_auth_and_budget_fail_closed(self):
        self.assertEqual((await self.client.get("/health")).status_code, 401)
        self.assertEqual(
            (await self.client.get("/health?unexpected=1", headers=self.headers)).status_code, 401
        )
        data = request_content("fixture:t4")
        for update in (
            {"model": "unknown"},
            {"tools": []},
            {"max_tokens": 2049},
            {"max_tokens": 2},
            {"stream": True},
            request_content("x" * 6144),
            request_content("do something private"),
            {"extra": "private"},
        ):
            res = await self.client.post(self.target, headers=self.headers, json=data | update)
            self.assertEqual(res.status_code, 422)
            self.assertNotIn("private", res.text)
        for raw, code in (
            (b" " * 65537, 413),
            (b'{"x":1,"x":2}', 400),
            (b"{", 400),
            (b'{"x":"\xff"}', 400),
        ):
            res = await self.client.post(self.target, headers=self.headers, content=raw)
            self.assertEqual(res.status_code, code)
        res = await self.client.post(
            self.target, headers=self.headers | {"Content-Encoding": "gzip"}, json=data
        )
        self.assertEqual(res.status_code, 415)
        with self.assertRaises(ValueError):
            create_mock("")

    def test_model_output_is_not_a_command(self):
        chat = Chat.model_validate(request_content("fixture:t4"))
        for replacement in ("length", "publish", "e99", "2023-02-30", "tool_calls"):
            doc = complete(chat).model_dump()
            choice = doc["choices"][0]
            proposal = json.loads(choice["message"]["content"])
            if replacement == "length":
                choice["finish_reason"] = replacement
            elif replacement == "tool_calls":
                choice["message"][replacement] = []
            elif replacement == "publish":
                proposal["action"] = replacement
            elif replacement == "e99":
                proposal["source"] = replacement
            else:
                proposal["period"]["start"] = replacement
            choice["message"]["content"] = encode(proposal).decode()
            with self.assertRaises(InvalidWire):
                read_fixture(chat, encode(doc))
