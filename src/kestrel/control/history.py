"""Status, event sequence and authorized content are projected by a single statement."""

from uuid import UUID

from ..http.routes import Call
from . import access
from .pages import Cursors, Listing, instant

SNAPSHOT = """
    SELECT t.created_at,t.turn_id,t.thread_id,t.branch_id,t.expected_version,t.input_text,
        t.status,t.stage,t.event_seq,t.cancel_requested_at,t.answer,t.reason_code,
        s.state->'analysis',coalesce(s.result_id,(t.checkpoint->>'verified_result_id')::uuid),
        t.dashboard_id, q.history, dr.revision
    FROM turns t
    LEFT JOIN analysis_states s ON s.tenant_id=t.tenant_id AND s.turn_id=t.turn_id
    LEFT JOIN operations assembly ON assembly.tenant_id=t.tenant_id AND assembly.turn_id=t.turn_id
      AND assembly.step_key='bi.v1.layout' AND assembly.status='succeeded' AND t.status='succeeded'
    LEFT JOIN dashboard_revisions dr ON dr.tenant_id=t.tenant_id AND dr.dashboard_id=t.dashboard_id
      AND dr.operation_id=assembly.operation_id
    LEFT JOIN LATERAL (
        SELECT jsonb_agg(jsonb_build_object('clarification_id',v.clarification_id,'question',v.question,
            'text',v.reply,'expires_at',v.expires_at) ORDER BY v.created_at, v.clarification_id) history
        FROM (SELECT clarification_id,created_at,question,reply,expires_at FROM clarifications x
              WHERE x.tenant_id=t.tenant_id AND x.turn_id=t.turn_id
              ORDER BY created_at DESC,clarification_id DESC LIMIT 2) v
    ) q ON true
"""
DETAILS = {
    "failed": "The analysis could not be completed.",
    "expired": "The time limit for this request has passed.",
    "denied": "This analysis is unavailable for your current access.",
}


def project(row, call: Call):
    (
        created,
        key,
        thread,
        branch,
        expected,
        text,
        status,
        stage,
        seq,
        cancel_at,
        answer,
        reason,
        analysis,
        result,
        dashboard,
        questions,
        revision,
    ) = row
    out = {
        "created_at": instant(created),
        "turn_id": str(key),
        "thread_id": str(thread),
        "branch_id": str(branch),
        "expected_version": expected,
        "text": text,
        "status": status,
        "stage": stage,
        "last_event_id": seq,
    }
    if cancel_at:
        out["cancel_requested_at"] = instant(cancel_at)
    if status == "succeeded":
        out.update(answer=answer, committed_version=expected + 1)
        if analysis is not None:
            out["analysis"] = analysis
    if status in DETAILS:
        out["problem"] = {
            "code": reason or "analysis_failed",
            "detail": DETAILS[status],
            "request_id": str(call.request_id),
        }
    if result and status in ("succeeded", "failed"):
        out["result_id"] = str(result)
    if dashboard:
        out["dashboard_id"] = str(dashboard)
        if revision:
            out["dashboard_revision"] = revision
    for q in questions or ():
        if q["text"] is not None:
            q.pop("expires_at")
            out.setdefault("clarification_history", []).append(q)
        elif status == "needs_input":
            q.pop("text")
            out["clarification"] = q
    return out


def snapshot(c, call: Call):
    query = SNAPSHOT + f" WHERE t.tenant_id=%s AND t.turn_id=%s AND {access.VISIBLE}"
    row = access.found(
        c.execute(query, (call.principal.tenant_id, UUID(call.args["turn_id"]))).fetchone()
    )
    return project(row, call)


def history(c, call: Call, cursors: Cursors):
    thread, branch = call.args["thread_id"], call.args["branch_id"]
    access.thread(c, thread)
    access.found(
        c.execute(
            "SELECT 1 FROM branches WHERE thread_id=%s AND branch_id=%s", (thread, branch)
        ).fetchone()
    )
    # The database clock alone does not establish a committed boundary. An
    # admission may already have a created_at but still be invisible here.
    # Migration 015 orders all later admissions after the committed head.
    if "cursor" in call.args:
        bound = cursors.listing(c, call)
    else:
        latest = c.execute(
            f"""SELECT t.created_at FROM turns t
            WHERE t.tenant_id=%s AND t.thread_id=%s AND t.branch_id=%s AND {access.VISIBLE}
            ORDER BY t.created_at DESC,t.turn_id DESC LIMIT 1""",
            (call.principal.tenant_id, thread, branch),
        ).fetchone()
        if latest is None:
            return {"items": []}
        bound = Listing(latest[0])
    # Both fragments are server constants. Never insert wire text into SQL.
    newest = call.args.get("order") == "newest"
    direction, seek = ("DESC", "<") if newest else ("ASC", ">")
    with c.cursor(name="turn_page") as rows:
        rows.itersize = 1
        rows.execute(
            SNAPSHOT
            + f""" WHERE t.tenant_id=%s AND t.thread_id=%s AND t.branch_id=%s
            AND t.created_at<=%s AND (%s::timestamptz IS NULL OR (t.created_at,t.turn_id){seek}(%s,%s))
            AND {access.VISIBLE} ORDER BY t.created_at {direction},t.turn_id {direction} LIMIT %s""",
            (
                call.principal.tenant_id,
                thread,
                branch,
                bound.through,
                bound.created_at,
                bound.created_at,
                bound.key,
                call.args.get("limit", 25) + 1,
            ),
        )
        return cursors.page(call, rows, bound, lambda row: project(row, call))
