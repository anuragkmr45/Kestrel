"""Database-time leases. No external call runs under a control transaction."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock
from typing import TypeVar
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from ..domain.identity import Principal
from ..http.contract import WORKFLOW, encode
from ..http.routes import Problem
from ..store import bind, require, scoped, transaction
from ..telemetry import Tracer

LIMITS = WORKFLOW["limits"]
T = TypeVar("T")


class Fenced(RuntimeError):
    """The attempted work is no longer owned by this worker."""


class Stopped(RuntimeError):
    """Stop sending work. Inspect previously issued operations before termination."""


@dataclass(frozen=True, slots=True)
class Lease:
    actor: Principal
    turn_id: UUID
    token: UUID
    correlation: UUID
    attempt: int
    phase: str
    deadline: datetime


def append(c, lease):
    return c.execute("SELECT append_event(%s,%s)", (lease.actor.tenant_id, lease.turn_id)).fetchone()[0]


def bound(row, lease: Lease) -> bool:
    """Earlier cursors may contain only a clock. Never overwrite a stale binding."""
    state = row["checkpoint"]
    expected = {
        "schema_version": 1,
        "source_branch_version": row["expected_version"],
        "release_id": str(row["release_id"]),
        "scope_ref": lease.actor.scope_ref,
        "catalogue_id": str(row["catalogue_id"]),
    }
    return all(state.get(k, value) == value for k, value in expected.items())


def context(c, lease: Lease, *, cleanup: bool = False):
    with c.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute(
            """SELECT t.*,t.deadline_at>clock_timestamp() AS in_budget FROM turns t
            WHERE tenant_id=%s AND turn_id=%s AND lease_token=%s AND lease_until>clock_timestamp()
              AND status=%s AND admitted_scope=%s AND admitted_policy=%s FOR UPDATE""",
            (
                lease.actor.tenant_id,
                lease.turn_id,
                lease.token,
                lease.phase,
                lease.actor.scope_ref,
                lease.actor.policy_revision,
            ),
        ).fetchone()
    if row is None:
        raise Fenced("lease_lost")
    if not cleanup and (
        row["cancel_requested_at"] or not row["in_budget"] or row["status"] != "running"
    ):
        raise Stopped("reconcile_before_resume")
    return row


class Leases:
    def __init__(
        self,
        pool: ConnectionPool,
        owners: tuple[tuple[UUID, UUID], ...],
        *,
        tracer: Tracer | None = None,
    ):
        if pool.name != "k_worker" or not 1 <= len(owners) <= 128 or len(set(owners)) != len(owners):
            raise ValueError("Bounded active owner roster required")
        self.pool = pool
        self.owners = tuple(owners)
        self._i = 0
        self._rotate = Lock()
        self.tracer = tracer or Tracer()

    def claim(self) -> Lease | None:
        """Rotate trusted owner pairs. An expired worker always re-enters through reconciliation."""
        with self._rotate:
            start = self._i
            self._i = (start + 1) % len(self.owners)
        for offset in range(len(self.owners)):
            tenant, owner = self.owners[(start + offset) % len(self.owners)]
            with transaction(self.pool) as c:
                try:
                    actor = bind(c, tenant, owner, datetime.max.replace(tzinfo=UTC))
                    require(actor, "createTurn")
                except Problem as problem:
                    if problem.status == 403:
                        continue
                    raise
                candidate = c.execute(
                    """SELECT turn_id,status,correlation_id,base_revision FROM turns
                    WHERE tenant_id=%s AND admitted_scope=%s AND admitted_policy=%s AND (
                        (status='queued' AND cancel_requested_at IS NULL)
                        OR (status IN ('running','reconciling') AND
                            (lease_until IS NULL OR lease_until<=clock_timestamp())))
                    ORDER BY created_at,turn_id LIMIT 1 FOR UPDATE SKIP LOCKED""",
                    (tenant, actor.scope_ref, actor.policy_revision),
                ).fetchone()
                if not candidate:
                    continue
                key, old, trace, base = candidate
                phase = "running" if old == "queued" else "reconciling"
                token = uuid4()
                c.execute("SELECT set_config('kestrel.lease_token',%s,true)", (str(token),))
                # The last queued event restarts the wait after a clarification, excluding user time.
                attempt, deadline, wait_ms = c.execute(
                    """UPDATE turns SET status=%s,stage=%s,
                    lease_token=%s,lease_until=clock_timestamp()+%s*interval '1 second', attempt=attempt+1,
                    deadline_at=coalesce(deadline_at,clock_timestamp()+%s*interval '1 second')
                    WHERE tenant_id=%s AND turn_id=%s RETURNING attempt,deadline_at,
                      (SELECT greatest(0, floor(extract(epoch FROM
                         (statement_timestamp()-e.created_at))*1000))::bigint
                       FROM turn_events e
                       WHERE (e.tenant_id,e.turn_id,e.event_id)=(turns.tenant_id,turns.turn_id,turns.event_seq)
                         AND e.status='queued')""",
                    (
                        phase,
                        "resolve" if old == "queued" else "reconcile",
                        token,
                        LIMITS["lease_seconds"],
                        120 if base is not None else 60,
                        tenant,
                        key,
                    ),
                ).fetchone()
                lease = Lease(actor, key, token, trace, attempt, phase, deadline)
                current = context(c, lease, cleanup=True)
                state = current["checkpoint"]
                if (
                    phase == "running"
                    and bound(current, lease)
                    and state.get("visits", 0) < LIMITS["graph_node_visits"]
                ):
                    self.record(c, current, lease, "resolve")
                # Recovery remains possible even after the dispatch budget has expired.
                append(c, lease)
            if wait_ms is not None and old == "queued":
                self.tracer.queued(trace, wait_ms)
            return lease
        return None

    @contextmanager
    def locked(self, lease: Lease, *, cleanup=False):
        try:
            with scoped(self.pool, lease.actor, "createTurn", lease=lease.token) as c:
                row = context(c, lease, cleanup=cleanup)
                yield c, row
        except psycopg.Error as exc:
            if exc.sqlstate == "K0002":
                raise Fenced("lease_lost") from None
            if exc.sqlstate in ("K0004", "K0003"):
                raise Stopped("reconcile_before_resume") from None
            raise

    def renew(self, lease: Lease):
        with self.locked(lease, cleanup=lease.phase == "reconciling") as (c, _):
            row = c.execute(
                """UPDATE turns SET lease_until=clock_timestamp()+%s*interval '1 second'
                WHERE turn_id=%s AND lease_token=%s AND lease_until>clock_timestamp() RETURNING lease_until""",
                (LIMITS["lease_seconds"], lease.turn_id, lease.token),
            ).fetchone()
            if not row:
                raise Fenced("lease_lost")
            return row[0]

    async def supervise(self, lease: Lease, run: Callable[[], Awaitable[T]]) -> T:
        """Cancel late work on lost renewal. A dispatched effect still requires lookup."""

        async def renewer():
            while True:
                await asyncio.sleep(LIMITS["renew_seconds"])
                await asyncio.to_thread(self.renew, lease)

        work = asyncio.create_task(run())
        renewals = asyncio.create_task(renewer())
        try:
            done, _ = await asyncio.wait({work, renewals}, return_when=asyncio.FIRST_COMPLETED)
            if renewals in done:
                renewals.result()
            return work.result()
        finally:
            for task in (renewals, work):
                if not task.done():
                    task.cancel()
                    with suppress(asyncio.CancelledError, Exception):
                        await task

    def checkpoint(self, lease: Lease, stage: str, **changes):
        with (
            self.tracer.component("checkpoint").worker(lease.correlation, stage),
            self.locked(lease) as (c, row),
        ):
            self.record(c, row, lease, stage, **changes)
            return append(c, lease)

    @staticmethod
    def record(c, row, lease: Lease, stage: str, **changes):
        """Write the cursor in the caller's locked transaction, before its event."""
        if stage not in WORKFLOW["stages"] or set(changes) - {
            "plan_ref",
            "summary_id",
            "verified_result_id",
            "operation_id",
            "proposal_ref",
            "catalogue_id",
            "evidence_revision",
            "attempts",
        }:
            raise ValueError("invalid_checkpoint")
        encode(changes, LIMITS["checkpoint_bytes_exclusive"] - 1)
        for name, value in changes.items():
            if name == "attempts":
                if not isinstance(value, dict) or any(type(n) is not int for n in value.values()):
                    raise ValueError("invalid_attempts")
            elif name == "evidence_revision":
                if type(value) is not int or not 0 <= value <= 9007199254740991:
                    raise ValueError("invalid_revision")
            elif not isinstance(value, str) or len(value) != 36 or str(UUID(value)) != value:
                raise ValueError("invalid_reference")
        previous = row["checkpoint"]
        if not bound(row, lease):
            raise Stopped("stale_cursor")
        if "verified_result_id" in changes:
            ok = c.execute(
                """SELECT 1 FROM results r JOIN operations o USING (tenant_id,thread_id,operation_id)
                WHERE o.turn_id=%s AND o.kind='query' AND o.status='succeeded' AND r.result_id=%s
                AND r.expires_at>clock_timestamp() AND r.revoked_at IS NULL AND r.scope_ref=%s""",
                (lease.turn_id, changes["verified_result_id"], lease.actor.scope_ref),
            ).fetchone()
            if not ok:
                raise ValueError("unverified_result")
        # Persist only references and counters. Never accept a caller-supplied deadline or visit count.
        attempts = previous.get("attempts", {})
        if "attempts" in changes:
            for key, n in attempts.items():
                if changes["attempts"].get(key, 0) < n:
                    raise ValueError("attempt_counter_decreased")
        if previous.get("visits", 0) >= LIMITS["graph_node_visits"]:
            raise Stopped("node_limit")
        state = (
            previous
            | changes
            | dict(
                schema_version=1,
                next_node=stage,
                visits=previous.get("visits", 0) + 1,
                source_branch_version=row["expected_version"],
                release_id=str(row["release_id"]),
                scope_ref=lease.actor.scope_ref,
            )
        )
        encode(state, LIMITS["checkpoint_bytes_exclusive"] - 1)
        if not c.execute("SELECT valid_checkpoint(%s)", (Jsonb(state),)).fetchone()[0]:
            raise ValueError("invalid_checkpoint")
        c.execute(
            "UPDATE turns SET stage=%s,checkpoint=%s WHERE turn_id=%s",
            (stage, Jsonb(state), lease.turn_id),
        )

    def stop(self, lease: Lease, *, outcome="failed", code="analysis_failed"):
        if outcome not in ("failed", "denied", "expired", "cancelled") or code not in {
            "analysis_failed",
            "action_denied",
            "deadline_expired",
            "cancelled",
            "budget_exhausted",
            "evidence_unavailable",
            "question_expired",
            "recovery_exhausted",
            "invalid_plan",
            "scope_denied",
            "result_expired",
            "unsupported_request",
            "dependency_offline",
            "revision_conflict",
            "revision_required",
        }:
            raise ValueError("invalid_terminal_outcome")
        with self.locked(lease, cleanup=True) as (c, row):
            if row["cancel_requested_at"]:
                outcome, code = "cancelled", "cancelled"
            elif not row["in_budget"]:
                outcome, code = "expired", "deadline_expired"
            elif outcome == "cancelled":
                raise ValueError("no_cancel_intent")
            c.execute(
                """UPDATE turns SET status=%s,reason_code=%s,stage=%s,finished_at=clock_timestamp(),
                      lease_token=NULL,lease_until=NULL WHERE turn_id=%s""",
                (outcome, code, "cancel" if outcome == "cancelled" else "stop", lease.turn_id),
            )
            return append(c, lease)

    def recover_empty(self, lease: Lease) -> str:
        """Bound rediscovery after interruption. Never replay when any effect record exists."""
        if lease.phase != "reconciling":
            raise Fenced("recovery_lease_required")
        with self.locked(lease, cleanup=True) as (c, row):
            if c.execute(
                "SELECT 1 FROM operations WHERE turn_id=%s LIMIT 1", (lease.turn_id,)
            ).fetchone():
                return "reconcile"
            if not row["cancel_requested_at"] and row["in_budget"] and lease.attempt < 4:
                c.execute(
                    """UPDATE turns SET status='queued',stage='resumed',lease_token=NULL,lease_until=NULL
                             WHERE turn_id=%s""",
                    (lease.turn_id,),
                )
                append(c, lease)
                return "queued"
        self.stop(lease, code="recovery_exhausted")
        return "stopped"
