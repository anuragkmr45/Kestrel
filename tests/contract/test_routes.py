"""R02 HTTP boundary using in-process synthetic identity and application doubles."""

import csv
import json
import secrets
import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx

from checks.api_map import verify
from src.kestrel.domain.identity import Principal
from src.kestrel.http.contract import ROOT, decode
from src.kestrel.http.generated.client import KestrelClient
from src.kestrel.http.routes import DashboardPresentation, Problem, create_api
from src.kestrel.http.transport import APIError

CASES = json.loads((ROOT / "examples/api/cohort.json").read_text())
TICKET = CASES[0]["response"]["payload"]
TURN = TICKET["turn_id"]
THREAD = TICKET["thread_id"]
BRANCH = TICKET["branch_id"]
NOW = "2026-12-29T08:00:00Z"
TOPIC = {"branch_id": BRANCH, "thread_id": THREAD, "created_at": NOW, "version": 3}
HISTORY = {"thread_id": THREAD, "root_branch_id": BRANCH, "created_at": NOW, "title": "Sales"}
EVENTS = [
    json.loads(line[6:])
    for line in (ROOT / "examples/api/cohort-events.sse").read_text().splitlines()
    if line.startswith("data: ")
]


class Endpoints(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.key = str(uuid4())
        self.good = secrets.token_hex()
        self.bad = secrets.token_hex()
        self.current = self.good
        self.calls = []
        self.actor = Principal(
            uuid4(),
            uuid4(),
            "business_analyst",
            "india:v1",
            "1",
            datetime.now(UTC) + timedelta(minutes=5),
        )

    async def resolve(self, token, name):
        if token == self.bad:
            raise Problem(403, "action_denied")
        if token != self.good:
            raise Problem(401, "unauthenticated")
        return self.actor

    def sdk(self, handlers):
        app = create_api(self.resolve, handlers)
        return KestrelClient(
            "http://localhost", lambda: self.current, transport=httpx.ASGITransport(app=app)
        )

    async def test_presentation_bound_to_successful_read_only(self):
        logical, turn = uuid4(), uuid4()
        path = f"/v1/dashboards/{logical}"
        doc = dict(
            dashboard_id=str(logical),
            revision=1,
            title="Private",
            url_path=f"/bi/dashboard/{logical}/",
            updated_at=NOW,
        )
        orientation = "vertical"

        async def present(call):
            return DashboardPresentation(doc, turn, orientation)

        app = create_api(self.resolve, {"getDashboard": present})
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as http:
            for token, status in ((self.good, 200), (self.bad, 403), (self.good, 503)):
                if status == 503:
                    orientation = "changed"
                response = await http.get(path, headers={"Authorization": "Bearer " + token})
                self.assertEqual(response.status_code, status)
                self.assertIn("no-store", response.headers["cache-control"])
                if status == 200:
                    self.assertEqual(response.json(), doc)
                    self.assertEqual(response.headers["link"], f'</v1/turns/{turn}>; rel="via"')
                    self.assertEqual(response.headers["kestrel-chart-orientation"], orientation)
                else:
                    self.assertNotIn("link", response.headers)
                    self.assertNotIn("kestrel-chart-orientation", response.headers)
                    self.assertNotIn(str(turn), response.text)

    async def exercise(self, name, expected, **kwargs):
        async def mock(call):
            self.calls.append(call)
            return expected

        async with self.sdk({name: mock}) as client:
            method = getattr(client, name)
            self.assertEqual(await method(**kwargs), expected)
            self.current = self.bad
            with self.assertRaises(APIError) as denied:
                await method(**kwargs)
            self.assertEqual(denied.exception.status, 403)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0].operation, name)
        self.assertEqual(self.calls[0].args, kwargs)
        self.assertEqual(self.calls[0].principal, self.actor)

    async def test_list_threads(self):
        await self.exercise("listThreads", {"items": [HISTORY]}, cursor="A?1 & z", limit=2)

    async def test_create_thread(self):
        await self.exercise("createThread", HISTORY, body={"title": "Sales"}, idempotency_key=self.key)

    async def test_get_thread(self):
        await self.exercise("getThread", HISTORY, thread_id=THREAD)

    async def test_list_branches(self):
        await self.exercise("listBranches", {"items": [TOPIC]}, thread_id=THREAD, limit=1)

    async def test_create_branch(self):
        await self.exercise(
            "createBranch", TOPIC | {"version": 0}, thread_id=THREAD, body={}, idempotency_key=self.key
        )

    async def test_list_turns(self):
        await self.exercise(
            "listTurns",
            {"items": [CASES[3]["response"]["payload"]]},
            thread_id=THREAD,
            branch_id=BRANCH,
            limit=100,
        )

    async def test_create_turn(self):
        await self.exercise(
            "createTurn",
            TICKET,
            thread_id=THREAD,
            body=CASES[0]["request"]["payload"],
            idempotency_key=self.key,
        )

    async def test_get_turn(self):
        await self.exercise("getTurn", CASES[1]["response"]["payload"], turn_id=TURN)

    async def test_get_turn_events(self):
        async def replay(call):
            offset = call.args.get("last_event_id", 0)
            self.calls.append(offset)
            if offset == 6:
                return None
            if offset > 6:
                raise Problem(409, "event_ahead")

            async def stream():
                yield None
                for event in EVENTS[offset : offset + 3]:
                    yield event

            return stream()

        async with self.sdk({"getTurnEvents": replay}) as client:
            seen = []
            for offset in (0, 3, 6):
                async with client.getTurnEvents(turn_id=TURN, last_event_id=offset) as response:
                    self.assertEqual(response.status_code, 204 if offset == 6 else 200)
                    self.assertIn("no-store", response.headers["cache-control"])
                    async for line in response.aiter_lines():
                        if line.startswith("data: "):
                            seen.append(json.loads(line[6:]))
            self.assertEqual(seen, EVENTS)
            with self.assertRaises(APIError) as ahead:
                async with client.getTurnEvents(turn_id=TURN, last_event_id=7):
                    self.fail("future cursor")
            self.assertEqual(ahead.exception.status, 409)
            self.current = self.bad
            with self.assertRaises(APIError) as denied:
                async with client.getTurnEvents(turn_id=TURN):
                    self.fail("unauthorized stream")
            self.assertEqual(denied.exception.status, 403)
        self.assertEqual(self.calls, [0, 3, 6, 7])

    async def test_clarify_turn(self):
        await self.exercise(
            "clarifyTurn",
            TICKET,
            turn_id=TURN,
            idempotency_key=self.key,
            body=CASES[2]["request"]["payload"],
        )

    async def test_cancel_turn(self):
        await self.exercise("cancelTurn", TICKET, turn_id=TURN, idempotency_key=self.key)

    async def test_submit_feedback(self):
        await self.exercise(
            "submitFeedback",
            {"turn_id": TURN, "feedback_id": str(uuid4())},
            turn_id=TURN,
            idempotency_key=self.key,
            body={"category": "wrong_filter"},
        )

    async def test_get_result(self):
        page = CASES[4]["response"]["payload"]
        await self.exercise("getResult", page, result_id=page["result_id"], limit=5, cursor="next/5+1")

    async def test_get_dashboard(self):
        result = CASES[8]["response"]["payload"]
        await self.exercise("getDashboard", result, dashboard_id=result["dashboard_id"])

    async def test_revise_dashboard(self):
        await self.exercise(
            "reviseDashboard",
            CASES[9]["response"]["payload"],
            dashboard_id=CASES[8]["response"]["payload"]["dashboard_id"],
            idempotency_key=self.key,
            body=CASES[9]["request"]["payload"],
        )

    async def test_lost_command_response(self):
        receipts = {}
        effects = []

        async def accept(call):
            key = call.args["idempotency_key"]
            if key in receipts:
                return receipts[key]
            receipts[key] = TICKET
            effects.append(key)
            raise ConnectionError("private marker")

        args = dict(thread_id=THREAD, body=CASES[0]["request"]["payload"], idempotency_key=self.key)
        async with self.sdk({"createTurn": accept}) as client:
            with self.assertRaises(APIError) as lost:
                await client.createTurn(**args)
            self.assertEqual(lost.exception.status, 503)
            self.assertNotIn("private marker", str(lost.exception.problem))
            self.assertEqual(await client.createTurn(**args), TICKET)
        self.assertEqual(effects, [self.key])

    async def test_raw_requests(self):
        app = create_api(self.resolve, {})
        async with httpx.AsyncClient(
            base_url="http://localhost", transport=httpx.ASGITransport(app=app)
        ) as api:
            auth = {"Authorization": "Bearer " + self.good}
            post = auth | {"Idempotency-Key": self.key, "Content-Type": "application/json"}
            path = f"/v1/threads/{THREAD}/turns"
            for method, route, headers, raw, status in (
                ("GET", "/v1/threads", {}, b"", 401),
                ("GET", "/v1/threads?limit=5&limit=2", auth, b"", 400),
                ("GET", "/v1/threads?token=secret", auth, b"", 400),
                ("GET", "/v1/threads?limit=101", auth, b"", 422),
                ("GET", f"{path}?branch_id={BRANCH}&order=newest&order=oldest", auth, b"", 400),
                ("GET", f"{path}?branch_id={BRANCH}&order=desc", auth, b"", 422),
                ("GET", f"{path}?branch_id={BRANCH}&order=newest", auth, b"", 503),
                ("GET", "/v1/threads", auth, b"", 503),
                ("POST", path, auth, b"{}", 400),
                ("POST", path, post, b'{"text":"a","text":"b"}', 400),
                ("POST", path, post, b'{"tenant_id":"hidden"}', 422),
                ("POST", path, post, b"x" * 65537, 413),
                ("POST", path, post | {"Content-Encoding": "gzip"}, b"{}", 415),
                ("POST", f"/v1/turns/{TURN}/cancel", post, b"{}", 400),
            ):
                response = await api.request(method, route, headers=headers, content=raw)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.headers["cache-control"], "private, no-store")
                self.assertEqual(set(decode(response.content)), {"request_id", "code", "detail"})
                self.assertNotIn("hidden", response.text)

    def test_map_drift(self):
        with (ROOT / "parallel/mac/operations.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        verify(rows)
        for changed in (
            rows[1:],
            rows[1:] + rows[1:2],
            [rows[0] | {"test": "unknown"}, *rows[1:]],
            [rows[0] | {"handler": "wrong"}, *rows[1:]],
        ):
            with self.assertRaises(ValueError):
                verify(changed)
