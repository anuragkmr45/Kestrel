"""Independent ambiguity checks for explicit evidence. Never infer a query from wording.

Missing cues may lead to clarification, never a new predicate, a substituted aggregate or a
different period. Only use these language cues in their configured locale. Identifier checks,
permissions, units, ranking caps and type checks apply to all languages in the core validator.
"""

import calendar
import re
from datetime import date, timedelta

from apps.interactive.catalogue import terms
from apps.interactive.query import calendar_shift, check
from apps.interactive.wire import Column, Metric, Table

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
    text = ctx.question.casefold()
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
    if ctx.locale.lower().split("-")[0] != "en":
        return
    words = set(terms(ctx.question))
    refs = ctx.refs()
    previous = ctx.state if raw.follow_up else None
    old_filters = set(previous.filters) if previous else set()
    new_nulls = [f for f in p.filters if f.op in ("is_null", "not_null") and f not in old_filters]
    if new_nulls or p.calculation == "nulls":
        check(words & (_MISSING | {"present", "nonnull", "populated"}), "filter")
    missing = words & _MISSING
    if missing:
        wants_present = bool(
            words & {"exclude", "omit", "without", "non", "ignore", "skip", "excluding", "not"}
        )
        null_op = "not_null" if wants_present else "is_null"
        check(
            any(f.op == null_op for f in p.filters) or (not wants_present and p.calculation == "nulls"),
            "filter",
        )
    wants_count = bool(words & {"count", "counts", "many", "number"})
    if missing and wants_count:
        check(len(p.measures) == 1 and p.measures[0].aggregate == "count", "metric")
        item = refs[p.measures[0].ref]
        check(
            isinstance(item, Table)
            or (p.calculation == "nulls" and isinstance(item, Column) and not new_nulls),
            "metric",
        )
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
    if "count" in words and not ops and not missing and not words & {"duplicate", "duplicates"}:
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
        check(words & {"clear", "remove", "reset", "drop", "undo", "all", "everything", "any"}, "filter")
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
    for f in p.filters:
        if not f.value or f in old_filters or raw.edit == "exclude_first":
            continue
        label = refs[f.value].label.casefold()
        check(re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", ctx.question.casefold()), "filter")
        if len(p.filters) == 1 and words & {
            "except",
            "exclude",
            "excluding",
            "omit",
            "skip",
            "without",
            "remove",
            "leave",
        }:
            check(f.op == "ne", "filter")
    for side, count in re.findall(r"\b(top|bottom)\s+(\d{1,4})\b", ctx.question.lower()):
        check(p.rank == side and p.limit == int(count), "grouping")
    time_evidence(ctx, p, raw, words)
    check_changes(ctx, fragment, p, raw, words)


def check_changes(ctx, fragment, p, raw, words):
    """Compare concrete requested fields with the proposed grouping and current checkpoint."""
    refs = ctx.refs()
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
    if words & {"by", "each", "per", "breakdown", "group", "grouped", "across"}:
        scope = {
            p.source,
            *[refs[refs[key].right].table for key in p.links],
            *[refs[refs[key].left].table for key in p.links],
        }
        names = {}
        for key in ctx.role("group"):
            if refs[key].table not in scope:
                continue
            for name in (refs[key].name, *fragment.columns[key]["rules"].get("aliases", [])):
                name = " ".join(name.lower().replace("_", " ").split())
                names.setdefault(name, set()).add(key)
        text = " ".join(ctx.question.lower().replace("_", " ").split())
        for name, candidates in names.items():
            if not name or len(candidates) > 1:
                continue
            if re.search(
                r"\b(?:per|each|every|by|across)\s+(?:the\s+)?" + re.escape(name) + r"s?\b", text
            ):
                key = next(iter(candidates))
                check(key in p.dimensions or (key == p.date and p.grain != "none"), "grouping")
