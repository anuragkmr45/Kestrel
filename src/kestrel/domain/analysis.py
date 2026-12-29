"""Reduce a bounded proposal against one authorized, versioned branch head.

The server constructs the evidence and explicit edit from user intent. A model
can propose a delta, but cannot grant an alias, reverse an exclusion or reset a
cohort. The warehouse must independently authorize the resolved plan at use.
"""

import json
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from jsonschema import Draft202012Validator, FormatChecker

from ..http.contract import ROOT, encode
from .plan import SalesPlan, period

SCHEMA = json.loads((ROOT / "contracts/agent.schema.json").read_text())
PROPOSAL = Draft202012Validator(SCHEMA, format_checker=FormatChecker())


@dataclass(frozen=True, slots=True)
class Base:
    turn: UUID
    branch: UUID
    version: int
    plan: SalesPlan | None = None
    result: UUID | None = None

    @property
    def cohort(self):
        if not self.plan:
            return None
        return self.result if self.plan.population == "rank" else self.plan.cohort


@dataclass(frozen=True, slots=True)
class Evidence:
    """Source aliases are issued by the caller after checking the current principal."""

    base: Base
    snapshot: UUID
    cohort: UUID | None = None
    product_codes: tuple[str, ...] = ()
    metric: str = "net_revenue@5"

    def __post_init__(self):
        if (
            self.base.version < 0
            or (self.base.version and self.base.plan is None)
            or self.metric != "net_revenue@5"
            or self.base.plan
            and self.snapshot != self.base.plan.snapshot
            or self.cohort is not None
            and self.cohort != self.base.cohort
            or len(self.product_codes) > 20
            or len(set(self.product_codes)) != len(self.product_codes)
        ):
            raise ValueError("unavailable_evidence")

    def resolve(self, alias, kind):
        # e1-e4 retain the meanings from examples/agent.json. Reserve e4 for drafts.
        entries = {
            "e1": ("metric", self.metric),
            "e2": ("field", "product_id"),
            "e3": ("cohort", self.cohort),
            "e5": ("field", "month"),
            "e6": ("field", "country"),
            "e7": ("country", "India"),
        }
        entries.update({f"e{i + 8}": ("product_id", code) for i, code in enumerate(self.product_codes)})
        actual, value = entries.get(alias, (None, None))
        if actual != kind or value is None:
            raise ValueError("unavailable_evidence")
        return value


@dataclass(frozen=True, slots=True)
class ProductEdit:
    operation: Literal["set", "exclude", "remove"]
    values: tuple[str, ...]
    reverse_exclusion: bool = False


@dataclass(frozen=True, slots=True)
class Explicit:
    """Only changes independently established from the user, never from the proposal."""

    year: int | None = None
    population: Literal["all_permitted", "rank", "fixed"] | None = None
    top_n: int | None = None
    comparison: Literal["prior_year", "none"] | None = None
    edit: ProductEdit | None = None


def filters(old, changes, evidence, requested):
    products, excluded = old.products, old.excluded
    seen = set()
    for change in changes:
        field = evidence.resolve(change["field"], "field")
        if field not in {"country", "product_id"} or field in seen:
            raise ValueError("invalid_change")
        seen.add(field)
        op = change["operation"]
        values = tuple(evidence.resolve(alias, field) for alias in change["values"])
        if field == "country":
            if op != "set" or values != (old.country,):
                raise ValueError("protected_market")
            continue
        if (
            not requested
            or (op, values) != (requested.operation, requested.values)
            or (op == "remove") != (not values)
            or (op == "remove" and not (products or excluded))
        ):
            raise ValueError("unrequested_change")
        if (
            excluded
            and not requested.reverse_exclusion
            and (op != "exclude" or not set(excluded).issubset(values))
        ):
            raise ValueError("protected_exclusion")
        products = values if op == "set" else ()
        excluded = values if op == "exclude" else ()
    if requested and "product_id" not in seen:
        raise ValueError("missing_change")
    return products, excluded


def reduce(base: Base, evidence: Evidence, proposal: dict, requested: Explicit) -> SalesPlan:
    encode(proposal, 8192)
    if base != evidence.base or not PROPOSAL.is_valid(proposal) or proposal["action"] != "analysis":
        raise ValueError("invalid_proposal")
    evidence.resolve(proposal["metric"], "metric")
    old = base.plan or SalesPlan(snapshot=evidence.snapshot)
    year = requested.year if requested.year is not None else old.year
    if year not in (2024, 2025) or proposal["period"] != period(year):
        raise ValueError("unrequested_period")
    comparison = proposal["comparison"]
    if comparison == "inherit":
        comparison = old.comparison
    if comparison != (requested.comparison or old.comparison):
        raise ValueError("unrequested_comparison")

    products, excluded = filters(old, proposal["changes"], evidence, requested.edit)
    mode = proposal["population"]
    count = proposal["top_n"]
    alias = proposal["source"]
    cohort = None
    if (mode == "fixed") != (alias is not None) or (mode == "rank") != (count is not None):
        raise ValueError("invalid_population")
    if mode == "inherit":
        mode = "fixed" if old.population in {"rank", "fixed"} else "all_permitted"
        if mode == "fixed":
            cohort = evidence.resolve("e3", "cohort")
    elif mode == "fixed":
        cohort = evidence.resolve(alias, "cohort")
    if mode == "fixed" and (products, excluded) != (old.products, old.excluded):
        raise ValueError("membership_change")
    expected = requested.population or (
        "all_permitted" if old.population == "all_permitted" else "fixed"
    )
    if mode != expected or count != requested.top_n:
        raise ValueError("unrequested_population")
    plan = SalesPlan(
        snapshot=evidence.snapshot,
        year=year,
        comparison=comparison,
        population=mode,
        top_n=count,
        cohort=cohort,
        products=products,
        excluded=excluded,
    )
    if tuple(evidence.resolve(a, "field") for a in proposal["dimensions"]) != plan.dimensions:
        raise ValueError("unrequested_grouping")
    return plan


def candidate(base: Base, evidence: Evidence, requested: Explicit) -> dict:
    """Build a deterministic candidate. Validation is mandatory before use."""
    prior = base.plan or SalesPlan(snapshot=evidence.snapshot)
    mode = requested.population or "inherit"
    comparison = requested.comparison or "inherit"
    monthly = (requested.comparison or prior.comparison) == "prior_year"
    products = mode in {"fixed", "rank"} or mode == "inherit" and prior.population != "all_permitted"
    changes = []
    if edit := requested.edit:
        changes.append(
            dict(
                field="e2",
                operation=edit.operation,
                values=[f"e{evidence.product_codes.index(code) + 8}" for code in edit.values],
            )
        )
    return dict(
        action="analysis",
        metric="e1",
        period=period(requested.year or prior.year),
        dimensions=["e2"] if products else ["e5"] if monthly else [],
        changes=changes,
        population=mode,
        source="e3" if mode == "fixed" else None,
        top_n=requested.top_n,
        comparison=comparison,
    )


def scripted(base: Base, evidence: Evidence, requested: Explicit) -> SalesPlan:
    """Exercise precisely the same reducer on the deterministic route."""
    return reduce(base, evidence, candidate(base, evidence, requested), requested)
