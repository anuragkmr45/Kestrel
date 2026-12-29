"""Durable transport counters and the one-generation admission fence."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from ..adapters.inference.private import Unavailable
from .leases import LIMITS, Lease, Leases, Stopped, append, bound


@dataclass(frozen=True, slots=True, repr=False)
class Attempts:
    jobs: Leases
    lease: Lease
    runtime_id: UUID
    repair: bool = False

    def __post_init__(self):
        if (
            not isinstance(self.runtime_id, UUID)
            or self.runtime_id.int == 0
            or type(self.repair) is not bool
        ):
            raise ValueError("unbound_runtime")

    def begin(self, generation: bool) -> UUID | None:
        """Persist before handing a single request to the private transport."""
        lease = self.lease
        kind = ("repair" if self.repair else "analysis") if generation else "health"
        key = uuid4()
        with self.jobs.locked(lease) as (c, row):
            if not bound(row, lease) or row["stage"] != "plan" or not row["catalogue_id"]:
                raise Stopped("unbound_attempt")
            counters = dict(row["checkpoint"].get("attempts", {}))
            ordinal = counters.get("transport", 0) + 1
            observed, prior = c.execute(
                """SELECT count(*), count(*) FILTER(WHERE call_kind=%s)
                   FROM inference_attempts WHERE tenant_id=%s AND turn_id=%s""",
                (kind, lease.actor.tenant_id, lease.turn_id),
            ).fetchone()
            if (
                ordinal > LIMITS["model_transport_attempts_per_turn"]
                or prior >= LIMITS["model_attempts_per_call"]
            ):
                raise Unavailable("attempts_exhausted")
            if observed + 1 != ordinal:
                raise Stopped("counter_mismatch")
            if kind == "repair" and prior == 0:
                if counters.get("plan_repair", 0) >= LIMITS["plan_repairs_per_turn"]:
                    raise Unavailable("attempts_exhausted")
                counters["plan_repair"] = 1
            if row["checkpoint"]["visits"] + 6 > LIMITS["graph_node_visits"]:
                raise Stopped("node_limit")
            record = c.execute(
                """INSERT INTO inference_attempts (
                    tenant_id,turn_id,attempt_id,runtime_id,correlation_id,lease_attempt,
                    transport,call_kind,call_attempt,status)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT DO NOTHING RETURNING attempt_id""",
                (
                    lease.actor.tenant_id,
                    lease.turn_id,
                    key,
                    self.runtime_id,
                    lease.correlation,
                    lease.attempt,
                    ordinal,
                    kind,
                    prior + 1,
                    "issued" if generation else "probe",
                ),
            ).fetchone()
            if not record:
                raise Unavailable("capacity")
            counters["transport"] = ordinal
            references = {"proposal_ref": str(key)} if generation else {}
            self.jobs.record(
                c,
                row,
                lease,
                "plan",
                attempts=counters,
                catalogue_id=str(row["catalogue_id"]),
                **references,
            )
            append(c, lease)
        return key if generation else None

    def finish(self, key: UUID, outcome: str):
        """A stale worker cannot free the slot or authorize the use of its reply."""
        if outcome not in {"answered", "not_sent", "rejected", "invalid", "unknown"}:
            raise ValueError("invalid_outcome")
        lease = self.lease
        with self.jobs.locked(lease, cleanup=True) as (c, row):
            if not bound(row, lease) or row["checkpoint"].get("proposal_ref") != str(key):
                raise Stopped("stale_attempt")
            if row["cancel_requested_at"] or not row["in_budget"]:
                outcome = "unknown"
            updated = c.execute(
                """UPDATE inference_attempts SET status=%s
                   WHERE tenant_id=%s AND turn_id=%s AND attempt_id=%s AND runtime_id=%s
                      AND lease_attempt=%s AND status='issued' RETURNING attempt_id""",
                (outcome, lease.actor.tenant_id, lease.turn_id, key, self.runtime_id, lease.attempt),
            ).fetchone()
            if not updated:
                raise Stopped("stale_attempt")
            if outcome == "unknown":
                c.execute(
                    """UPDATE turns SET status='reconciling',stage='reconcile',
                    lease_until=least(lease_until,clock_timestamp()+interval '1 second')
                    WHERE turn_id=%s""",
                    (lease.turn_id,),
                )
                append(c, lease)
        if outcome == "unknown":
            raise Unavailable("reconciliation_required")

    def require_answer(self, key: UUID):
        with self.jobs.locked(self.lease) as (c, row):
            if (
                not bound(row, self.lease)
                or row["checkpoint"].get("proposal_ref") != str(key)
                or not c.execute(
                    """SELECT 1 FROM inference_attempts WHERE turn_id=%s AND attempt_id=%s
                   AND runtime_id=%s AND lease_attempt=%s AND status='answered' AND call_kind=%s""",
                    (
                        self.lease.turn_id,
                        key,
                        self.runtime_id,
                        self.lease.attempt,
                        "repair" if self.repair else "analysis",
                    ),
                ).fetchone()
            ):
                raise Stopped("stale_attempt")


def recover_model(jobs: Leases, lease: Lease) -> str | None:
    """Called only after confirming there is no warehouse operation to recover."""
    with jobs.locked(lease, cleanup=True) as (c, row):
        latest = c.execute(
            """SELECT status,started_at<=clock_timestamp()-interval '2 minutes'
               FROM inference_attempts WHERE tenant_id=%s AND turn_id=%s AND call_kind<>'health'
               ORDER BY transport DESC LIMIT 1""",
            (lease.actor.tenant_id, lease.turn_id),
        ).fetchone()
        if latest is None:
            return None
        status, late = latest
        if status in {"issued", "unknown"}:
            escalate = late and row["reason_code"] != "recovery_review"
            if escalate:
                c.execute(
                    """INSERT INTO audit(tenant_id,audit_id,principal_id,turn_id,action,decision,policy_revision,trace_ref)
                       VALUES(%s,gen_random_uuid(),%s,%s,'reconcile_model','review_required',%s,%s)""",
                    (
                        lease.actor.tenant_id,
                        lease.actor.principal_id,
                        lease.turn_id,
                        lease.actor.policy_revision,
                        str(lease.correlation),
                    ),
                )
            c.execute(
                """UPDATE turns SET lease_until=clock_timestamp()+%s*interval '1 second',
                   reason_code=CASE WHEN %s THEN 'recovery_review' ELSE reason_code END
                   WHERE turn_id=%s""",
                (min(30, 2 ** min(lease.attempt - 1, 5)), escalate, lease.turn_id),
            )
            if escalate:
                append(c, lease)
            return "deferred"
    # Never replay an old reply into a new lease. There is no committed result.
    jobs.stop(lease, code="dependency_offline")
    return "stopped"
