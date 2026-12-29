"""Validated deterministic sales intent. No model, permission or SQL inputs."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from ..http.contract import validate

FIRST = UUID("20000000-0000-4000-8000-000000000001")


class SalesPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    metric: Literal["net_revenue"] = "net_revenue"
    revision: Literal[5] = 5
    country: Literal["India"] = "India"
    currency: Literal["INR"] = "INR"
    year: Literal[2025] = 2025
    snapshot: UUID = FIRST

    def analysis(self) -> dict:
        view = dict(
            metric=self.metric,
            metric_revision=self.revision,
            currency=self.currency,
            calendar="gregorian",
            reporting_timezone="Asia/Kolkata",
            population="all_permitted",
            period=dict(
                start=date(self.year, 1, 1).isoformat(),
                end_exclusive=date(self.year + 1, 1, 1).isoformat(),
            ),
            dimensions=[],
            filters=[dict(field="country", operator="eq", values=[self.country])],
        )
        validate("AnalysisView", view)
        return view

    def columns(self) -> list[dict]:
        return [dict(name=self.metric, type="decimal", unit=self.currency)]


def fixed_request(text: str) -> SalesPlan:
    if text.strip().casefold().rstrip(".?") not in {
        "show india revenue in 2025",
        "india net revenue in 2025",
        "show india net revenue in 2025",
    }:
        raise ValueError("unsupported_request")
    return SalesPlan()
