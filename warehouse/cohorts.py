"""K15. Resolve immutable, ranked receipt rows inside an authorized warehouse transaction."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from src.kestrel.domain.identity import Principal
from src.kestrel.domain.plan import SalesPlan
from warehouse.sales import Source, Warehouse, amount, time_limit


@dataclass(frozen=True, slots=True)
class Cohort:
    result_id: UUID
    snapshot_id: UUID
    scope_version: UUID
    expires_at: datetime
    members: tuple[str, ...]


def resolve(c, actor: Principal, result_id: UUID, snapshot_id: UUID, country: str) -> Cohort:
    """Use Warehouse.session(actor). Pass the original result handle, never client-supplied IDs."""
    if not actor.allows("read_result") or not isinstance(result_id, UUID):
        raise PermissionError("cohort_unavailable")
    rows = c.execute(
        """SELECT member_rank, product_id, scope_version, expires_at
           FROM certified.authorized_members
           WHERE cohort_id=%s AND snapshot_id=%s AND country=%s AND policy_revision=%s
             AND current_setting('kestrel.tenant_id',true)=%s
             AND current_setting('kestrel.principal_id',true)=%s
             AND current_setting('kestrel.scope_ref',true)=%s
             AND %s > statement_timestamp()
           ORDER BY member_rank LIMIT 101""",
        (
            result_id,
            snapshot_id,
            country,
            actor.policy_revision,
            str(actor.tenant_id),
            str(actor.principal_id),
            actor.scope_ref,
            actor.expires_at,
        ),
    ).fetchall()
    if not 1 <= len(rows) <= 100 or any(rank != i for i, (rank, *_) in enumerate(rows, 1)):
        raise PermissionError("cohort_unavailable")
    return Cohort(result_id, snapshot_id, rows[0][2], rows[0][3], tuple(row[1] for row in rows))


class RankPlan(SalesPlan):
    """The synthetic rank fixture, independent of the K16 compiler."""

    population: Literal["rank"] = "rank"
    top_n: int = Field(default=5, ge=1, le=100)

    def analysis(self):
        return dict(super().analysis(), population="rank", dimensions=["product_id"], top_n=self.top_n)

    def columns(self):
        return [
            {"name": "product_id", "type": "text"},
            {"name": self.metric, "type": "decimal", "unit": self.currency},
        ]


class RankSource(Source):
    plan: RankPlan


def unfiltered_rank(plan: RankPlan) -> bool:
    # This reference only handles the unfiltered D02 ranking. K16 owns filtering.
    return not (
        getattr(plan, "products", ())
        or getattr(plan, "excluded", ())
        or getattr(plan, "comparison", "none") != "none"
    )


class RankedWarehouse(Warehouse):
    """One annual ranking per operation. Original receipt is the only cohort authority."""

    def prepare(self, p, plan):
        if not isinstance(plan, RankPlan) or not p.allows("analyze"):
            raise PermissionError("rank_denied")
        source = super().prepare(p, plan)
        return RankSource(plan=plan, **source.model_dump(exclude={"plan"}))

    def compute(self, c, source, deadline):
        if not isinstance(source, RankSource):
            raise TypeError("rank_source_required")
        plan = source.plan
        if not unfiltered_rank(plan):
            raise ValueError("unsupported_rank_filter")
        period = plan.analysis()["period"]
        query = """SELECT product_id, sum(net_amount) AS revenue
          FROM certified.daily_sales
          WHERE snapshot_id=%s AND country=%s AND currency=%s
            AND business_day>=%s AND business_day<%s
          GROUP BY product_id ORDER BY revenue DESC NULLS LAST,product_id COLLATE "C" LIMIT %s"""
        args = (
            plan.snapshot,
            plan.country,
            plan.currency,
            period["start"],
            period["end_exclusive"],
            plan.top_n,
        )
        time_limit(c, deadline, 2000)
        if (
            c.execute("EXPLAIN (FORMAT JSON) " + query, args).fetchone()[0][0]["Plan"]["Total Cost"]
            > 50000
        ):
            raise ValueError("plan_over_budget")
        time_limit(c, deadline, 15000)
        with c.cursor(name="ranked_members") as rows:
            rows.itersize = 8
            rows.execute(query, args)
            return [[member, amount(net)] for member, net in rows]
