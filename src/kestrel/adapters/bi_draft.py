"""K28 private, disposable comparison. No write transport or arbitrary data requests."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from ..domain.plan import SalesPlan


def require(condition):
    if not condition:
        raise ValueError("draft_evidence")


@dataclass(frozen=True, slots=True, repr=False)
class Comparison:
    rank: UUID
    fixed: UUID
    expires: datetime
    rows: tuple[tuple[str, Decimal, Decimal], ...]

    def current(self):
        require(datetime.now(UTC) < self.expires)

    def match(self, records):
        self.current()
        require(type(records) is list and len(records) == len(self.rows))
        for record, (product, left, right) in zip(records, self.rows, strict=True):
            require(type(record) is dict and set(record) == {"product_id", "inr_2025", "inr_2024"})
            require(record["product_id"] == product)
            for key, amount in (("inr_2025", left), ("inr_2024", right)):
                value = record[key]
                require(type(value) in (int, Decimal) and Decimal(value) == amount)


async def comparison(client, rank_turn, fixed_turn):
    """Re-authorize both turns and pages using the requesting session on every render."""
    rank = await client.getTurn(turn_id=rank_turn)
    fixed = await client.getTurn(turn_id=fixed_turn)
    require(rank["turn_id"] == rank_turn and fixed["turn_id"] == fixed_turn and rank_turn != fixed_turn)
    require(rank["thread_id"] == fixed["thread_id"] and rank["branch_id"] == fixed["branch_id"])
    require(rank["committed_version"] == fixed["expected_version"] == fixed["committed_version"] - 1)
    a, b = UUID(rank["result_id"]), UUID(fixed["result_id"])
    require(a != b)
    pages = []
    for turn, plan in (
        (rank, SalesPlan(population="rank", top_n=5)),
        (fixed, SalesPlan(population="fixed", year=2024, cohort=a)),
    ):
        require(turn["status"] == "succeeded" and turn["analysis"] == plan.analysis())
        pages.append(await client.getResult(result_id=turn["result_id"]))
    return retained(a, b, *pages)


def retained(a: UUID, b: UUID, first: dict, second: dict):
    """Validate both complete, independently authorized result pages."""
    require(a != b)
    for result, page, plan in (
        (a, first, SalesPlan(population="rank", top_n=5)),
        (b, second, SalesPlan(population="fixed", year=2024, cohort=a)),
    ):
        require(page["result_id"] == str(result) and "next_cursor" not in page)
        require(page["analysis"] == plan.analysis() and page["columns"] == plan.columns())
        require(len(page["rows"]) == 5)
    require(
        first["source"]
        == second["source"]
        == "Synthetic retail sales · certified.daily_sales · net_revenue@5"
        and first["as_of"] == second["as_of"]
    )
    rows = []
    for (product, left), (member, right) in zip(first["rows"], second["rows"], strict=True):
        require(type(product) is str and product == member and re.fullmatch("[A-F]", product))
        for amount in (left, right):
            require(type(amount) is str and re.fullmatch(r"[0-9]{1,16}\.[0-9]{2}", amount))
        rows.append((product, Decimal(left), Decimal(right)))
    require(len({r[0] for r in rows}) == 5 and rows == sorted(rows, key=lambda r: (-r[1], r[0])))
    expires = min(datetime.fromisoformat(p["expires_at"]) for p in (first, second))
    result = Comparison(a, b, expires, tuple(rows))
    result.current()
    return result
