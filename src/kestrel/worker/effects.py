"""One scoped query effect and one result manifest. Never hold a control lock across a call."""

import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from warehouse.sales import Receipt, Source

from ..control.pages import instant
from ..http.contract import encode
from .catalogue import require_sales
from .idle import enqueue
from .leases import LIMITS, Lease, Leases, Stopped, append, bound
from .state import document, head


def digest(source: Source) -> str:
    data = json.dumps(source.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def manifest(source: Source, result_id: UUID) -> dict:
    return dict(
        result_id=str(result_id),
        as_of=instant(source.as_of),
        expires_at=instant(source.expires_at),
        source="Synthetic retail sales · certified.daily_sales · net_revenue@5",
        analysis=source.plan.analysis(),
        columns=source.plan.columns(),
    )


class Effects:
    def __init__(self, jobs: Leases):
        self.jobs = jobs

    def dispatch(self, lease: Lease, source: Source) -> UUID:
        key = uuid4()
        with self.jobs.locked(lease) as (c, row):
            release = require_sales(c, row, pin=True)
            head(c, row)
            # Leave room to verify, compose and commit after dispatch. A lost
            # response may require additional inspections outside this budget.
            if row["checkpoint"].get("visits", 0) + 4 > LIMITS["graph_node_visits"]:
                raise Stopped("node_limit")
            c.execute(
                """INSERT INTO operations(tenant_id,thread_id,turn_id,operation_id,step_key,kind,
                       status,input_digest,metadata)
                 VALUES (%s,%s,%s,%s,'primary','query','reserved',%s,%s)""",
                (
                    lease.actor.tenant_id,
                    row["thread_id"],
                    lease.turn_id,
                    key,
                    digest(source),
                    Jsonb(source.model_dump(mode="json")),
                ),
            )
            issued = c.execute(
                """UPDATE operations SET status='dispatching'
                          WHERE operation_id=%s AND status='reserved' RETURNING operation_id""",
                (key,),
            ).fetchone()
            if not issued:
                raise Stopped("lost_reservation")
            self.jobs.record(
                c,
                row,
                lease,
                "execute",
                operation_id=str(key),
                plan_ref=str(key),
                catalogue_id=str(release),
                evidence_revision=source.plan.revision,
            )
            append(c, lease)
        return key

    def read(self, lease: Lease):
        with self.jobs.locked(lease, cleanup=True) as (c, _):
            row = c.execute(
                """SELECT operation_id,status,input_digest,metadata FROM operations
                    WHERE turn_id=%s AND kind='query'""",
                (lease.turn_id,),
            ).fetchone()
            if not row:
                return None
            key, status, expected, data = row
            source = Source.model_validate_json(encode(data))
            if digest(source) != expected:
                raise ValueError("intent_mismatch")
            return key, status, source

    def uncertain(self, lease: Lease, key: UUID):
        with self.jobs.locked(lease, cleanup=True) as (c, row):
            c.execute(
                """UPDATE operations SET status='unknown' WHERE turn_id=%s AND operation_id=%s
                         AND status='dispatching'""",
                (lease.turn_id, key),
            )
            c.execute(
                """UPDATE turns SET status='reconciling',stage='reconcile',
                           lease_until=least(lease_until,clock_timestamp()+interval '1 second')
                       WHERE turn_id=%s""",
                (lease.turn_id,),
            )
            return append(c, lease)

    def abandon_reservation(self, lease: Lease, key: UUID):
        """A reservation that never became dispatching cannot have left this service."""
        with self.jobs.locked(lease, cleanup=True) as (c, _):
            closed = c.execute(
                """UPDATE operations SET status='failed'
                WHERE turn_id=%s AND operation_id=%s AND kind='query' AND status='reserved'
                RETURNING operation_id""",
                (lease.turn_id, key),
            ).fetchone()
            if not closed:
                raise Stopped("changed_reservation")

    def defer(self, lease: Lease):
        """Persist bounded inspection backoff. Escalate once after two minutes."""
        with self.jobs.locked(lease, cleanup=True) as (c, row):
            age = c.execute(
                """SELECT created_at<=clock_timestamp()-interval '2 minutes'
                FROM operations WHERE turn_id=%s AND kind='query'""",
                (lease.turn_id,),
            ).fetchone()
            if not age:
                raise Stopped("missing_operation")
            escalate = age[0] and row["reason_code"] != "recovery_review"
            if escalate:
                # Join by (tenant, turn, kind='query') to obtain the one immutable operation key.
                c.execute(
                    """INSERT INTO audit(tenant_id,audit_id,principal_id,turn_id,action,
                        decision,policy_revision,trace_ref)
                    VALUES(%s,gen_random_uuid(),%s,%s,'reconcile_query','review_required',%s,%s)""",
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
                """UPDATE turns SET lease_until=clock_timestamp()+%s * interval '1 second',
                   reason_code=CASE WHEN %s THEN 'recovery_review' ELSE reason_code END
                   WHERE turn_id=%s""",
                (delay, escalate, lease.turn_id),
            )
            if escalate:
                append(c, lease)
        return "reconcile"

    def settle(self, lease: Lease, key: UUID, source: Source, receipt: Receipt):
        if receipt.status not in ("ready", "stopped"):
            raise Stopped("unsettled")
        with self.jobs.locked(lease, cleanup=True) as (c, row):
            p = lease.actor
            success = receipt.status == "ready" and receipt.result_id is not None
            existing = c.execute(
                """SELECT status,external_ref FROM operations WHERE operation_id=%s
                 AND turn_id=%s AND input_digest=%s AND kind='query' FOR UPDATE""",
                (key, lease.turn_id, digest(source)),
            ).fetchone()
            if not existing:
                raise ValueError("intent_mismatch")
            old, ref = existing
            if old == "succeeded" and success and ref == str(receipt.result_id):
                return
            if old not in ("dispatching", "unknown"):
                raise Stopped("unexpected_effect")
            c.execute(
                """UPDATE operations SET status=%s, external_ref=%s WHERE operation_id=%s""",
                ("succeeded" if success else "failed", str(receipt.result_id) if success else None, key),
            )
            if success:
                c.execute(
                    """INSERT INTO results (tenant_id,result_id,thread_id,operation_id,snapshot_ref,
                    data_ref,scope_ref,manifest,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        p.tenant_id,
                        receipt.result_id,
                        row["thread_id"],
                        key,
                        str(source.plan.snapshot),
                        str(key),
                        p.scope_ref,
                        Jsonb(manifest(source, receipt.result_id)),
                        source.expires_at,
                    ),
                )
                if (
                    row["in_budget"]
                    and not row["cancel_requested_at"]
                    and bound(row, lease)
                    and row["checkpoint"].get("operation_id", str(key)) == str(key)
                    and row["checkpoint"].get("plan_ref", str(key)) == str(key)
                    and row["checkpoint"].get("verified_result_id", str(receipt.result_id))
                    == str(receipt.result_id)
                    and row["checkpoint"].get("visits", 0) < LIMITS["graph_node_visits"]
                    and source.expires_at > datetime.now(UTC)
                ):
                    self.jobs.record(
                        c,
                        row,
                        lease,
                        "verify",
                        operation_id=str(key),
                        plan_ref=str(key),
                        verified_result_id=str(receipt.result_id),
                    )
                    append(c, lease)

    def complete(
        self, lease: Lease, source: Source, receipt: Receipt, answer: str, *, cohort=None, input_units=0
    ):
        with self.jobs.locked(lease) as (c, row):
            require_sales(c, row)
            if (
                source.expires_at <= datetime.now(UTC)
                or not c.execute(
                    """
                    SELECT 1 FROM results r JOIN operations o USING(tenant_id,thread_id,operation_id)
                    WHERE o.turn_id=%s AND o.kind='query' AND o.status='succeeded' AND o.input_digest=%s
                    AND r.result_id=%s AND r.expires_at>clock_timestamp() AND r.revoked_at IS NULL
                    AND r.scope_ref=%s""",
                    (lease.turn_id, digest(source), receipt.result_id, lease.actor.scope_ref),
                ).fetchone()
            ):
                raise Stopped("unverified")
            prior = head(c, row)
            if cohort != source.plan.cohort or cohort is not None and cohort != prior.cohort:
                raise Stopped("unverified_cohort")
            state = document(source.plan, receipt.result_id)
            self.jobs.record(c, row, lease, "complete")
            version = c.execute(
                """SELECT commit_success(%s,%s,%s,%s,%s,%s,%s,%s,2)""",
                (
                    lease.actor.tenant_id,
                    lease.turn_id,
                    lease.token,
                    uuid4(),
                    Jsonb(state),
                    answer,
                    receipt.result_id,
                    cohort,
                ),
            ).fetchone()[0]
            enqueue(c, lease.actor, row["branch_id"], version, input_units=input_units)
            return version
