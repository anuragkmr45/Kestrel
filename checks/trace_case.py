"""R03 local synthetic replay. The fixed ID is injected by the test, never by HTTP."""

import asyncio
import json
import secrets
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx

from src.kestrel.domain.identity import Principal
from src.kestrel.http.contract import ROOT
from src.kestrel.http.routes import Problem, create_api
from src.kestrel.telemetry import Tracer

FIXTURE = UUID("34c76e6c-83ef-43f1-84ab-e62357061438")


async def replay():
    events = []
    trace = Tracer(events.append)
    case = json.loads((ROOT / "examples/api/cohort.json").read_text())[0]
    ticket = case["response"]["payload"]
    marker = secrets.token_hex()
    secret = secrets.token_hex()
    jobs = asyncio.Queue(maxsize=1)

    async def auth(token, _name):
        if token != secret:
            raise Problem(401, "unauthenticated")
        return Principal(
            uuid4(),
            uuid4(),
            "business_analyst",
            "india:v1",
            "1",
            datetime.now(UTC) + timedelta(minutes=5),
        )

    async def admit(call):
        jobs.put_nowait((call.request_id, call.args["body"]["text"]))
        return ticket

    async def worker():
        correlation_id, private_input = await jobs.get()
        with trace.worker(correlation_id, "resolve"):
            assert private_input == marker
            return correlation_id

    api = create_api(auth, {"createTurn": admit}, tracer=trace)
    path = "/v1/threads/" + ticket["thread_id"] + "/turns"
    headers = {
        "Authorization": "Bearer " + secret,
        "Idempotency-Key": str(uuid4()),
        "X-Request-Id": marker,
        "traceparent": marker,
    }
    async with httpx.AsyncClient(
        base_url="http://localhost", transport=httpx.ASGITransport(app=api)
    ) as cli:
        with patch("src.kestrel.telemetry.uuid4", return_value=FIXTURE):
            response = await cli.post(
                path, headers=headers, json=case["request"]["payload"] | {"text": marker}
            )
        assert response.status_code == 202 and response.headers["x-request-id"] == str(FIXTURE)
        assert await asyncio.wait_for(worker(), 1) == FIXTURE
        denied = await cli.post(path, headers=headers | {"Authorization": "Bearer " + marker}, json={})
        assert (
            denied.status_code == 401 and denied.json()["request_id"] == denied.headers["x-request-id"]
        )
        assert denied.headers["x-request-id"] != str(FIXTURE) and jobs.empty()
    try:
        with trace.worker(uuid4(), "resolve"):
            raise RuntimeError(marker)
    except RuntimeError:
        pass
    raw = "\n".join(events)
    assert not any(
        item in raw for item in (marker, secret, ticket["turn_id"], headers["Idempotency-Key"])
    )
    spans = [json.loads(event) for event in events]
    assert [item["outcome"] for item in spans] == ["ok", "ok", "denied", "error"]
    assert all(item["correlation_id"] == str(FIXTURE) for item in spans[:2])
    assert [item["stage"] for item in spans[:2]] == ["accepted", "resolve"]
    return events[:2]


if __name__ == "__main__":
    print(*asyncio.run(replay()), sep="\n")
