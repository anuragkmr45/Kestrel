"""Load one versioned branch snapshot under the active grant and lease."""

from dataclasses import replace
from uuid import UUID

from ..control.access import VISIBLE
from ..domain.analysis import Base, Evidence, Explicit
from ..domain.plan import FIRST, SalesPlan
from ..http.contract import encode
from .leases import Fenced, Lease


def document(plan: SalesPlan, result: UUID):
    return dict(
        schema_version=2,
        analysis=plan.analysis(),
        plan=plan.model_dump(mode="json"),
        snapshot_id=str(plan.snapshot),
        result_id=str(result),
    )


def restore(state: dict, version: int, result: UUID, cohort: UUID | None) -> SalesPlan:
    if version == 1:
        # The only pre-reducer analytical state was the K11 T1 query.
        plan = SalesPlan()
        expected = document(plan, result)
        expected.pop("plan")
        expected["schema_version"] = 1
    elif version == 2:
        plan = SalesPlan.model_validate_json(encode(state.get("plan")))
        expected = document(plan, result)
    else:
        raise ValueError("incompatible_state")
    if not result or cohort != plan.cohort or state != expected:
        raise ValueError("incompatible_state")
    return plan


def head(c, row) -> Base:
    args = (row["tenant_id"], row["thread_id"], row["branch_id"], row["expected_version"])
    current = c.execute(
        f"""
        SELECT b.head_state_id,s.state,s.schema_version,s.result_id,s.cohort_result_id
        FROM branches b
        JOIN threads h ON (h.tenant_id,h.thread_id)=(b.tenant_id,b.thread_id)
          AND h.archived_at IS NULL
        LEFT JOIN analysis_states s
          ON (b.tenant_id,b.thread_id,b.head_state_id)=(s.tenant_id,s.thread_id,s.state_id)
        LEFT JOIN turns t ON (s.tenant_id,s.thread_id,s.turn_id)=(t.tenant_id,t.thread_id,t.turn_id)
        WHERE (b.tenant_id,b.thread_id,b.branch_id,b.version)=(%s,%s,%s,%s)
          AND (b.head_state_id IS NULL OR (t.status='succeeded' AND {VISIBLE}))""",
        args,
    ).fetchone()
    if current is None:
        raise PermissionError("branch_unavailable")
    key, state, version, result, cohort = current
    plan = restore(state, version, result, cohort) if key else None
    return Base(row["turn_id"], row["branch_id"], row["expected_version"], plan, result)


def authorize(warehouse, lease: Lease, base: Base) -> Evidence:
    if base.turn != lease.turn_id:
        raise Fenced("foreign_turn")
    refs = {k for k in (base.result, base.cohort) if k}
    if refs and warehouse.visible(lease.actor, refs) != refs:
        raise PermissionError("state_unavailable")
    if base.cohort:
        from warehouse.cohorts import resolve

        with warehouse.session(lease.actor) as c:
            resolve(c, lease.actor, base.cohort, base.plan.snapshot, base.plan.country)
    return Evidence(base, base.plan.snapshot if base.plan else FIRST, base.cohort)


def products(warehouse, lease: Lease, evidence: Evidence, request: Explicit) -> Evidence:
    if evidence.base.turn != lease.turn_id:
        raise Fenced("foreign_turn")
    plan = evidence.base.plan or SalesPlan(snapshot=evidence.snapshot)
    prior = plan.products or plan.excluded
    edits = request.edit.values if request.edit else ()
    codes = tuple(dict.fromkeys((*prior, *edits)))
    if codes:
        warehouse.require_products(lease.actor, plan, codes)
        return replace(evidence, product_codes=codes)
    return evidence
