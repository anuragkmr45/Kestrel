"""Compile only the four reviewed shapes. SQL text and all identifiers are server-owned."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from math import isfinite
from types import MappingProxyType

import sqlglot
from sqlglot import exp

from src.kestrel.domain.plan import SalesPlan

from .adapter import FIXED

_SCOPE = """
    FROM certified.daily_sales
    WHERE snapshot_id = %(snapshot_id)s::uuid AND country = %(country)s::text
      AND currency = %(currency)s::text AND business_day < %(end_exclusive)s::date
      AND (cardinality(%(products)s::text[]) = 0 OR product_id = ANY(%(products)s::text[]))
      AND NOT (product_id = ANY(%(excluded)s::text[]))
"""
_YEAR = _SCOPE + " AND business_day >= %(start)s::date"
_TOTAL = "SELECT SUM(net_amount) AS net_revenue " + _YEAR
_RANK = (
    "SELECT product_id, SUM(net_amount) AS net_revenue "
    + _YEAR
    + """
    GROUP BY product_id
    ORDER BY net_revenue DESC NULLS LAST, product_id COLLATE "C"
    LIMIT %(top_n)s::integer"""
)
_MONTH = (
    """
    WITH by_month AS (
      SELECT EXTRACT(MONTH FROM business_day)::integer AS n,
        SUM(net_amount) FILTER (WHERE business_day >= %(start)s::date) AS current_net,
        SUM(net_amount) FILTER (WHERE business_day < %(start)s::date) AS prior_net
"""
    + _SCOPE
    + """
        AND business_day >= %(prior)s::date
      GROUP BY EXTRACT(MONTH FROM business_day)::integer
    )
    SELECT make_date(%(year)s::integer, m.n, 1) AS month,
      b.current_net AS current, b.prior_net AS prior,
      ROUND((b.current_net - b.prior_net) / NULLIF(b.prior_net,0), 6) AS growth
    FROM generate_series(1,12) AS m(n) LEFT JOIN by_month b ON b.n=m.n
    ORDER BY m.n
"""
)
TEMPLATES = MappingProxyType(dict(total=_TOTAL, rank=_RANK, monthly=_MONTH, fixed=FIXED))
PROJECTIONS = dict(
    total=("net_revenue",),
    rank=("product_id", "net_revenue"),
    monthly=("month", "current", "prior", "growth"),
    fixed=("product_id", "net_revenue"),
)
NODES = frozenset(
    """
    select alias from table tablealias placeholder column identifier where cast datatype literal
    eq lt gte and or not any paren arraysize sum group order ordered collate limit join
    with cte explodinggenerateseries extract var datefromparts sub filter nullif div round
""".split()
)
FIELDS = frozenset(
    """
    snapshot_id country currency business_day product_id net_amount net_revenue
    cohort_id member_rank n current_net prior_net
""".split()
)


@dataclass(frozen=True, slots=True)
class Query:
    shape: str
    sql: str
    args: dict
    row_cap: int


def compile_sales(plan: SalesPlan) -> Query:
    if not isinstance(plan, SalesPlan):
        raise ValueError("typed_plan_required")
    # Re-validate even a model created through unchecked copy/construct.
    checked = SalesPlan.model_validate_json(plan.model_dump_json())
    if checked.model_dump() != plan.model_dump():
        raise ValueError("invalid_plan")
    shape = (
        "fixed"
        if checked.cohort
        else "rank"
        if checked.top_n
        else "monthly"
        if checked.comparison == "prior_year"
        else "total"
    )
    args = dict(
        snapshot_id=checked.snapshot,
        country=checked.country,
        currency=checked.currency,
        start=date(checked.year, 1, 1),
        end_exclusive=date(checked.year + 1, 1, 1),
    )
    cap = 1
    if shape == "fixed":
        args["cohort_id"] = checked.cohort
        cap = 100
    else:
        args.update(products=list(checked.products), excluded=list(checked.excluded))
        if shape == "rank":
            args["top_n"] = cap = checked.top_n
        if shape == "monthly":
            args.update(year=checked.year, prior=date(checked.year - 1, 1, 1))
            cap = 12
    sql = TEMPLATES[shape]
    if validate_sql(shape, sql) != set(args):
        raise ValueError("unexpected_bindings")
    return Query(shape, sql, args, cap)


@lru_cache(maxsize=4)
def validate_sql(shape: str, sql: str) -> frozenset[str]:
    """Validate structure and exact text. No reprinting, transformations or alternate dialects."""
    if shape not in TEMPLATES or len(sql) > 4096:
        raise ValueError("unapproved_sql")
    try:
        parsed = sqlglot.parse(sql, read="postgres", error_level=sqlglot.ErrorLevel.RAISE)
    except (sqlglot.errors.SqlglotError, RecursionError):
        raise ValueError("invalid_postgres") from None
    if len(parsed) != 1 or not isinstance(parsed[0], exp.Select):
        raise ValueError("single_select_required")
    tree = parsed[0]
    nodes = list(tree.walk())
    if len(nodes) > 256 or any(n.key not in NODES for n in nodes):
        raise ValueError("unsupported_ast")
    relations = [("certified", "daily_sales")]
    if shape == "fixed":
        relations.append(("certified", "authorized_members"))
    if shape == "monthly":
        relations.extend([("", "by_month"), ("", "")])
    if sorted((t.db, t.name) for t in tree.find_all(exp.Table)) != sorted(relations):
        raise ValueError("invalid_relation")
    if any(c.name not in FIELDS for c in tree.find_all(exp.Column)):
        raise ValueError("invalid_field")
    joins = list(tree.find_all(exp.Join))
    if len(joins) != int(shape in {"fixed", "monthly"}) or any(j.side != "LEFT" for j in joins):
        raise ValueError("invalid_join")
    if tuple(field.alias_or_name for field in tree.expressions) != PROJECTIONS[shape]:
        raise ValueError("invalid_projection")
    if sql != TEMPLATES[shape]:
        raise ValueError("unapproved_sql")
    return frozenset(n.name for n in nodes if isinstance(n, exp.Placeholder))


@dataclass(frozen=True, slots=True)
class Budget:
    max_cost: float = 50000
    max_fact_scan: int = 100000
    max_join_rows: int = 250000
    max_sort_bytes: int = 8 * 1024 * 1024

    def __post_init__(self):
        if type(self.max_cost) not in (int, float) or not isfinite(self.max_cost) or self.max_cost <= 0:
            raise ValueError("invalid_cost_limit")
        for cap in (self.max_fact_scan, self.max_join_rows, self.max_sort_bytes):
            if type(cap) is not int or cap <= 0:
                raise ValueError("invalid_plan_limit")

    def check(self, plan: dict, *, fact_bound: Callable[[], int] | None = None) -> float:
        cost = plan.get("Total Cost")
        if type(cost) not in (int, float) or not isfinite(cost) or not 0 <= cost <= self.max_cost:
            raise ValueError("plan_over_budget")
        pending = [plan]
        scanned = 0
        bound = None
        seen = 0
        while pending:
            node = pending.pop()
            seen += 1
            children = node.get("Plans", [])
            if seen + len(pending) + len(children) > 512:
                raise ValueError("plan_too_complex")
            pending.extend(children)
            rows = node.get("Plan Rows")
            kind = node.get("Node Type", "")
            if not kind or type(rows) is not int or rows < 0:
                raise ValueError("missing_plan_estimate")
            if kind == "Seq Scan" and node.get("Relation Name") == "daily":
                # EXPLAIN rows are output estimates after filtering, even on a full heap scan.
                if bound is None:
                    bound = fact_bound() if fact_bound else None
                    if type(bound) is not int or bound < 0:
                        raise ValueError("missing_scan_bound")
                scanned += max(rows, bound)
                if scanned > self.max_fact_scan:
                    raise ValueError("plan_over_budget")
            if (
                (kind.endswith("Join") or kind == "Nested Loop")
                and rows > self.max_join_rows
                or "Sort" in kind
                and rows * node.get("Plan Width", self.max_sort_bytes + 1) > self.max_sort_bytes
            ):
                raise ValueError("plan_over_budget")
        return cost
