import asyncio
import json
import unittest
from uuid import UUID, uuid4

import httpx

from checks.trace_case import FIXTURE, replay
from src.kestrel.http.routes import create_api
from src.kestrel.telemetry import MAX_DURATION_MS, Tracer, span_line


class Redaction(unittest.IsolatedAsyncioTestCase):
    async def test_replay(self):
        for line in await replay():
            self.assertEqual(span_line(**json.loads(line)), line)

    def test_exact_vocabulary(self):
        event = dict(correlation_id=str(FIXTURE), stage="execute", outcome="ok", duration_ms=1)
        self.assertEqual(json.loads(span_line(**event)), event)
        for field, values in (
            ("correlation_id", [str(FIXTURE).upper(), "bad", "0" * 32, str(UUID(int=0)), 1]),
            ("duration_ms", [True, -1, 0.1, MAX_DURATION_MS + 1, "0"]),
            ("outcome", ["ok\nprivate", "", 0, None]),
            ("stage", ["private", [], {}, False]),
        ):
            for value in values:
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^invalid_span$"):
                    span_line(**event | {field: value})
        with self.assertRaises(TypeError):
            span_line(**event, payload="x")

    async def test_cancel_and_dropped(self):
        events = []
        with self.assertRaises(asyncio.CancelledError):
            with Tracer(events.append).worker(uuid4(), "plan"):
                raise asyncio.CancelledError
        self.assertEqual(json.loads(events.pop())["outcome"], "cancelled")
        with self.assertRaises(ValueError):
            with Tracer(events.append).worker(UUID(int=0), "plan"):
                self.fail("invalid ID")
        t = Tracer(lambda _: 1 / 0)
        with t.worker(uuid4(), "execute"):
            pass
        self.assertEqual(t.dropped, 1)

    async def test_concurrent_request_isolation(self):
        events = []
        api = create_api(None, {}, tracer=Tracer(events.append))
        async with httpx.AsyncClient(
            base_url="http://localhost", transport=httpx.ASGITransport(app=api)
        ) as cli:
            results = await asyncio.gather(
                *(cli.get("/v1/threads", headers={"X-Request-ID": str(FIXTURE)}) for _ in range(20))
            )
        self.assertTrue(all(r.status_code == 401 for r in results))
        ids = {r.json()["request_id"] for r in results}
        self.assertEqual(ids, {json.loads(e)["correlation_id"] for e in events})
        self.assertEqual(len(ids), 20)
        self.assertNotIn(str(FIXTURE), ids)
