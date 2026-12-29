"""Narrow, deterministic synthetic requests. Unmapped text grants no edits."""

import re

from ..domain.analysis import Base, Explicit, ProductEdit
from ..domain.plan import SalesPlan, fixed_request, retained_year
from .questions import NET, SALES, statement, words


def request(base: Base, text: str, reply: tuple[str, str] | None) -> Explicit | str:
    edit = statement(text)
    previous = base.plan
    # Full matches only. An instruction quoted in a question or retrieved
    # from memory cannot become an explicit edit.
    if match := re.fullmatch(
        r"show india net revenue in (2024|2025) (excluding|for) product ([a-z])", edit, flags=re.ASCII
    ):
        if previous and previous.dimensions:
            raise ValueError("explicit_reset_required")
        year, intent, code = match.groups()
        op = "exclude" if intent == "excluding" else "set"
        values = (code.upper(),)
        if previous and op == "exclude":
            if previous.products:
                raise ValueError("explicit_reset_required")
            values = tuple(dict.fromkeys((*previous.excluded, *values)))
        return Explicit(year=int(year), edit=ProductEdit(op, values))
    singular = "remove my product exclusion"
    all_filters = "remove all my product exclusions"
    if edit in {singular, all_filters} and previous and previous.excluded and not previous.dimensions:
        if edit == singular and len(previous.excluded) > 1 and reply != ("exclusions", all_filters):
            return "exclusions"
        return Explicit(edit=ProductEdit("remove", (), reverse_exclusion=True))
    # Match the original utterance without stripping quotes, question marks
    # or invisible characters. These forms confer only a period change.
    if previous and not previous.dimensions and not reply:
        if year := retained_year(text):
            return Explicit(year=year)
    ask = words(text)
    if ask in SALES:
        if not reply or reply[0] != "metric" or reply[1] not in NET:
            return "metric"
        return Explicit(year=2025)
    if ask in {"top five products in 2025", "top 5 products in 2025"}:
        return Explicit(year=2025, population="rank", top_n=5, comparison="none")
    if ask in {
        "rank the top five products again in 2024",
        "top five products in 2024",
        "rank again in 2024",
        "top 5 products in 2024",
    }:
        return Explicit(year=2024, population="rank", top_n=5, comparison="none")
    if (
        previous
        and previous.year == 2025
        and previous.population == "all_permitted"
        and ask
        in {
            "by month, versus 2024",
            "by month versus 2024",
            "by month compared to 2024",
            "compare monthly with 2024",
        }
    ):
        return Explicit(comparison="prior_year")
    if previous and previous.year == 2025 and base.cohort:
        if ask in {"and in 2024", "what about 2024", "2024", "show the top five for 2024 too"}:
            if reply and reply[0] == "cohort":
                if reply[1] in {"keep the 2025 group fixed", "same group", "fixed"}:
                    return Explicit(year=2024, population="fixed")
                if reply[1] in {"rank again", "rank again in 2024"} and previous.top_n:
                    return Explicit(year=2024, population="rank", top_n=previous.top_n)
            return "cohort"
        if ask in {"how did those five do in 2024", "same five in 2024", "same five products in 2024"}:
            if previous.top_n != 5:
                raise ValueError("cohort_size_mismatch")
            return Explicit(year=2024, population="fixed")
    initial = fixed_request(ask)
    if previous and previous.dimensions:
        raise ValueError("explicit_reset_required")
    return Explicit(year=initial.year)


def describe(plan: SalesPlan, receipt) -> str:
    if plan.comparison == "prior_year":
        return (
            f"Monthly India net revenue for {plan.year} versus {plan.year - 1} in INR. "
            "A blank amount means no observation. Growth is unavailable when the prior amount is zero or missing."
        )
    if plan.population != "all_permitted":
        value = f"INR {receipt.total}" if receipt.total is not None else "unavailable"
        scope = "Saved group" if plan.population == "fixed" else f"Top {len(receipt.rows)} products"
        missing = sum(1 for _, net in receipt.rows if net is None)
        note = f" {missing} products have no observation." if missing else ""
        return f"{scope} · India net revenue in {plan.year} was {value}.{note}"
    value = receipt.rows[0][0]
    qualifier = ""
    if plan.products:
        qualifier = " for " + ", ".join(plan.products)
    if plan.excluded:
        qualifier = " excluding " + ", ".join(plan.excluded)
    if value is None:
        return f"India net revenue in {plan.year}{qualifier} is unavailable."
    return f"India net revenue in {plan.year}{qualifier} was INR {value}."
