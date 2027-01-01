"""R09. PostgreSQL hints survive a replacement worker and carry no analytical authority."""

from datetime import UTC, datetime
from itertools import cycle

from ..domain.proposal import PROFILE
from ..store import bind, require, scoped, transaction
from .memory import BATCH, RECENT, Summaries


def enqueue(c, actor, branch, version, *, input_units=0):
    """Coalesce in the *same* transaction as an accepted branch advance."""
    if type(input_units) is not int or not 0 <= input_units <= PROFILE["input_cap"]:
        raise ValueError("invalid_input_measurement")
    if version <= RECENT:
        return
    if version < BATCH and input_units * 5 < PROFILE["input_cap"] * 4:
        if version > RECENT + 1:
            # An earlier high-pressure turn may still be waiting behind
            # interactive requests. Move its hint forward with the branch.
            c.execute(
                """UPDATE summary_work SET branch_version=%s,due_at=least(due_at,statement_timestamp())
                   WHERE tenant_id=%s AND branch_id=%s AND branch_version<%s""",
                (version, actor.tenant_id, branch, version),
            )
        return
    c.execute(
        """INSERT INTO summary_work(tenant_id,owner_id,branch_id,branch_version,input_units)
           VALUES (%s,%s,%s,%s,%s) ON CONFLICT (tenant_id,branch_id) DO UPDATE
           SET branch_version=excluded.branch_version,
               input_units=greatest(summary_work.input_units,excluded.input_units),
               due_at=least(summary_work.due_at,statement_timestamp())
           WHERE summary_work.branch_version < excluded.branch_version""",
        (actor.tenant_id, actor.principal_id, branch, version, input_units),
    )


class IdleHistory:
    """At most one branch for one roster entry between interactive claims."""

    def __init__(self, jobs, warehouse):
        self.jobs = jobs
        self.memory = Summaries(jobs, warehouse)
        self._owners = cycle(jobs.owners)

    def _claim(self):
        tenant, owner = next(self._owners)
        with transaction(self.jobs.pool) as c:
            actor = bind(c, tenant, owner, datetime.max.replace(tzinfo=UTC))
            require(actor, "createTurn")
            # A short visibility delay, not a business operation or a held
            # transaction. Another worker can recover after interruption.
            row = c.execute(
                """WITH candidate AS (
                    SELECT branch_id FROM summary_work
                    WHERE tenant_id=%s AND owner_id=%s AND due_at<=statement_timestamp()
                     AND (SELECT interactive_idle())
                    ORDER BY due_at,branch_id LIMIT 1 FOR UPDATE SKIP LOCKED
                ) UPDATE summary_work w SET due_at=statement_timestamp()+interval '15 seconds'
                  FROM candidate q WHERE w.tenant_id=%s AND w.branch_id=q.branch_id
                  RETURNING w.branch_id,w.branch_version,w.input_units,w.due_at""",
                (tenant, owner, tenant),
            ).fetchone()
            return actor, row

    def once(self):
        actor, row = self._claim()
        if not row:
            return None
        branch, version, units, due = row
        saved = None
        try:
            ticket = self.memory.schedule(actor, branch, rendered_units=units)
            if ticket and ticket.version == version:
                saved = self.memory.save(actor, ticket)
        except (PermissionError, ValueError):
            # Stale, malformed, or unauthorized history is optional. Never
            # infer lost facts from the model or mutate a committed answer.
            pass
        with scoped(self.jobs.pool, actor, "createTurn") as c:
            # Keep busy work deferred. Do not clear a newer branch advance
            # or a claim that has already been taken by another worker.
            c.execute(
                """DELETE FROM summary_work WHERE tenant_id=%s AND branch_id=%s
                   AND branch_version=%s AND due_at=%s AND (SELECT interactive_idle())""",
                (actor.tenant_id, branch, version, due),
            )
        return saved
