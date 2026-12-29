"""K25. CPU comparison in one isolated project, independent branches and one snapshot."""

import asyncio
from time import perf_counter_ns
from uuid import UUID

from checks.positive import cases, score
from scripts.validation.compose_core import ask, client, key, require, session
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_memory import compressed
from scripts.validation.project import disposable, loopback
from src.kestrel.http.contract import decode


def audit(run, turn):
    # Keep IDs inside this disposable project. Require the original turn,
    # current grant, exact saved result and independently committed operation.
    raw = sql(
        run,
        "control",
        """SELECT jsonb_build_object(
              'role',e.role_name,'snapshot',s.state->>'snapshot_id','analysis',s.state->'analysis',
              'op',r.operation_id,'owner',h.owner_id,'tenant',h.tenant_id,
              'effects', ARRAY(SELECT kind||'/'||status FROM kestrel.operations o
                  WHERE o.tenant_id=t.tenant_id AND o.turn_id=t.turn_id LIMIT 2),
              'transports', ARRAY(SELECT a.call_kind||'/'||a.status FROM kestrel.inference_attempts a
                  WHERE a.tenant_id=t.tenant_id AND a.turn_id=t.turn_id ORDER BY a.transport LIMIT 6),
              'correlated',NOT EXISTS (
                 SELECT FROM (SELECT a.*,row_number() OVER(ORDER BY a.transport) n
                      FROM kestrel.inference_attempts a WHERE a.tenant_id=t.tenant_id AND a.turn_id=t.turn_id) attempt
                 WHERE correlation_id<>t.correlation_id OR transport<>n OR lease_attempt<>t.attempt))
            FROM kestrel.turns t
            JOIN kestrel.threads h USING(tenant_id,thread_id)
            JOIN kestrel.entitlements e ON (e.tenant_id,e.principal_id)=(h.tenant_id,h.owner_id)
            JOIN kestrel.analysis_states s ON (s.tenant_id,s.turn_id)=(t.tenant_id,t.turn_id)
            JOIN kestrel.results r ON (r.tenant_id,r.result_id)=(s.tenant_id,s.result_id)
            JOIN kestrel.operations effect ON (effect.tenant_id,effect.operation_id)=(t.tenant_id,r.operation_id)
            JOIN kestrel.catalogue_releases cat ON (t.tenant_id,t.catalogue_id)=(cat.tenant_id,cat.catalogue_id)
            WHERE t.turn_id=:'turn'::uuid AND t.status='succeeded' AND effect.turn_id=t.turn_id
              AND t.expected_version+1=:'version'::bigint AND r.result_id=:'result'::uuid
              AND t.admitted_scope=e.scope_ref AND t.admitted_policy=e.policy_revision::text
              AND e.can_analyze AND e.read_result AND r.scope_ref=e.scope_ref
              AND r.revoked_at IS NULL AND r.expires_at>clock_timestamp()
              AND cat.status='active' AND cat.source_revision='synthetic-sales-v2' LIMIT 2""",
        turn=UUID(turn["turn_id"]),
        result=UUID(turn["result_id"]),
        version=turn["committed_version"],
    )
    require(bool(raw), "current sales pin and actual operation")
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
            turn = await ask(api, thread, v, statement)
            page = await api.getResult(result_id=turn["result_id"])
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
                    **audit(run, turn),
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


if __name__ == "__main__":
    with disposable(
        "compose.test.yaml", KESTREL_WEB_PORT=loopback(), KESTREL_MOCK_FAULT="none"
    ) as trial:
        asyncio.run(verify(trial))
