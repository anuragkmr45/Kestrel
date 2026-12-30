"""K25. CPU comparison in one isolated project, independent branches and one snapshot."""

import argparse
import asyncio
from time import perf_counter_ns
from uuid import UUID

import httpx

from checks.identities import INDIA, TENANT
from checks.positive import cases, score
from scripts.validation.compose_core import ask, client, key, require, session
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_memory import compressed
from scripts.validation.project import disposable, loopback
from src.kestrel.http.contract import decode
from src.kestrel.http.transport import APIError

# Both readbacks use the original session, including when no ticket came back.
POSITION = """t.tenant_id=:'tenant'::uuid AND h.owner_id=:'owner'::uuid
    AND t.thread_id=:'thread'::uuid AND t.branch_id=:'branch'::uuid
    AND t.expected_version=:'version'::bigint"""
# A reconciler can acquire a later lease without dispatching. Only the exact
# unresolved generation referenced by this turn can witness its earlier lease.
ATTEMPTS = """
    'transports', ARRAY(SELECT a.call_kind||'/'||a.status FROM kestrel.inference_attempts a
        WHERE a.tenant_id=t.tenant_id AND a.turn_id=t.turn_id ORDER BY a.transport LIMIT 6),
    'correlated',NOT EXISTS (
        SELECT FROM (SELECT a.*,row_number() OVER(ORDER BY a.transport) n,
                     first_value(a.runtime_id) OVER(ORDER BY a.transport) runtime
            FROM kestrel.inference_attempts a WHERE a.tenant_id=t.tenant_id AND a.turn_id=t.turn_id) attempt
        WHERE correlation_id IS DISTINCT FROM t.correlation_id OR transport<>n
          OR runtime_id<>runtime OR NOT (
            lease_attempt=t.attempt OR (t.status='reconciling' AND lease_attempt<t.attempt
              AND EXISTS (SELECT FROM kestrel.inference_attempts held
                WHERE held.tenant_id=t.tenant_id AND held.turn_id=t.turn_id
                  AND held.attempt_id::text=t.checkpoint->>'proposal_ref'
                  AND held.lease_attempt=attempt.lease_attempt AND held.status IN ('issued','unknown')))))"""


def scope(thread, version):
    return {
        "tenant": TENANT,
        "owner": INDIA,
        "thread": UUID(thread["thread_id"]),
        "branch": UUID(thread["root_branch_id"]),
        "version": version,
    }


class HeldPosition(RuntimeError):
    """Only redacted local evidence. A durable probe does not prove peer arrival."""

    def __init__(self, label, elapsed_us, result, effects):
        self.result = result
        self.effects = effects
        super().__init__(
            f"K25 held {label} after {elapsed_us} us, exact prefix {result['exact']}/10, "
            f"missing {result['missing']}, probes {result['probes']}, "
            f"generations {result['generation_records']}, unsettled {result['unsettled']}, "
            f"operation records at held position {effects}"
        )


def held_position(run, thread, mode, rows, label, elapsed_us):
    # Every session has its own fresh root. A missing/ambiguous admission is
    # never evidence of zero attempts. Never replay to obtain a lost ticket.
    raw = sql(
        run,
        "control",
        f"""SELECT jsonb_build_object({ATTEMPTS},
              'effects', (SELECT count(*) FROM kestrel.operations o
                  WHERE o.tenant_id=t.tenant_id AND o.turn_id=t.turn_id))
            FROM kestrel.turns t JOIN kestrel.threads h USING(tenant_id,thread_id)
            WHERE {POSITION} LIMIT 2""",
        **scope(thread, len(rows)),
    )
    require(len(raw.splitlines()) == 1, f"K25 {label} admission unknown, reconcile")
    saved = decode(raw, 1024)
    require(saved["correlated"] is True, f"K25 {label} transport mismatch, reconcile")
    failed = {"id": label, "transports": saved["transports"], "elapsed_us": elapsed_us}
    return HeldPosition(label, elapsed_us, score(mode, [*rows, failed]), saved["effects"])


def audit(run, thread, version, turn):
    # Keep IDs inside this disposable project. Require the original turn,
    # current grant, exact saved result and independently committed operation.
    raw = sql(
        run,
        "control",
        f"""SELECT jsonb_build_object(
              'role',e.role_name,'snapshot',s.state->>'snapshot_id','analysis',s.state->'analysis',
              'op',r.operation_id,'owner',h.owner_id,'tenant',h.tenant_id,
              'effects', ARRAY(SELECT kind||'/'||status FROM kestrel.operations o
                  WHERE o.tenant_id=t.tenant_id AND o.turn_id=t.turn_id LIMIT 2),
              {ATTEMPTS})
            FROM kestrel.turns t
            JOIN kestrel.threads h USING(tenant_id,thread_id)
            JOIN kestrel.entitlements e ON (e.tenant_id,e.principal_id)=(h.tenant_id,h.owner_id)
            JOIN kestrel.analysis_states s ON (s.tenant_id,s.turn_id)=(t.tenant_id,t.turn_id)
            JOIN kestrel.results r ON (r.tenant_id,r.result_id)=(s.tenant_id,s.result_id)
            JOIN kestrel.operations effect ON (effect.tenant_id,effect.operation_id)=(t.tenant_id,r.operation_id)
            JOIN kestrel.catalogue_releases cat ON (t.tenant_id,t.catalogue_id)=(cat.tenant_id,cat.catalogue_id)
            WHERE t.turn_id=:'turn'::uuid AND t.status='succeeded' AND effect.turn_id=t.turn_id
              AND {POSITION} AND r.result_id=:'result'::uuid
              AND t.admitted_scope=e.scope_ref AND t.admitted_policy=e.policy_revision::text
              AND e.can_analyze AND e.read_result AND r.scope_ref=e.scope_ref
              AND r.revoked_at IS NULL AND r.expires_at>clock_timestamp()
              AND cat.status='active' AND cat.source_revision='synthetic-sales-v2' LIMIT 2""",
        turn=UUID(turn["turn_id"]),
        result=UUID(turn["result_id"]),
        **scope(thread, version),
    )
    require(len(raw.splitlines()) == 1, "one scoped turn and actual operation")
    saved = decode(raw, 16384)
    require(saved.pop("analysis") == turn["analysis"], "saved state")
    actual = sql(
        run,
        "warehouse",
        """SELECT count(*) FROM kestrel_jobs.receipts WHERE tenant_id=:'tenant'::uuid
            AND principal_id=:'owner'::uuid AND operation_id=:'op'::uuid AND result_id=:'result'::uuid
            AND status='ready' AND revoked_at IS NULL AND expires_at>clock_timestamp()""",
        result=UUID(turn["result_id"]),
        **{n: UUID(saved.pop(n)) for n in ("tenant", "owner", "op")},
    )
    return dict(**saved, receipts=int(actual))


async def exercise(trial, mode):
    run = trial.compose
    origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
    case = cases()
    rows = []
    async with client(origin, session(trial, "analyst")) as api:
        thread = await api.createThread(idempotency_key=key(), body={"title": "Period validation"})
        for v, (label, _, statement) in enumerate([("setup", "en", case["setup"]), *case["cases"]]):
            start = perf_counter_ns()
            try:
                turn = await ask(api, thread, v, statement)
                page = await api.getResult(result_id=turn["result_id"])
            except (APIError, httpx.HTTPError, TimeoutError, RuntimeError, ValueError):
                elapsed = (perf_counter_ns() - start) // 1000
                raise held_position(run, thread, mode, rows, label, elapsed) from None
            elapsed = (perf_counter_ns() - start) // 1000
            require(page["analysis"] == turn["analysis"], "result state")
            rows.append(
                dict(
                    id=label,
                    state=turn["analysis"],
                    answer=turn["answer"],
                    version=turn["committed_version"],
                    rows=page["rows"],
                    elapsed_us=elapsed,
                    **audit(run, thread, v, turn),
                )
            )
            result = score(mode, rows)
            require(
                label not in result["failures"], label + " " + str(result["failures"].get(label, []))
            )
            if v == 7:
                await compressed(run, b"1|8|5|0" if mode == "deterministic" else b"2|8|5|0")
    require(result["passed"] and result["fields"] == [90, 90], "session")
    print(
        "PASS K25",
        mode,
        "10/10 reads 90/90 fields",
        result["answered"],
        "answered, client p95 us",
        result["p95_client_us"],
        flush=True,
    )


async def verify(trial):
    run = trial.compose
    run("up", "-d", "--wait", "web", "worker")
    await exercise(trial, "deterministic")
    run("up", "-d", "--wait", "mock")
    await exercise(trial, "simulation")
    require(sql(run, "warehouse", "SELECT count(*) FROM kestrel_jobs.receipts") == b"22")
    require(
        sql(
            run,
            "control",
            """SELECT (SELECT count(*) FROM kestrel.operations),
              (SELECT count(*) FROM kestrel.dashboard_revisions),
              (SELECT count(*) FROM kestrel.inference_attempts),
              (SELECT count(DISTINCT correlation_id) FROM kestrel.inference_attempts),
              (SELECT count(DISTINCT runtime_id) FROM kestrel.inference_attempts)""",
        )
        == b"22|0|20|10|1"
    )
    print(
        "PASS K25 two setups counted separately. 22 receipts, 10 probes and 10 simulated generations, zero dashboard effects."
    )


async def interruption(trial):
    run = trial.compose
    run("up", "-d", "--wait", "web", "worker", "mock")
    try:
        await exercise(trial, "simulation")
    except HeldPosition as hold:
        result = hold.result
        require(
            result["setup_ok"]
            and not result["passed"]
            and result["p95_client_us"] is None
            and result["exact"] == 0
            and result["missing"] == 9
            and result["probes"] == result["generation_records"] == result["unsettled"] == 1
            and result["answered"] == hold.effects == 0,
            "interrupted position accounting",
        )
        require(
            sql(
                run,
                "control",
                """SELECT count(*), count(*) FILTER (WHERE status='reconciling'),
                (SELECT count(*) FROM kestrel.inference_attempts a JOIN kestrel.turns h
                 USING(tenant_id,turn_id) WHERE a.status='unknown' AND a.transport=2
                 AND a.call_kind='analysis' AND a.attempt_id::text=h.checkpoint->>'proposal_ref')
                FROM kestrel.turns""",
            )
            == b"2|1|1"
            and sql(run, "warehouse", "SELECT count(*) FROM kestrel_jobs.receipts") == b"1",
            "only setup committed",
        )
        print("PASS", hold, flush=True)
        return
    raise RuntimeError("Interrupted generation was accepted")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interrupt", action="store_true", help="Lose the first simulation reply")
    args = parser.parse_args()
    with disposable(
        "compose.test.yaml",
        KESTREL_WEB_PORT=loopback(),
        KESTREL_MOCK_FAULT="interrupt" if args.interrupt else "none",
    ) as trial:
        asyncio.run(interruption(trial) if args.interrupt else verify(trial))
