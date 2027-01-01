"""One reply per pending question, serialized with cancellation and expiry."""

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import psycopg

from ..http.routes import Call, Problem
from ..store import bind, require, transaction
from . import access, commands


def reply(c, call: Call):
    turn = UUID(call.args["turn_id"])
    body = call.args["body"]
    question = UUID(body["clarification_id"])
    thread, branch, *_ = access.turn(c, turn)
    reserved = commands.reserve(c, call, commands.ticket(thread, branch, turn))
    if not reserved.won:
        return reserved.receipt
    _, _, status, cancelled = access.turn(c, turn, lock=True)
    params = (call.principal.tenant_id, turn, question)
    waiting = c.execute(
        """SELECT q.expires_at<=clock_timestamp()
        FROM clarifications q JOIN turns t USING (tenant_id,turn_id)
        JOIN branches b USING(tenant_id,thread_id,branch_id)
        WHERE q.tenant_id=%s AND q.turn_id=%s AND q.clarification_id=%s
          AND q.answered_at IS NULL AND b.version=t.expected_version
          AND q.proposal->>'branch_id'=t.branch_id::text
          AND q.proposal->>'version'=t.expected_version::text""",
        params,
    ).fetchone()
    if not waiting or cancelled or status not in ("needs_input", "expired"):
        raise Problem(409, "stale_clarification")
    if waiting[0] or status == "expired":
        raise Problem(410, "question_expired")
    accepted = c.execute(
        """WITH stamp AS MATERIALIZED (SELECT clock_timestamp() AS instant)
            UPDATE clarifications SET answered_at=stamp.instant,reply=%s FROM stamp
            WHERE tenant_id=%s AND turn_id=%s AND clarification_id=%s
              AND answered_at IS NULL AND expires_at>stamp.instant RETURNING clarification_id""",
        (body["text"], *params),
    ).fetchone()
    if not accepted:
        raise Problem(410, "question_expired")
    c.execute("""UPDATE turns SET status='queued',stage='resumed' WHERE turn_id=%s""", (turn,))
    c.execute("SELECT append_event(%s,%s)", (params[0], turn))
    commands.audit(c, call, turn_id=turn)
    return reserved.receipt


def expire(c, actor, turn: UUID | None = None) -> int:
    """Bound the backlog and release stale branch slots without dispatching anything."""
    if not actor.allows("analyze"):
        return 0
    expired = c.execute(
        """SELECT t.turn_id FROM turns t
        JOIN clarifications q USING(tenant_id,turn_id)
        WHERE t.tenant_id=%s AND t.admitted_scope=%s AND t.admitted_policy=%s
          AND (%s::uuid IS NULL OR t.turn_id=%s) AND t.status='needs_input'
          AND q.answered_at IS NULL AND q.expires_at<=statement_timestamp()
        ORDER BY q.expires_at,t.turn_id LIMIT 20 FOR UPDATE OF t SKIP LOCKED""",
        (actor.tenant_id, actor.scope_ref, actor.policy_revision, turn, turn),
    ).fetchall()
    for (key,) in expired:
        c.execute(
            """UPDATE turns SET status='expired',stage='stop',reason_code='question_expired',
            finished_at=clock_timestamp() WHERE turn_id=%s""",
            (key,),
        )
        c.execute("SELECT append_event(%s,%s)", (actor.tenant_id, key))
    return len(expired)


def sweep(pool, owners):
    if pool.name != "k_api" or len(owners) > 128:
        raise ValueError("invalid_sweep")
    n = 0
    for tenant, owner in owners:
        with transaction(pool) as c:
            try:
                actor = bind(c, tenant, owner, datetime.max.replace(tzinfo=UTC))
                require(actor, "clarifyTurn")
            except Problem as problem:
                if problem.status == 403:
                    continue
                raise
            n += expire(c, actor)
    return n


async def maintain(pool, owners, halt):
    """No open transaction or reserved connection across a wait."""
    while not halt.is_set():
        try:
            await asyncio.to_thread(sweep, pool, owners)
        except (psycopg.OperationalError, Problem):
            pass
        try:
            await asyncio.wait_for(halt.wait(), timeout=2)
        except TimeoutError:
            pass
