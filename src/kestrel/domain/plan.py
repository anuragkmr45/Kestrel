"""Frozen sales intents. No SQL, permission or user-controlled identifiers."""

import re
from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_serializer, model_validator

from ..http.contract import validate

FIRST = UUID("20000000-0000-4000-8000-000000000001")
Product = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_-]{0,31}$")]


def period(year: int) -> dict[str, str]:
    return dict(start=date(year, 1, 1).isoformat(), end_exclusive=date(year + 1, 1, 1).isoformat())


class SalesPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    metric: Literal["net_revenue"] = "net_revenue"
    revision: Literal[5] = 5
    country: Literal["India"] = "India"
    currency: Literal["INR"] = "INR"
    year: int = Field(default=2025, ge=2024, le=2025)
    snapshot: UUID = FIRST
    comparison: Literal["none", "prior_year"] = "none"
    population: Literal["all_permitted", "rank", "fixed"] = "all_permitted"
    top_n: int | None = Field(default=None, ge=1, le=100)
    cohort: UUID | None = None
    products: tuple[Product, ...] = Field(default=(), max_length=20)
    excluded: tuple[Product, ...] = Field(default=(), max_length=20)

    @model_validator(mode="after")
    def supported(self) -> Self:
        if (self.population == "rank") != (self.top_n is not None):
            raise ValueError("rank_requires_count")
        if (self.population == "fixed") != (self.cohort is not None):
            raise ValueError("fixed_requires_receipt")
        if self.comparison == "prior_year" and (self.year != 2025 or self.population != "all_permitted"):
            raise ValueError("unsupported_comparison")
        codes = self.products + self.excluded
        if len(set(codes)) != len(codes) or (self.products and self.excluded):
            raise ValueError("conflicting_product_filters")
        return self

    @model_serializer(mode="wrap")
    def compatible(self, handler):
        # Existing T1 receipts and recovery digests must retain their original wire shape.
        doc = handler(self)
        for field, default in (
            ("comparison", "none"),
            ("population", "all_permitted"),
            ("top_n", None),
            ("cohort", None),
            ("products", ()),
            ("excluded", ()),
        ):
            if getattr(self, field) == default:
                doc.pop(field, None)
        return doc

    @property
    def dimensions(self) -> tuple[str, ...]:
        if self.population != "all_permitted":
            return ("product_id",)
        return ("month",) if self.comparison == "prior_year" else ()

    def analysis(self) -> dict:
        view = dict(
            metric=self.metric,
            metric_revision=self.revision,
            currency=self.currency,
            calendar="gregorian",
            reporting_timezone="Asia/Kolkata",
            population=self.population,
            period=period(self.year),
            dimensions=list(self.dimensions),
            filters=[dict(field="country", operator="eq", values=[self.country])],
        )
        if self.top_n is not None:
            view["top_n"] = self.top_n
        if self.cohort is not None:
            view["cohort"] = dict(result_id=str(self.cohort), mode="fixed")
        if self.comparison == "prior_year":
            view["comparison_period"] = period(self.year - 1)
        if codes := self.excluded or self.products:
            op = "exclude" if self.excluded else ("eq" if len(codes) == 1 else "in")
            view["filters"].append(dict(field="product_id", operator=op, values=list(codes)))
        validate("AnalysisView", view)
        return view

    def columns(self) -> list[dict]:
        money = dict(name=self.metric, type="decimal", unit=self.currency)
        if self.comparison == "prior_year":
            return [
                dict(name="month", type="date"),
                dict(money, name="current"),
                dict(money, name="prior"),
                dict(name="growth", type="decimal", unit="ratio"),
            ]
        if self.population != "all_permitted":
            return [dict(name="product_id", type="text"), money]
        return [money]


_KEEP = r"(?:please )?(?:keep|retain|reuse|apply) (?:these|the same) filters"
_PERIOD = tuple(
    re.compile(pattern, re.ASCII | re.IGNORECASE)
    for pattern in (
        _KEEP + r" for (2024|2025)\.?",
        r"for (2024|2025), " + _KEEP + r"\.?",
        r"(2024|2025) ke liye (?:ye|yahi) filters (?:rakho|rakhiye)\.?",
        r"same filters (2024|2025) ke liye (?:rakho|rakhiye)\.?",
        r"(2024|2025) के लिए यही (?:फ़|फ|फ़)िल्टर (?:रखें|रखिए)[।.]?",
    )
)


def retained_year(text: str) -> int | None:
    """Recognize a standalone direction to keep the current filters for a period."""
    for form in _PERIOD:
        if match := form.fullmatch(text):
            return int(match[1])
    return None


def fixed_request(text: str) -> SalesPlan:
    if text.strip().casefold().rstrip(".?") not in {
        "show india revenue in 2025",
        "india net revenue in 2025",
        "show india net revenue in 2025",
    }:
        raise ValueError("unsupported_request")
    return SalesPlan()
