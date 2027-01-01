"""Exercise the synthetic period projection with isolated fault settings and durable attempts."""

import asyncio
import json
from uuid import UUID

import httpx

from checks.period import VARIANTS
from scripts.validation.compose_core import ask, client, key, require, session
from scripts.validation.project import disposable, docker, loopback

EXCLUDE = "Show India net revenue in 2025 excluding product F."
KEEP = "Keep these filters for 2024."


def evidence(run, turn):
    # Server-generated UUID only. Return counts and enums, never analyst text.
    ident = str(UUID(turn))
    counts = run(
        "exec",
        "-T",
        "control",
        "psql",
        "-XAtq",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "postgres",
        "-d",
        "kestrel_control",
        "-c",
        f"""SELECT coalesce(string_agg(a.call_kind||'/'||a.status,',' ORDER BY a.transport),''),
        (SELECT count(*) FROM kestrel.operations WHERE turn_id='{ident}'),
        (SELECT b.version FROM kestrel.branches b JOIN kestrel.turns t USING (tenant_id,branch_id)
            WHERE t.turn_id='{ident}') FROM kestrel.inference_attempts a WHERE a.turn_id='{ident}'""",
    )
    return counts.stdout.strip().decode("ascii")


async def fault_case(api, run, fault, *, phrase=KEEP):
    thread = await api.createThread(idempotency_key=key(), body={"title": "Synthetic period"})
    first = await ask(api, thread, 0, EXCLUDE)
    require(
        "INR 350.00" in first["answer"] and evidence(run, first["turn_id"]) == "|1|1", "deterministic"
    )
    args = dict(
        thread_id=thread["thread_id"],
        idempotency_key=key(),
        body={"branch_id": thread["root_branch_id"], "expected_version": 1, "text": phrase},
    )
    ticket = await api.createTurn(**args)
    async with asyncio.timeout(35):
        while True:
            turn = await api.getTurn(turn_id=ticket["turn_id"])
            if turn["status"] not in ("running", "queued"):
                break
            await asyncio.sleep(0.18)
    require(ticket == await api.createTurn(**args), "replay")
    outcomes = {
        "none": ("succeeded", "health/probe,analysis/answered|1|2"),
        "repair": ("succeeded", "health/probe,analysis/invalid,health/probe,repair/answered|1|2"),
        "invalid": ("failed", "health/probe,analysis/invalid,health/probe,repair/invalid|0|1"),
        "capacity": ("failed", "health/probe,analysis/rejected|0|1"),
        "unavailable": ("succeeded", "|1|2"),
        "remote": ("succeeded", "|1|2"),
    }
    target, attempts = outcomes.get(fault, ("reconciling", "health/probe,analysis/unknown|0|1"))
    require(turn["status"] == target, fault + " status " + turn["status"])
    found = evidence(run, turn["turn_id"])
    require(found == attempts, fault + " counters " + found)
    if target == "succeeded":
        require(
            turn["answer"] == "India net revenue in 2024 excluding F was INR 180.00.", fault + " amount"
        )
        page = await api.getResult(result_id=turn["result_id"])
        require(
            page["rows"] == [["180.00"]] and turn["analysis"]["filters"] == first["analysis"]["filters"],
            fault + " readback",
        )
    else:
        require("result_id" not in turn and "answer" not in turn, fault + " no effect")
    if target == "reconciling":
        run("up", "-d", "--no-deps", "--force-recreate", "--wait", "worker")
        await asyncio.sleep(1)
        latest = await api.getTurn(turn_id=turn["turn_id"])
        require(
            latest["status"] == "reconciling" and evidence(run, turn["turn_id"]) == attempts,
            "no blind retry",
        )
        other = await api.createThread(idempotency_key=key(), body={"title": "Unrelated deterministic"})
        require("INR 400.00" in (await ask(api, other, 0, "Show India revenue in 2025."))["answer"])
    print("PASS Docker simulation", fault, target, "durable transport counters and branch", flush=True)


async def verify(faults):
    options = dict(KESTREL_WEB_PORT=loopback(), KESTREL_MOCK_FAULT=faults[0])
    with disposable("compose.test.yaml", **options) as trial:
        run = trial.compose
        run("up", "-d", "--wait", "web", "worker", "mock")
        ref = run("ps", "-q", "mock").stdout.strip().decode()
        (record,) = json.loads(docker("inspect", ref).stdout)
        require(
            record["HostConfig"]["NetworkMode"] == "none"
            and record["HostConfig"]["ReadonlyRootfs"]
            and not record["HostConfig"]["PortBindings"]
            and len(record["Mounts"]) == 1
            and record["Mounts"][0]["Destination"] == "/run/kestrel/mock",
            "fixture isolation",
        )
        origin = "http://127.0.0.1:" + options["KESTREL_WEB_PORT"]
        async with client(origin, session(trial, "analyst")) as api:
            for i, fault in enumerate(faults):
                if fault == "unavailable":
                    run("stop", "mock")
                elif i:
                    trial.env["KESTREL_MOCK_FAULT"] = fault
                    run("up", "-d", "--no-deps", "--force-recreate", "--wait", "mock")
                await fault_case(api, run, fault)
                if fault == "none":
                    for _, phrase in VARIANTS[1:]:
                        await fault_case(api, run, fault, phrase=phrase)
                    print("PASS K23 Docker 10 language controls with independent seeds")
        if "unavailable" in faults:
            trial.env["INFERENCE_MODE"] = "remote"
            run("up", "-d", "--wait", "api", "worker", "web")
            async with httpx.AsyncClient(base_url=origin, trust_env=False) as http:
                require((await http.get("/readyz")).json()["inference"] == "remote-unavailable")
            async with client(origin, session(trial, "analyst")) as api:
                await fault_case(api, run, "remote")
        logs = run("logs", "mock", "worker", "api").stdout
        require(
            not any(
                value in logs
                for value in (
                    b"Bearer ",
                    b"INR ",
                    b"synthetic-india",
                    EXCLUDE.encode(),
                    *(phrase.encode() for _, phrase in VARIANTS),
                )
            ),
            "log policy",
        )


async def main():
    await verify(("none", "repair", "invalid", "capacity", "unavailable", "interrupt"))
    for fault in ("error", "timeout"):
        await verify((fault,))


if __name__ == "__main__":
    asyncio.run(main())
