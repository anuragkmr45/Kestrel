"""R09. Observe automatic compression and recovery in an isolated CPU worker."""

import asyncio

from scripts.validation.compose_core import ask, client, key, rejected, require, session
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_mock import EXCLUDE, evidence
from scripts.validation.project import disposable, loopback


async def compressed(run, wanted, *, seconds=12):
    async with asyncio.timeout(seconds):
        while True:
            seen = sql(
                run,
                "control",
                """SELECT count(*),max(branch_version),max(cardinality(source_turn_ids)),
                    (SELECT count(*) FROM kestrel.summary_work) FROM kestrel.summaries""",
            )
            if seen == wanted:
                return
            await asyncio.sleep(0.3)


async def verify(trial):
    run = trial.compose
    run("up", "-d", "--wait", "web", "worker", "mock")
    origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
    async with client(origin, session(trial, "analyst")) as api:
        thread = await api.createThread(idempotency_key=key(), body={"title": "Memory probe"})
        first = await ask(api, thread, 0, EXCLUDE)
        require(first["answer"].endswith("350.00."))
        for v in range(1, 8):
            turn = await ask(api, thread, v, "Keep these filters for 2024.")
            require(turn["analysis"]["filters"] == first["analysis"]["filters"])
            require(turn["answer"].endswith("180.00."))
        await compressed(run, b"1|8|5|0")
        require(evidence(run, turn["turn_id"]) == "health/probe,analysis/answered|1|8")
        print("PASS R09 eight committed turns, five older sources and one automatic summary", flush=True)

        run("up", "-d", "--wait", "--no-deps", "--force-recreate", "worker")
        require(await api.getTurn(turn_id=turn["turn_id"]) == turn)
        fresh = await ask(api, thread, 8, "Keep these filters for 2025.")
        require(fresh["answer"] == first["answer"] and fresh["analysis"] == first["analysis"])
        require(evidence(run, fresh["turn_id"]) == "health/probe,analysis/answered|1|9")
        await compressed(run, b"1|8|5|0")

        # In this fresh QA project only, revoke the oldest cited receipt.
        changed = sql(
            run,
            "warehouse",
            """UPDATE kestrel_jobs.receipts SET revoked_at=clock_timestamp()
                WHERE result_id=:'source'::uuid RETURNING 1""",
            source=first["result_id"],
        )
        require(changed == b"1")
        await rejected(api.getResult(result_id=first["result_id"]), 404)
        follow = await ask(api, thread, 9, "Keep these filters for 2024.")
        require(follow["answer"] == turn["answer"] and follow["analysis"] == turn["analysis"])
        require(evidence(run, follow["turn_id"]) == "health/probe,analysis/answered|1|10")
        await compressed(run, b"1|8|5|0")
        require(
            sql(
                run,
                "control",
                """SELECT count(*),
            (SELECT count(*) FROM kestrel.inference_attempts WHERE call_kind='analysis')
            FROM kestrel.operations""",
            )
            == b"10|9"
        )
        print(
            "PASS R09 replacement and receipt withdrawal, exclusion retained, ten reads and nine simulated generations"
        )


if __name__ == "__main__":
    with disposable(
        "compose.test.yaml", KESTREL_WEB_PORT=loopback(), KESTREL_MOCK_FAULT="none"
    ) as trial:
        asyncio.run(verify(trial))
