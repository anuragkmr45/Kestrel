"""Owner-only reports on settled dynamic turns. A correction never changes analytical state."""

from uuid import UUID

from apps.interactive.wire import clean, valid
from src.kestrel.http.routes import Problem

CATEGORIES = {
    "wrong_answer",
    "wrong_metric",
    "missing_filter",
    "wrong_grouping",
    "wrong_date",
    "wrong_chart",
    "wrong_definition",
    "interpretation",
}


def plain(value):
    if value is not None:
        clean(value, 300, empty=True)
        valid(value == value.strip() and all(ch not in "<>" for ch in value))
    return value


def submit(c, actor, source, command, key, categories, comment):
    valid(
        type(categories) is list
        and 1 <= len(categories) <= len(CATEGORIES)
        and all(type(k) is str and k in CATEGORIES for k in categories)
        and len(set(categories)) == len(categories)
    )
    valid(type(comment) is str)
    plain(comment)
    tags = sorted(categories)
    c.execute("SELECT pg_advisory_xact_lock(196023,56)")
    found = c.execute(
        """SELECT r.thread_id FROM kestrel.live_requests r
       WHERE r.command_id=%s AND r.accounted AND r.finished_at IS NOT NULL
       AND r.phase IN ('answered','unsupported','clarify')
       AND r.expires_at>clock_timestamp() AND r.policy_revision=%s
       AND r.scope_version=%s AND r.catalogue_id=%s""",
        (command, actor.policy_revision, source.scope_version, source.release),
    ).fetchone()
    if not found:
        raise Problem(404, "result_unavailable")
    if c.execute(
        "SELECT 1 FROM kestrel.live_requests WHERE thread_id=%s AND phase='unknown' LIMIT 1", found
    ).fetchone():
        raise Problem(409, "unresolved_conversation")
    c.execute(
        """INSERT INTO kestrel.live_feedback
       (tenant_id,owner_id,command_id,feedback_id,categories,comment)
       VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
        (actor.tenant_id, actor.principal_id, command, key, tags, comment),
    )
    exact = c.execute(
        """SELECT 1 FROM kestrel.live_feedback
       WHERE feedback_id=%s AND command_id=%s AND categories=%s AND comment=%s""",
        (key, command, tags, comment),
    ).fetchone()
    if not exact:
        raise Problem(409, "feedback_conflict")
    return {"feedback": str(key), "command": str(command), "categories": tags}


def projection(stamp):
    if not stamp:
        return None
    note = plain(stamp["explanation"])
    state = "recorded" if not stamp["revision"] else "corrected" if note else "withdrawn"
    return {
        "state": state,
        "categories": stamp["categories"],
        "revision": stamp["revision"],
        "explanation": note,
    }


def review(db, *, tenant, owner, feedback, revision, reference, explanation):
    """Offline control-owner transaction. None withdraws the last annotation."""
    valid(
        type(revision) is int
        and 1 <= revision <= 64
        and all(isinstance(k, UUID) for k in (tenant, owner, feedback))
    )
    valid(explanation is None or bool(plain(explanation)))
    with db.transaction():
        valid(db.execute("SELECT current_user='k_control_owner'").fetchone() == (True,))
        accepted = db.execute(
            """INSERT INTO kestrel.live_correction
             (tenant_id,owner_id,feedback_id,revision,review_ref,explanation)
          SELECT tenant_id,owner_id,f.feedback_id,%s,%s,%s FROM kestrel.live_feedback f
          JOIN kestrel.live_requests r USING(tenant_id,owner_id,command_id)
          JOIN kestrel.threads t USING(tenant_id,owner_id,thread_id)
          WHERE (tenant_id,owner_id,f.feedback_id)=(%s,%s,%s)
          AND archived_at IS NULL AND r.expires_at>clock_timestamp()
          AND EXISTS(SELECT FROM kestrel.entitlements e JOIN kestrel.principals p USING(tenant_id,principal_id)
               JOIN kestrel.live_operator l ON (l.tenant_id,l.owner_id,l.scope_ref)=(e.tenant_id,e.principal_id,e.scope_ref)
               WHERE (e.tenant_id,e.principal_id,e.policy_revision)=(r.tenant_id,r.owner_id,r.policy_revision)
               AND p.disabled_at IS NULL AND e.role_name='business_analyst' AND e.read_result AND e.can_analyze)
          AND NOT EXISTS (SELECT FROM kestrel.live_requests hold
              WHERE (hold.tenant_id,hold.owner_id,hold.thread_id)=(r.tenant_id,r.owner_id,r.thread_id)
              AND hold.phase='unknown')""",
            (revision, reference, explanation, tenant, owner, feedback),
        ).rowcount
        valid(accepted == 1)
