"""Independent ambiguity checks for explicit evidence. Never infer a query from wording.

Missing cues may lead to clarification, never a new predicate, a substituted aggregate or a
different period. Compare supported language cues against a common representation. Identifier checks,
permissions, units, ranking caps and type checks apply to all languages in the core validator.
"""

import calendar
import re
from datetime import date, timedelta

from apps.interactive.catalogue import terms
from apps.interactive.constraints import verify_predicates
from apps.interactive.language import cues
from apps.interactive.query import calendar_shift, check
from apps.interactive.wire import Metric

_AGGREGATION = {
    "avg": {"mean", "avg", "average"},
    "sum": {"sum", "summed", "totals", "total", "combined"},
    "min": {"minimum", "min"},
    "max": {"maximum", "max"},
    "stddev": {"stddev", "deviation"},
    "median": {"median"},
}
_MISSING = {
    "missing",
    "absent",
    "null",
    "nulls",
    "blank",
    "unrecorded",
    "unknown",
    "empty",
    "incomplete",
}
_GRAINS = {
    "day": "daily",
    "week": "weekly",
    "month": "monthly",
    "quarter": "quarterly",
    "year": "yearly",
}


def boundaries(today, unit):
    if unit == "year":
        return today.replace(month=1, day=1), 12
    if unit == "quarter":
        return today.replace(month=((today.month - 1) // 3) * 3 + 1, day=1), 3
    if unit == "month":
        return today.replace(day=1), 1
    if unit == "week":
        return today - timedelta(days=today.weekday()), 0
    return today, 0


def time_evidence(ctx, p, raw, words):
    text = cues(ctx.question)
    previous = ctx.state if raw.follow_up else None
    today = date.fromisoformat(ctx.today)
    if p.grain != "none" and (not previous or previous.grain != p.grain):
        # A date filter alone is not a requested breakdown.
        groups = {p.grain, p.grain + "s", _GRAINS[p.grain]}
        check(words & groups or words & {"trend", "trends", "timeline", "series", "running"}, "grouping")
        if p.grain in words and not words & {
            "by",
            "per",
            "each",
            "every",
            "across",
            "group",
            "grouped",
            "grouping",
            "trend",
            "trends",
            "timeline",
            "series",
            "over",
            "running",
            "best",
            "worst",
        }:
            check(not words & {"last", "this", "previous", "next", "prior"}, "grouping")
    for grain, adj in _GRAINS.items():
        if adj in words or re.search(r"\b(?:by|per|each|every)\s+" + grain + r"s?\b", text):
            check(p.grain == grain, "grouping")
    # Respect explicitly supplied calendar years. A numeric comparison can also contain
    # four digits, so do not turn a bound value into a date requirement.
    filter_numbers = {ctx.refs()[f.value].label for f in p.filters if f.value}
    years = {
        v
        for v in re.findall(r"(?<!\w)(?<!\d\.)([1-9]\d{3})(?!\w|\.\d)", text)
        if v not in filter_numbers
    }
    if years:
        check(p.start, "date")
        start = date.fromisoformat(p.start)
        last = date.fromisoformat(p.end_exclusive) - timedelta(days=1)
        covered = set(range(start.year, last.year + 1))
        if p.comparison == "prior_year":
            covered |= {v - 1 for v in covered}
        check(all(int(n) in covered for n in years), "date")
        if len(years) == 1:
            month_names = {s.casefold() for s in (*calendar.month_name[1:], *calendar.month_abbr[1:])}
            specific = words & (
                month_names
                | {
                    "first",
                    "last",
                    "half",
                    "since",
                    "until",
                    "before",
                    "after",
                    "from",
                    "through",
                    "quarter",
                    "q1",
                    "q2",
                    "q3",
                    "q4",
                    "ytd",
                }
            )
            if not specific and not re.search(r"\d{4}[-/]\d", text):
                requested = int(next(iter(years)))
                check(start == date(requested, 1, 1) and last == date(requested, 12, 31), "date")
    dates = re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", text)
    if dates:
        check(p.start, "date")
        check(
            all(
                date.fromisoformat(p.start)
                <= date.fromisoformat(k)
                <= date.fromisoformat(p.end_exclusive)
                for k in dates
            ),
            "date",
        )
    relative = re.findall(r"\b(last|prior|previous|this|current)\s+(year|month|week|quarter)\b", text)
    if (
        len(relative) == 1
        and not years
        and not words
        & {
            "compare",
            "comparison",
            "versus",
            "vs",
            "change",
            "growth",
            "decline",
            "since",
            "through",
            "to",
            "before",
            "after",
        }
    ):
        which, unit = relative[0]
        start, months = boundaries(today, unit)
        if which not in ("this", "current"):
            start = calendar_shift(start, -months) if months else start - timedelta(days=7)
        end = calendar_shift(start, months) if months else start + timedelta(days=7)
        check((p.start, p.end_exclusive) == (start.isoformat(), end.isoformat()), "date")
    if words & {"compare", "versus", "vs", "comparison"} and (
        relative or years or words & {"period", "year", "quarter"}
    ):
        check(p.comparison != "none", "date")


def verify_intent(ctx, fragment, p, raw):
    verify_predicates(ctx, fragment, p, raw)
    text = cues(ctx.question)
    words = set(terms(text))
    refs = ctx.refs()
    previous = ctx.state if raw.follow_up else None
    missing = words & _MISSING

    wants_count = bool(words & {"count", "counts", "many", "number"})

    if "distinct" in words or "unique" in words:
        check(any(m.aggregate == "count_distinct" for m in p.measures) or not wants_count, "metric")
    ops = {op for op, cues in _AGGREGATION.items() if words & cues}
    if (
        len(ops) == 1
        and not missing
        and (not wants_count or "sum" not in ops or words & {"sum", "summed"})
    ):
        requested = next(iter(ops))
        if p.calculation not in ("running_total", "percent_of_total") and (not previous or raw.measures):
            check(
                all(
                    (
                        fragment.metrics[m.ref]["operation"]
                        if isinstance(refs[m.ref], Metric)
                        else m.aggregate
                    )
                    == requested
                    for m in p.measures
                ),
                "metric",
            )
    if wants_count and not ops and not missing and not words & {"duplicate", "duplicates"}:
        check(
            any(
                m.aggregate in ("count", "count_distinct")
                or isinstance(refs[m.ref], Metric)
                and fragment.metrics[m.ref]["operation"].startswith("count")
                for m in p.measures
            ),
            "metric",
        )
    if raw.edit == "clear":
        from apps.interactive.constraints import clear_scope

        removed = clear_scope(ctx, fragment, raw)
        check(
            p.filters == [f for f in previous.filters if removed and f.column not in removed], "filter"
        )

    if raw.edit == "exclude_first":
        check(
            words
            & {
                "exclude",
                "excluding",
                "without",
                "remove",
                "omit",
                "skip",
                "discard",
                "drop",
                "except",
                "leave",
            },
            "filter",
        )

    for side, count in re.findall(r"\b(top|bottom)\s+(\d{1,4})\b", text):
        check(p.rank == side and p.limit == int(count), "grouping")
    time_evidence(ctx, p, raw, words)
    check_changes(ctx, fragment, p, raw, words)


def check_changes(ctx, fragment, p, raw, words):
    """Compare concrete requested fields with the proposed grouping and current checkpoint."""
    prior = ctx.state if raw.follow_up else None
    if ctx.state and not raw.follow_up and not words & {"new", "switch", "reset"}:
        references = {
            "those",
            "them",
            "same",
            "remaining",
            "instead",
            "previously",
            "earlier",
            "above",
            "again",
            "also",
        }
        check(not words & references, "ambiguous")
    # Never accept an extra year or a default date range invented by the planner.
    if p.start and (not prior or (p.start, p.end_exclusive) != (prior.start, prior.end_exclusive)):
        calendar_cues = {
            "today",
            "yesterday",
            "tomorrow",
            "ytd",
            "mtd",
            "qtd",
            "current",
            "previous",
            "recent",
            "last",
            "this",
            "prior",
            "next",
            "latest",
            "to",
            "from",
            "between",
            "since",
            "date",
            "compare",
            "comparison",
            "change",
            "decline",
            "growth",
            *[k.casefold() for k in calendar.month_name],
            *_GRAINS,
            *(k + "s" for k in _GRAINS),
        }
        check(words & calendar_cues or re.search(r"(?<!\d)\d{4}(?!\d)", ctx.question), "date")
    if raw.rank in ("top", "bottom") and (
        not prior or raw.rank != prior.rank or raw.limit != prior.limit
    ):
        check(
            words
            & {
                "first",
                "last",
                "lowest",
                "highest",
                "most",
                "least",
                "best",
                "worst",
                "top",
                "bottom",
                "largest",
                "smallest",
                "leading",
                "rank",
                "ranked",
                "leaders",
                "trailing",
                "greatest",
                "fewest",
                "biggest",
            },
            "grouping",
        )
    if words & {"duplicate", "duplicates", "duplicated"}:
        check(p.calculation == "duplicates", "calculation")
    if words & {"running", "cumulative"}:
        check(p.calculation == "running_total", "calculation")
