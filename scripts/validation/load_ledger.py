"""K36. Join caller, durable control and warehouse rows inside one disposable stage."""

from scripts.validation.compose_core import require
from scripts.validation.compose_drafts import sql
from scripts.validation.load_browser import CAP, uid
from src.kestrel.http.contract import decode

# The control and warehouse queries run after the offered users have finished.
# Each matches only this wave. No role, token, SQL text or prompt is exported.
CONTROL = """
SELECT jsonb_build_object(
  'correlation',t.correlation_id,'ticket',t.turn_id,'thread',t.thread_id,'owner',h.owner_id,
  'status',t.status,'attempt',t.attempt,'version',b.version,'expected',t.expected_version,
  'op',o.operation_id,'effect',o.status,'result',r.result_id,
  'cohort',s.state#>>'{analysis,cohort,result_id}',
  'scoped',p.disabled_at IS NULL AND cat.status='active' AND cat.source_revision='synthetic-sales-v2'
       AND e.can_analyze AND e.read_result AND NOT e.edit_dashboard AND NOT e.view_dashboard
       AND e.role_name='business_analyst' AND e.scope_ref=t.admitted_scope
       AND t.admitted_policy=e.policy_revision::text AND e.scope_ref=r.scope_ref
       AND o.kind='query' AND s.result_id=r.result_id AND r.revoked_at IS NULL
       AND r.expires_at>clock_timestamp() AND b.head_state_id=s.state_id,
  'request',i.request_key,'idempotent',i.http_status=202,
  'terminal',ev.terminal,'queue_ms',floor(extract(epoch FROM ev.claimed-ev.queued)*1000),
  'service_ms',floor(extract(epoch FROM ev.settled-ev.claimed)*1000),
  'transports', ARRAY(SELECT jsonb_build_object(
     'n',a.transport,'call',a.call_kind,'status',a.status,'runtime',a.runtime_id,
     'bound',a.correlation_id=t.correlation_id AND a.lease_attempt=t.attempt,
     'elapsed_ms',floor(extract(epoch FROM a.ended_at-a.started_at)*1000))
     FROM kestrel.inference_attempts a WHERE a.tenant_id=t.tenant_id AND a.turn_id=t.turn_id
     ORDER BY transport LIMIT 7)
)
FROM kestrel.turns t
JOIN kestrel.threads h USING(tenant_id,thread_id)
JOIN kestrel.branches b USING(tenant_id,thread_id,branch_id)
LEFT JOIN kestrel.idempotency i ON i.tenant_id=t.tenant_id AND i.principal_id=h.owner_id
  AND i.action='createTurn' AND i.receipt->>'turn_id'=t.turn_id::text
JOIN kestrel.principals p ON (p.tenant_id,p.principal_id)=(t.tenant_id,h.owner_id)
JOIN kestrel.entitlements e ON (e.tenant_id,e.principal_id)=(p.tenant_id,p.principal_id)
LEFT JOIN kestrel.catalogue_releases cat ON (t.tenant_id,t.catalogue_id)=(cat.tenant_id,cat.catalogue_id)
LEFT JOIN kestrel.operations o ON (t.tenant_id,t.turn_id)=(o.tenant_id,o.turn_id)
LEFT JOIN kestrel.results r ON (o.tenant_id,o.operation_id)=(r.tenant_id,r.operation_id)
LEFT JOIN kestrel.analysis_states s ON (s.tenant_id,s.turn_id)=(t.tenant_id,t.turn_id)
CROSS JOIN LATERAL (
    SELECT min(created_at) FILTER(WHERE status='queued') queued,
           min(created_at) FILTER(WHERE status='running') claimed,
           max(created_at) FILTER(WHERE status IN ('succeeded','failed','denied','cancelled')) settled,
           count(*) FILTER(WHERE status IN ('succeeded','failed','denied','cancelled')) terminal
    FROM kestrel.turn_events ev WHERE (ev.tenant_id,ev.turn_id)=(t.tenant_id,t.turn_id)
) ev
WHERE t.tenant_id='10000000-0000-4000-8000-000000000001'
 AND (i.request_key=ANY(:'keys'::uuid[]) OR t.turn_id=ANY(:'tickets'::uuid[])
    OR t.correlation_id=ANY(:'correlations'::uuid[])) LIMIT 21
"""

WAREHOUSE = """
SELECT jsonb_build_object('owner',principal_id,'op',operation_id,'result',result_id,
     'ready',status='ready' AND scope_ref='india:v1'
             AND revoked_at IS NULL AND expires_at>clock_timestamp())
FROM kestrel_jobs.receipts
WHERE tenant_id='10000000-0000-4000-8000-000000000001' AND operation_id=ANY(:'ops'::uuid[]) LIMIT 21
"""


def array(values):
    ids = [v for v in values if v is not None]
    require(len(ids) <= 20 and len(ids) == len(set(ids)) and all(map(uid, ids)), "unique stage IDs")
    return "{" + ",".join(ids) + "}"


def index(raw, key):
    require(len(raw) <= CAP, "ledger size")
    values = [decode(line, 4096) for line in raw.splitlines()]
    out = {v[key]: v for v in values}
    require(len(out) == len(values) <= 20, "one receipt per requested ID")
    return out


def lookup(run, service, query, **params):
    # Bind only validated canonical UUIDs. Feed variables to psql over a
    # private pipe instead of disclosing opaque identifiers in its argv.
    prefix = "".join(f"\\set {key} '{array(values)}'\n" for key, values in params.items())
    return sql(run, service, prefix + query)


def bind_receipt(record, actual):
    """Bind the original source identity even before a control result exists."""
    receipt = actual.get(record["op"])
    matched = bool(
        receipt
        and uid(record["op"])
        and receipt["op"] == record["op"]
        and receipt["owner"] == record["owner"]
    )
    ready = matched and receipt["ready"] is True and uid(receipt["result"])
    record["dispatch_seen"] = matched
    # This identifier stays in process. The public summary contains counts only.
    record["warehouse_result"] = receipt["result"] if ready else None
    record["witness"] = ready and receipt["result"] == record["result"]


def ledger(run, rows):
    control = index(
        lookup(
            run,
            "control",
            CONTROL,
            keys=[v["request"] for v in rows],
            tickets=[v["ticket"] for v in rows],
            correlations=[v["correlation"] for v in rows],
        ),
        "correlation",
    )
    actual = index(lookup(run, "warehouse", WAREHOUSE, ops=[v["op"] for v in control.values()]), "op")
    for record in control.values():
        bind_receipt(record, actual)
    return control


def totals(run):
    counts = sql(
        run,
        "control",
        """SELECT
      (SELECT count(*) FROM kestrel.turns), (SELECT count(*) FROM kestrel.turns WHERE status='succeeded'),
      (SELECT count(*) FROM kestrel.operations), (SELECT count(*) FROM kestrel.results),
      (SELECT count(*) FROM kestrel.idempotency WHERE action='createTurn'),
      (SELECT count(*) FROM kestrel.analysis_states), (SELECT count(*) FROM kestrel.inference_attempts),
      (SELECT count(*) FROM kestrel.dashboard_revisions)""",
    )
    receipts = sql(
        run,
        "warehouse",
        """SELECT count(*),count(DISTINCT operation_id),
      count(*) FILTER(WHERE status='ready' AND revoked_at IS NULL)
      FROM kestrel_jobs.receipts""",
    )
    return tuple(map(int, counts.split(b"|") + receipts.split(b"|")))
