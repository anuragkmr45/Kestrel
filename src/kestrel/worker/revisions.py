"""K29. Short control transactions only. A committed dispatch can never be issued again."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from ..adapters.layout import Completed, History, request
from ..domain.dashboard import STEPS, Conflict, Intent, Receipt, Spec
from ..http.contract import encode
from ..store import scoped
from .catalogue import require_sales
from .idle import enqueue
from .leases import LIMITS, Lease, Leases, Stopped, append, bound, context
from .state import document, head


@dataclass(frozen=True, slots=True)
class Journal:
    completed: History
    pending: Intent | None = None

    @property
    def spec(self):
        if self.pending:
            return self.pending.spec
        if self.completed:
            return self.completed[STEPS[0]].intent.spec
        return None

    @classmethod
    def read(cls, c, turn: UUID, *, lock=False):
        rows = c.execute(
            """SELECT step_key,operation_id,kind,input_digest,metadata,status,external_ref
             FROM operations WHERE turn_id=%s ORDER BY step_key LIMIT 7"""
            + (" FOR UPDATE" if lock else ""),
            (turn,),
        ).fetchall()
        if len(rows) > len(STEPS):
            raise ValueError("excess_steps")
        records = {row[0]: row[1:] for row in rows}
        done: History = {}
        spec = None
        for index, step in enumerate(STEPS[: len(rows)]):
            record = records.get("bi.v1." + step)
            if record is None:
                raise ValueError("missing_step")
            key, kind, digest, doc, status, ref = record
            receipt = doc.pop("receipt", None)
            intent = Intent.model_validate_json(encode(doc, 4096))
            spec = spec or intent.spec
            if (
                intent.step != step
                or intent.marker != key
                or intent.kind != kind
                or intent.digest != digest
                or intent.spec != spec
                or request(spec, step, key, done).digest != intent.wire
            ):
                raise ValueError("intent_mismatch")
            if (
                status in ("dispatching", "unknown")
                and index == len(rows) - 1
                and receipt is None
                and ref is None
            ):
                return cls(done, intent)
            if status != "succeeded":
                raise ValueError("inconsistent_receipt")
            proof = Receipt.model_validate(receipt)
            if str(proof.native) != ref:
                raise ValueError("external_reference_changed")
            done[step] = Completed(intent, proof)
        return cls(done)


def pointer(c, thread: UUID, dashboard: UUID, *, lock=False):
    return c.execute(
        """SELECT revision,native_version,native_id FROM dashboards
            WHERE thread_id=%s AND dashboard_id=%s AND revision>0"""
        + (" FOR UPDATE" if lock else ""),
        (thread, dashboard),
    ).fetchone()


def check_pointer(value, spec: Spec):
    if spec.revision == 1:
        if value:
            raise Conflict
    elif not value or tuple(value[:2]) != (spec.revision - 1, spec.previous):
        raise Conflict


class Revisions:
    def __init__(self, jobs: Leases, lease: Lease):
        self.jobs = jobs
        self.lease = lease

    def dispatch(self, previous: Journal, intent: Intent, base):
        lease = self.lease
        with self.jobs.locked(lease) as (c, row):
            release = require_sales(c, row)
            if (
                previous.pending
                or Journal.read(c, lease.turn_id) != previous
                or (previous.spec and previous.spec != intent.spec)
                or len(previous.completed) >= len(STEPS)
                or STEPS[len(previous.completed)] != intent.step
                or not bound(row, lease)
                or head(c, row) != base
                or row["checkpoint"].get("visits", 0) + len(STEPS) - len(previous.completed) + 3
                > LIMITS["graph_node_visits"]
            ):
                raise Stopped("changed_cursor")
            check_pointer(pointer(c, row["thread_id"], intent.spec.dashboard), intent.spec)
            c.execute(
                """INSERT INTO operations(tenant_id,thread_id,turn_id,operation_id,step_key,kind,
                status,input_digest,metadata) VALUES (%s,%s,%s,%s,%s,%s,'reserved',%s,%s)""",
                (
                    lease.actor.tenant_id,
                    row["thread_id"],
                    lease.turn_id,
                    intent.marker,
                    intent.key,
                    intent.kind,
                    intent.digest,
                    Jsonb(intent.model_dump(mode="json")),
                ),
            )
            if (
                c.execute(
                    """UPDATE operations SET status='dispatching'
                 WHERE turn_id=%s AND operation_id=%s AND status='reserved'""",
                    (lease.turn_id, intent.marker),
                ).rowcount
                != 1
            ):
                raise Stopped("lost_reservation")
            self.jobs.record(
                c,
                row,
                lease,
                "render",
                operation_id=str(intent.marker),
                plan_ref=str(intent.spec.dashboard),
                catalogue_id=str(release),
                evidence_revision=5,
            )
            append(c, lease)

    def settle(self, intent: Intent, receipt: Receipt):
        lease = self.lease
        if not isinstance(receipt, Receipt):
            raise ValueError("receipt_required")
        with self.jobs.locked(lease, cleanup=True) as (c, _):
            if Journal.read(c, lease.turn_id).pending != intent:
                raise Stopped("changed_operation")
            if (
                c.execute(
                    """UPDATE operations SET status='succeeded',external_ref=%s,
                metadata=metadata||%s WHERE turn_id=%s AND operation_id=%s AND input_digest=%s
                AND status IN ('dispatching','unknown')""",
                    (
                        str(receipt.native),
                        Jsonb({"receipt": receipt.model_dump()}),
                        lease.turn_id,
                        intent.marker,
                        intent.digest,
                    ),
                ).rowcount
                != 1
            ):
                raise Stopped("lost_operation")

    def defer(self):
        """Request read-only reconciliation. Keep every unknown or partial copy private."""
        lease = self.lease
        with self.jobs.locked(lease, cleanup=True) as (c, row):
            c.execute(
                """UPDATE operations SET status='unknown' WHERE turn_id=%s
               AND step_key LIKE 'bi.v1.%%' AND status='dispatching'""",
                (lease.turn_id,),
            )
            aged = c.execute(
                """SELECT coalesce(min(created_at) FILTER(WHERE status='unknown'),max(created_at),clock_timestamp())<=
               clock_timestamp()-interval '2 minutes' FROM operations
               WHERE turn_id=%s AND step_key LIKE 'bi.v1.%%'""",
                (lease.turn_id,),
            ).fetchone()[0]
            escalate = aged and row["reason_code"] != "recovery_review"
            if escalate:
                c.execute(
                    """INSERT INTO audit(tenant_id,audit_id,principal_id,turn_id,action,decision,policy_revision,trace_ref)
                   VALUES(%s,gen_random_uuid(),%s,%s,'reconcile_dashboard','review_required',%s,%s)""",
                    (
                        lease.actor.tenant_id,
                        lease.actor.principal_id,
                        lease.turn_id,
                        lease.actor.policy_revision,
                        str(lease.correlation),
                    ),
                )
            delay = min(30, 2 ** min(lease.attempt - 1, 5))
            c.execute(
                """UPDATE turns SET status='reconciling',stage='reconcile',
                  lease_until=clock_timestamp()+%s*interval '1 second',
                  reason_code=CASE WHEN %s THEN 'recovery_review' ELSE reason_code END
                  WHERE turn_id=%s""",
                (delay, escalate, lease.turn_id),
            )
            if escalate or lease.phase != "reconciling":
                append(c, lease)
        return "deferred"

    def resume(self):
        """Release the inspection lease. A fresh claim may start only previously unissued steps."""
        lease = self.lease
        with self.jobs.locked(lease, cleanup=True) as (c, row):
            if (
                lease.phase != "reconciling"
                or not bound(row, lease)
                or row["cancel_requested_at"]
                or not row["in_budget"]
                or Journal.read(c, lease.turn_id).pending
            ):
                raise Stopped("resume_refused")
            c.execute(
                """UPDATE turns SET status='queued',stage='resumed',lease_token=NULL,lease_until=NULL,
                     reason_code=NULL WHERE turn_id=%s""",
                (lease.turn_id,),
            )
            append(c, lease)
        return "queued"

    def complete(self, thread: UUID, base, spec: Spec, journal: Journal):
        lease = self.lease
        p = lease.actor
        with scoped(self.jobs.pool, p, "reviseDashboard", lease=lease.token) as c:
            check_pointer(pointer(c, thread, spec.dashboard, lock=True), spec)
            row = context(c, lease)
            require_sales(c, row)
            if row["thread_id"] != thread or not bound(row, lease):
                raise Stopped("stale_turn")
            c.execute("SELECT 1 FROM branches WHERE branch_id=%s FOR UPDATE", (row["branch_id"],))
            if (
                head(c, row) != base
                or spec != journal.spec
                or journal.pending
                or tuple(journal.completed) != STEPS
                or Journal.read(c, lease.turn_id, lock=True) != journal
            ):
                raise Stopped("partial_revision")
            self.jobs.record(c, row, lease, "complete")
            orientation = "horizontal" if spec.orientation == "horizontal" else "vertical"
            text = f"Private product comparison with a {orientation} bar chart and values table."
            version = c.execute(
                """SELECT commit_success(%s,%s,%s,%s,%s,%s,%s,%s,2)""",
                (
                    p.tenant_id,
                    lease.turn_id,
                    lease.token,
                    uuid4(),
                    Jsonb(document(base.plan, base.result)),
                    text,
                    base.result,
                    base.cohort,
                ),
            ).fetchone()[0]
            enqueue(c, p, row["branch_id"], version)
