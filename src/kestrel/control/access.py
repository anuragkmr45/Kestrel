"""Resource checks inside a current R04 binding. User-supplied handles confer no access."""

from psycopg import Connection

from ..http.routes import Problem
from .pages import instant

# The same predicate is used by history, replay, branch forks and command replays.
# Current scope and policy are taken from the server, never the request body.
VISIBLE = """
    t.admitted_scope = current_setting('kestrel.scope_ref')
    AND t.admitted_policy = current_setting('kestrel.policy_revision')
    AND EXISTS (SELECT FROM threads h WHERE h.tenant_id=t.tenant_id AND h.thread_id=t.thread_id
                AND h.archived_at IS NULL)
    AND (t.dashboard_id IS NULL OR (current_setting('kestrel.view_dashboard')='true'
         AND EXISTS(SELECT FROM dashboards d WHERE d.tenant_id=t.tenant_id
                    AND d.dashboard_id=t.dashboard_id AND d.thread_id=t.thread_id AND d.revision>0)))
    AND NOT EXISTS (
        SELECT FROM (SELECT t.referenced_result_id AS id
            UNION ALL SELECT (t.checkpoint->>'verified_result_id')::uuid
            UNION ALL SELECT unnest(ARRAY[s.result_id,s.cohort_result_id]) FROM analysis_states s
                    WHERE s.tenant_id=t.tenant_id AND s.turn_id=t.turn_id) refs
        WHERE refs.id IS NOT NULL AND NOT EXISTS (
            SELECT FROM results r WHERE r.tenant_id=t.tenant_id AND r.thread_id=t.thread_id
            AND r.result_id=refs.id AND r.scope_ref=t.admitted_scope
            AND r.expires_at > statement_timestamp() AND r.revoked_at IS NULL))
"""

# An external effect can commit after cancellation or before control settlement.
# Only the final state or an explicitly published verified checkpoint is readable.
READABLE_RESULT = """
    o.status='succeeded' AND o.external_ref=r.result_id::text
    AND t.admitted_scope=r.scope_ref AND t.admitted_policy=current_setting('kestrel.policy_revision')
    AND (
        (t.status='succeeded' AND EXISTS (
            SELECT 1 FROM analysis_states s WHERE s.tenant_id=t.tenant_id AND s.thread_id=t.thread_id
               AND s.turn_id=t.turn_id AND s.result_id=r.result_id))
        OR (t.status='failed' AND t.checkpoint->>'verified_result_id'=r.result_id::text)
    )
    AND (r.manifest#>>'{analysis,population}' IS DISTINCT FROM 'fixed'
         OR EXISTS (SELECT 1 FROM results parent WHERE parent.tenant_id=r.tenant_id
           AND parent.result_id=(r.manifest#>>'{analysis,cohort,result_id}')::uuid
           AND parent.thread_id=r.thread_id AND parent.scope_ref=r.scope_ref
           AND parent.revoked_at IS NULL AND parent.expires_at>clock_timestamp()))
"""


def found(row):
    if row is None:
        raise Problem(404, "not_found")
    return row


def thread_doc(row):
    created, thread, title, root = row
    return dict(
        thread_id=str(thread), root_branch_id=str(root), title=title, created_at=instant(created)
    )


def thread(c: Connection, key):
    return thread_doc(
        found(
            c.execute(
                """SELECT h.created_at,h.thread_id,h.title,b.branch_id
        FROM threads h JOIN branches b USING(tenant_id,thread_id)
        WHERE h.thread_id=%s AND h.archived_at IS NULL AND b.is_root""",
                (key,),
            ).fetchone()
        )
    )


def turn(c: Connection, key, *, lock=False):
    suffix = " FOR UPDATE OF t" if lock else ""
    return found(
        c.execute(
            f"""SELECT t.thread_id,t.branch_id,t.status,t.cancel_requested_at
        FROM turns t WHERE t.turn_id=%s AND {VISIBLE}"""
            + suffix,
            (key,),
        ).fetchone()
    )


def evidence(c: Connection, thread_id, result_id):
    if result_id is None:
        return
    (valid,) = found(
        c.execute(
            """SELECT r.expires_at>clock_timestamp() FROM results r
        JOIN operations o USING(tenant_id,thread_id,operation_id)
        JOIN turns t USING(tenant_id,thread_id,turn_id)
        WHERE r.thread_id=%s AND r.result_id=%s AND r.scope_ref=current_setting('kestrel.scope_ref')
          AND r.revoked_at IS NULL AND """
            + READABLE_RESULT,
            (thread_id, result_id),
        ).fetchone()
    )
    if not valid:
        raise Problem(410, "result_expired")


def dashboard(c: Connection, thread_id, dashboard_id):
    if dashboard_id is not None:
        found(
            c.execute(
                """SELECT 1 FROM dashboards WHERE thread_id=%s AND dashboard_id=%s
            AND revision>0 AND current_setting('kestrel.view_dashboard')='true'""",
                (thread_id, dashboard_id),
            ).fetchone()
        )


def parent(c: Connection, thread_id, turn_id):
    if turn_id is None:
        return None
    row = found(
        c.execute(
            """SELECT t.status,s.state_id,s.result_id,s.cohort_result_id,
                                   t.referenced_result_id,t.dashboard_id
        FROM turns t LEFT JOIN analysis_states s USING(tenant_id,thread_id,turn_id)
        WHERE t.thread_id=%s AND t.turn_id=%s AND t.admitted_scope=current_setting('kestrel.scope_ref')
        AND t.admitted_policy=current_setting('kestrel.policy_revision')""",
            (thread_id, turn_id),
        ).fetchone()
    )
    if row[0] != "succeeded" or row[1] is None:
        raise Problem(409, "not_committed")
    for ref in row[2:5]:
        evidence(c, thread_id, ref)
    dashboard(c, thread_id, row[5])
    return row[1]
