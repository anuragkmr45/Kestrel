"""K36. A full queue, cancellation and worker loss after a committed warehouse result."""

import asyncio
from contextlib import AsyncExitStack
from dataclasses import dataclass
from time import monotonic, sleep

from checks.journey import frozen
from scripts.validation.compose_core import client, key, posture, rejected, require
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_load import evidence_path, write
from scripts.validation.compose_monitor import report
from scripts.validation.load_browser import uid
from scripts.validation.load_fixture import origin, sessions, stage
from scripts.validation.load_ledger import ledger, totals
from scripts.validation.load_resources import containers, host, safe
from scripts.validation.load_score import Audit
from src.kestrel.http.transport import APIError

USERS = 20
# Only in this newly allocated QA control database. Pause *after* the independent
# warehouse commit. The trigger fails closed if the test misses its time window.
BLOCK = """
BEGIN;
CREATE FUNCTION kestrel.qa_result_boundary() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog AS $$
BEGIN
   PERFORM pg_advisory_xact_lock(8121,36);
   PERFORM pg_sleep(2.4);
   RAISE EXCEPTION 'QA boundary missed';
END $$;
CREATE TRIGGER qa_result_boundary BEFORE INSERT ON kestrel.results
FOR EACH ROW EXECUTE FUNCTION kestrel.qa_result_boundary();
COMMIT;
"""
PAUSED = """
SELECT count(*) FROM pg_stat_activity a JOIN pg_locks l USING(pid)
WHERE a.datname=current_database() AND a.usename='k_worker' AND a.wait_event='PgSleep'
AND l.locktype='advisory' AND l.classid=8121 AND l.objid=36 AND l.granted
"""
UNBLOCK = """
BEGIN;
SET LOCAL lock_timeout='5s';
DROP TRIGGER qa_result_boundary ON kestrel.results;
DROP FUNCTION kestrel.qa_result_boundary();
COMMIT;
"""


@dataclass(frozen=True, repr=False)
class Original:
    owner: str
    operation: str
    result: str

    @classmethod
    def before_restart(cls, row):
        require(
            row["dispatch_seen"] is True
            and uid(row["op"])
            and uid(row["warehouse_result"])
            and row["result"] is None
            and row["effect"] == "dispatching"
            and row["terminal"] == 0
            and row["attempt"] == 1,
            "original ready warehouse receipt before restart",
        )
        return cls(row["owner"], row["op"], row["warehouse_result"])

    def settled(self, row):
        require(
            row["owner"] == self.owner
            and row["op"] == self.operation
            and row["witness"] is True
            and row["warehouse_result"] == row["result"] == self.result,
            "original warehouse result settled",
        )


async def prepare(api):
    thread = await api.createThread(idempotency_key=key(), body={"title": "Synthetic recovery"})
    return {
        "thread_id": thread["thread_id"],
        "idempotency_key": key(),
        "body": {
            "text": frozen()["turns"][0]["input"],
            "expected_version": 0,
            "branch_id": thread["root_branch_id"],
        },
    }


async def overloaded(api, request):
    try:
        await api.createTurn(**request)
    except APIError as exc:
        require(
            exc.status == 429 and exc.problem["code"] == "admission_limited" and exc.retry_after == "2",
            "backpressure contract",
        )
        return
    raise RuntimeError("Unexpected admission")


def positions(run, rows):
    actual = ledger(run, rows)
    require(len(actual) == USERS, "one durable admission per caller")
    by_ticket = {a["ticket"]: a for a in actual.values()}
    ordered = []
    for i, r in enumerate(rows, 1):
        a = by_ticket[r["ticket"]]
        require(
            a["request"] == r["request"]
            and a["idempotent"] is True
            and a["thread"] == r["thread"]
            and a["owner"] == f"40000000-0000-4000-8000-{i:012d}"
            and uid(a["correlation"]),
            "owner and original receipt",
        )
        ordered.append(a)
    return ordered


def cut(run):
    sql(run, "control", BLOCK)
    run("up", "-d", "--no-build", "--no-deps", "--pull", "never", "worker")
    end = monotonic() + 18
    while sql(run, "control", PAUSED) != b"1":
        require(monotonic() < end, "worker at committed boundary")
        # Each iteration opens a short-lived psql over the isolated socket.
        sleep(0.10)
    run("kill", "-s", "SIGKILL", "worker")
    start = monotonic()
    sql(run, "control", UNBLOCK)
    require(totals(run) == (20, 0, 1, 0, 20, 0, 0, 0, 1, 1, 1), "sole pre-crash receipt")
    return start


async def verify_view(api, args, ticket, record, expected):
    require(await api.createTurn(**args) == ticket, "original ticket on replay")
    item = await api.getTurn(turn_id=ticket["turn_id"])
    require(item["status"] == expected, "API terminal status")
    if expected == "cancelled":
        require(
            not record["op"]
            and not record["witness"]
            and not record["result"]
            and "answer" not in item
            and "result_id" not in item,
            "cancelled before claim",
        )
        return
    require(
        record["witness"]
        and record["scoped"]
        and record["status"] == record["effect"] == "succeeded"
        and record["result"] == item["result_id"]
        and record["version"] == item["committed_version"] == 1
        and "INR 400.00" in item["answer"],
        "exact recovered answer",
    )
    visible = await api.getResult(result_id=item["result_id"])
    require(
        visible["rows"] == [["400.00"]] and visible["analysis"] == item["analysis"], "owner result read"
    )


async def drill(trial, baseline):
    run = trial.compose
    safe(host(), baseline)
    require(
        totals(run) == (0,) * 11 and not run("ps", "-q", "worker").stdout.strip(), "new empty project"
    )
    async with AsyncExitStack() as stack, asyncio.timeout(110):
        clients = [
            await stack.enter_async_context(client(origin(trial), value))
            for value in sessions(trial, USERS)
        ]
        requests = await asyncio.gather(*(prepare(api) for api in clients))
        extra = await prepare(clients[0])
        start = monotonic()
        tickets = await asyncio.gather(
            *(api.createTurn(**args) for api, args in zip(clients, requests, strict=True))
        )
        admission = round(1000 * (monotonic() - start))
        rows = [
            {
                "request": req["idempotency_key"],
                "thread": req["thread_id"],
                "correlation": None,
                "ticket": t["turn_id"],
            }
            for req, t in zip(requests, tickets, strict=True)
        ]
        offered = positions(run, rows)
        require(
            all(
                r["status"] == "queued" and r["attempt"] == r["terminal"] == 0 and not r["op"]
                for r in offered
            ),
            "accepted once and queued",
        )
        await overloaded(clients[0], extra)
        require(tickets[0] == await clients[0].createTurn(**requests[0]), "replay at capacity")
        pressure = report(run, "api")["work"]
        require(
            pressure["counts"].get("queued") == 20 and "queue_pressure" in pressure["alerts"],
            "queue alert",
        )
        await rejected(clients[1].cancelTurn(turn_id=tickets[0]["turn_id"], idempotency_key=key()), 404)
        await clients[-1].cancelTurn(turn_id=tickets[-1]["turn_id"], idempotency_key=key())
        print(
            "PASS 20 queued, next refused, duplicate replayed, foreign cancellation denied, one owner cancellation. Batch ms",
            admission,
            flush=True,
        )
        stopped = await asyncio.to_thread(cut, run)
        interrupted = positions(run, rows)
        (victim,) = [i for i, r in enumerate(interrupted) if r["status"] == "running"]
        require(interrupted[-1]["status"] == "cancelled", "owner cancellation")
        original = Original.before_restart(interrupted[victim])
        print("PASS one ready receipt bound to the interrupted owner and operation", flush=True)
        run(
            "up",
            "--no-deps",
            "-d",
            "--wait",
            "--no-build",
            "--force-recreate",
            "--pull",
            "never",
            "worker",
        )
        posture(run)
        async with asyncio.timeout(65):
            while (
                sql(
                    run,
                    "control",
                    "SELECT count(*) FROM kestrel.turns WHERE status NOT IN ('succeeded','cancelled')",
                )
                != b"0"
            ):
                await asyncio.sleep(0.55)
        elapsed = round(1000 * (monotonic() - stopped))
        recovered = positions(run, rows)
        original.settled(recovered[victim])
        for i, (a, b) in enumerate(zip(offered, recovered, strict=True)):
            require(
                a["correlation"] == b["correlation"]
                and b["terminal"] == 1
                and not b["transports"]
                and b["attempt"] == (2 if i == victim else 0 if i == USERS - 1 else 1),
                "single terminal event per ID",
            )
            await verify_view(
                clients[i], requests[i], tickets[i], b, "cancelled" if i == USERS - 1 else "succeeded"
            )
        await rejected(clients[-1].getResult(result_id=recovered[victim]["result"]), 404)
        visible = round(1000 * (monotonic() - stopped))
        require(
            totals(run) == (20, 19, 19, 19, 20, 19, 0, 0, 19, 19, 19), "all accepted IDs reconciled once"
        )
        containers(run)
        for role in ("api", "worker"):
            state = report(run, role)["work"]
            require(not state["alerts"] and not any(state["counts"].values()), "idle after recovery")
        safe(host(), baseline)
        audit = Audit(USERS)
        rows = [
            {
                "position": i + 1,
                "correlation_ref": audit.tag(r["correlation"]),
                "ticket_ref": audit.tag(r["ticket"]),
                "operation_ref": audit.tag(r["op"]),
                "result_ref": audit.tag(r["result"]),
                "attempts": r["attempt"],
                "status": r["status"],
                "queue_ms": r["queue_ms"],
                "service_ms": r["service_ms"],
            }
            for i, r in enumerate(recovered)
        ]
        return {
            "admit_ms": admission,
            "recovered_ms": elapsed,
            "readback_ms": visible,
            "refused": 1,
            "reconciled": 1,
            "positions": rows,
        }


def main():
    baseline = host()
    safe(baseline, baseline)
    with stage(USERS, worker=False) as trial:
        result = asyncio.run(drill(trial, baseline))
    folder = evidence_path()
    write(folder, "overload.json", result)
    print("OBS private drill", folder.name, flush=True)
    print(
        "PASS original warehouse result preserved. 19 reads and one cancellation. Terminal ms",
        result["recovered_ms"],
        "owner checks ms",
        result["readback_ms"],
    )


if __name__ == "__main__":
    main()
