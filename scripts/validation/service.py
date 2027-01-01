"""Inside the test image. The runner has access only to API and QA operator sockets."""

import asyncio

import httpx

from apps.health import HTTP
from apps.session import issue
from checks.journey import frozen
from scripts.validation.compose_core import key, rejected, require, series
from src.kestrel.http.generated.client import KestrelClient


def identity(role):
    token = issue(role)
    return KestrelClient(
        "http://127.0.0.1",
        lambda: token,
        transport=httpx.AsyncHTTPTransport(uds=HTTP, trust_env=False, retries=0),
    )


async def test():
    async with identity("analyst") as api, identity("viewer") as denied:
        thread = await api.createThread(body={"title": "Synthetic comparison"}, idempotency_key=key())
        await rejected(denied.getThread(thread_id=thread["thread_id"]), 404)
        turns = await series(api, thread, frozen()["turns"][:4])
        require(turns[3]["analysis"]["cohort"]["result_id"] == turns[2]["result_id"])
        await rejected(denied.getResult(result_id=turns[3]["result_id"]), 404)
        print("PASS synthetic API, worker, PostgreSQL, T1–4, idempotency and viewer denial")


if __name__ == "__main__":
    asyncio.run(test())
