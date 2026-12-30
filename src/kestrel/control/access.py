"""Resource checks inside a current R04 binding. User-supplied handles confer no access."""

from psycopg import Connection

from ..http.routes import Problem
from .pages import instant

# Each scalar follows a unique key. A free join across all of a thread's turns
# and results can do quadratic work under RLS, even for one cited result.
_ORIGIN = """
    (SELECT origin.status='succeeded' AND origin.external_ref=cited.result_id::text
        AND (origin.turn_id=t.turn_id OR
            (SELECT basis.status='succeeded'
                 AND basis.admitted_scope=t.admitted_scope
                 AND basis.admitted_policy=t.admitted_policy
                 AND kestrel.sales_evidence(basis.catalogue_id)
             FROM turns basis
             WHERE (basis.tenant_id,basis.thread_id,basis.turn_id)
                =(origin.tenant_id,origin.thread_id,origin.turn_id)))
     FROM operations origin
     WHERE (origin.tenant_id,origin.thread_id,origin.operation_id)
        =(cited.tenant_id,cited.thread_id,cited.operation_id))
"""

# Also projected by the stream reader. A checkpoint alone can expose a
# previously verified answer, even when there is no final analytical state.
CITATIONS = """
    SELECT t.referenced_result_id AS id
    UNION ALL SELECT (t.checkpoint->>'verified_result_id')::uuid
    UNION ALL SELECT unnest(ARRAY[s.result_id,s.cohort_result_id]) FROM analysis_states s
              WHERE s.tenant_id=t.tenant_id AND s.turn_id=t.turn_id
"""

# The same predicate is used by history, replay, branch forks and command replays.
# Current scope and policy are taken from the server, never the request body.
VISIBLE = f"""
    t.admitted_scope = current_setting('kestrel.scope_ref')
    AND t.admitted_policy = current_setting('kestrel.policy_revision')
    AND (t.status='denied' OR t.catalogue_id IS NULL AND t.status<>'succeeded'
         OR kestrel.sales_evidence(t.catalogue_id))
    AND EXISTS (SELECT FROM threads h WHERE h.tenant_id=t.tenant_id AND h.thread_id=t.thread_id
                AND h.archived_at IS NULL)
    AND (t.dashboard_id IS NULL OR (current_setting('kestrel.view_dashboard')='true'
         AND EXISTS(SELECT FROM dashboards d WHERE d.tenant_id=t.tenant_id
                    AND d.dashboard_id=t.dashboard_id AND d.thread_id=t.thread_id AND d.revision>0)))
    AND NOT EXISTS (
        SELECT FROM ({CITATIONS}) refs
        WHERE refs.id IS NOT NULL AND (
            SELECT cited.scope_ref=t.admitted_scope AND cited.expires_at > statement_timestamp()
               AND cited.revoked_at IS NULL AND {_ORIGIN}
            FROM results cited WHERE (cited.tenant_id,cited.thread_id,cited.result_id)
               =(t.tenant_id,t.thread_id,refs.id)) IS NOT TRUE)
"""

# An external effect can commit after cancellation or before control settlement.
# Only the final state or an explicitly published verified checkpoint is readable.
_READABLE_TURN = f"""
    kestrel.sales_evidence(t.catalogue_id)
    AND t.admitted_scope=r.scope_ref AND t.admitted_policy=current_setting('kestrel.policy_revision')
    AND (
        (t.status='succeeded' AND EXISTS (
            SELECT 1 FROM analysis_states s WHERE s.tenant_id=t.tenant_id AND s.thread_id=t.thread_id
               AND s.turn_id=t.turn_id AND s.result_id=r.result_id))
        OR (t.status='failed' AND t.checkpoint->>'verified_result_id'=r.result_id::text)
    )
    AND (r.manifest#>>'{{analysis,population}}' IS DISTINCT FROM 'fixed' OR (
        SELECT cited.scope_ref=r.scope_ref AND cited.expires_at>clock_timestamp()
           AND cited.revoked_at IS NULL AND {_ORIGIN}
        FROM results cited WHERE (cited.tenant_id,cited.thread_id,cited.result_id)
           =(r.tenant_id,r.thread_id,(r.manifest#>>'{{analysis,cohort,result_id}}')::uuid)))
"""

# Anchor each check to the single result. Joining all three relations lets
# the planner evaluate the catalogue policy for every operation/turn pair
# under RLS before it reaches the selected result. Both scalar lookups use
# unique tenant/thread keys and a missing or invisible row fails closed.
READABLE_RESULT = f"""
    (SELECT o.status='succeeded' AND o.external_ref=r.result_id::text
        AND (SELECT {_READABLE_TURN}
             FROM turns t
             WHERE (t.tenant_id,t.thread_id,t.turn_id)=(o.tenant_id,o.thread_id,o.turn_id))
     FROM operations o
     WHERE (o.tenant_id,o.thread_id,o.operation_id)=(r.tenant_id,r.thread_id,r.operation_id))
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
        AND t.admitted_policy=current_setting('kestrel.policy_revision')
        AND (t.status<>'succeeded' OR kestrel.sales_evidence(t.catalogue_id))""",
            (thread_id, turn_id),
        ).fetchone()
    )
    if row[0] != "succeeded" or row[1] is None:
        raise Problem(409, "not_committed")
    for ref in row[2:5]:
        evidence(c, thread_id, ref)
    dashboard(c, thread_id, row[5])
    return row[1]
