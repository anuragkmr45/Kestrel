"""Independent ambiguity checks for explicit evidence. Never infer a query from wording.

Missing cues may lead to clarification, never a new predicate, a substituted aggregate or a
different period. Compare supported language cues against a common representation. Identifier checks,
permissions, units, ranking caps and type checks apply to all languages in the core validator.
"""

import re
from datetime import date, timedelta

from apps.interactive.constraints import find_fields, names_for, verify_predicates
from apps.interactive.entities import mask_literal_operators
from apps.interactive.language import cues, word_tokens
from apps.interactive.measure_check import verify_measures
from apps.interactive.period_check import exact, explicit_dates, period_offset, verify_offset
from apps.interactive.query import calendar_shift, check, periods
from apps.interactive.ranking import verify_ranking
from apps.interactive.wire import Metric

_AGGREGATION = {
    "avg": {"mean", "avg", "average", "averaged"},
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


def verify_date_field(ctx, fragment, p, raw):
    if not p.start and p.grain == "none":
        return
    date_fields = {c.id for c in ctx.columns if c.table == p.source and "date" in c.roles}
    # Publication order is not a business rule for choosing between two dates.
    direct = find_fields(cues(ctx.question), names_for(ctx, fragment, {p.source}))
    named = {k for _, _, ids in direct for k in ids & date_fields}
    defaults = {ctx.refs()[m.ref].date for m in p.measures if isinstance(ctx.refs()[m.ref], Metric)}
    inherited = {ctx.state.date} if raw.follow_up and ctx.state.date else set()
    allowed = named or defaults or inherited or date_fields
    check(allowed == {p.date} and p.date in date_fields, "date")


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
    dated = explicit_dates(p, text, today)
    relative = re.findall(
        r"\b(last|prior|previous|this|current|next)\s+(year|month|week|quarter|day)\b", text
    )
    compare = bool(
        words
        & {
            "compare",
            "compared",
            "comparing",
            "versus",
            "vs",
            "comparison",
            "growth",
            "decline",
            "increase",
            "decrease",
            "difference",
            "yoy",
            "qoq",
            "mom",
        }
    )
    compare |= bool(
        re.search(
            r"\b(?:percentage|percent|annual|yearly|monthly|quarterly|annualized|how (?:did|has).{1,50})\s+change\b",
            text,
        )
    )
    # Short rolling ranges and calendar ranges are not interchangeable.
    rolling = re.search(r"\b(last|previous|past|next)\s+(\d+)\s+(day|week|month|quarter|year)s?\b", text)
    shift = period_offset(text)
    if shift:
        check(not dated and not relative and not rolling and not compare, "date")
        verify_offset(p, previous, shift)
        dated = True
    if rolling:
        direction, length, unit = rolling.groups()
        check(not dated and not relative and unit == "day" and 1 <= int(length) <= 366, "date")
        if direction == "next":
            start = today + timedelta(days=1)
            end = start + timedelta(days=int(length))
        else:
            start = today - timedelta(days=int(length) - 1)
            end = today + timedelta(days=1)
        exact(p, start, end)
        dated = True
    if relative:
        check(len(relative) <= 2, "date")
        check(
            not re.search(
                r"\b(?:after|before|until|since|through)\s+(?:the\s+)?(?:last|previous|prior|this|current)\s+",
                text,
            ),
            "date",
        )
        if (
            compare
            and all(which in {"previous", "prior", "last"} for which, _ in relative)
            and (previous and previous.start or dated)
        ):
            # "Compare it with the previous quarter" retains the original time window.
            if not dated:
                check((p.start, p.end_exclusive) == (previous.start, previous.end_exclusive), "date")
            start, end = date.fromisoformat(p.start), date.fromisoformat(p.end_exclusive)
            check(len(relative) == 1, "date")
            unit = relative[0][1]
            months = {"year": 12, "quarter": 3, "month": 1}.get(unit, 0)
            if months:
                expected = (calendar_shift(start, -months), calendar_shift(end, -months))
            else:
                days = timedelta(days=7 if unit == "week" else 1)
                expected = (start - days, end - days)
            check(periods(start, end, p.comparison)[:2] == expected, "date")
        else:
            check(not dated, "date")
            spans = []
            for which, unit in relative:
                start, months = boundaries(today, unit)
                days = timedelta(days=7 if unit == "week" else 1)
                if which not in ("this", "current"):
                    shift = 1 if which == "next" else -1
                    start = calendar_shift(start, shift * months) if months else start + shift * days
                end = calendar_shift(start, months) if months else start + days
                spans.append((start, end))
            exact(p, *max(spans))
            if len(spans) == 2:
                check(
                    compare
                    and len(set(spans)) == 2
                    and periods(*max(spans), p.comparison)[:2] == min(spans),
                    "date",
                )
        dated = True
    if compare and (
        dated
        or words & {"period", "year", "quarter", "yoy", "qoq", "mom"}
        or previous
        and previous.start
    ):
        check(p.comparison != "none", "date")
    if p.comparison != "none" and not (previous and previous.comparison == p.comparison):
        check(compare or "change" in words, "date")
    if not dated and re.search(
        r"\b(?:change|shift|move|replace|switch|update) (?:the )?(?:calendar )?"
        r"(?:year|month|week|quarter|day|period|window|date range)\b",
        text,
    ):
        # An independent selection in the same turn cannot discharge an
        # incomplete date edit. Only a validated full-range reset can omit it.
        from apps.interactive.changes import all_periods

        check(all_periods(ctx), "date")
    if p.start and not dated:
        check(
            previous and (p.start, p.end_exclusive) == (previous.start, previous.end_exclusive), "date"
        )
    if p.date and (not previous or previous.date != p.date):
        check(dated or p.grain != "none", "date")


def previous_reference(text):
    # An independently validated numeric comparator has no historical
    # referent. Other uses, including "those above 5", still need a checkpoint.
    rest = re.sub(r"\babove(?=\s+-?\d+(?:\.\d+)?\b)", " ", text)
    return set(word_tokens(rest)) & {
        "that",
        "those",
        "them",
        "same",
        "there",
        "remaining",
        "instead",
        "earlier",
        "again",
        "above",
        "it",
        "keep",
        "retain",
        "reverse",
        "वही",
        "उसी",
        "उन",
        "wahi",
        "usi",
    }


def verify_intent(ctx, fragment, p, raw):
    verify_predicates(ctx, fragment, p, raw)
    text = mask_literal_operators(cues(ctx.question), ctx, fragment, p.filters)
    words = set(word_tokens(text))
    refs = ctx.refs()
    missing = words & _MISSING
    bound = verify_measures(ctx, fragment, p, raw, text)
    if fragment.interrupted:
        # A fresh proposal still needs a self-contained, authorized subject.
        # Do not trust a missing continuation flag or an inferred count.
        check(not previous_reference(text) and bound and not raw.follow_up, "interrupted")

    wants_count = bool(words & {"count", "counts", "many", "number"})

    if "distinct" in words or "unique" in words:
        check(any(m.aggregate == "count_distinct" for m in p.measures) or not wants_count, "metric")
    ops = {op for op, cues in _AGGREGATION.items() if words & cues}
    if (
        len(ops) == 1
        and not bound
        and not missing
        and (not wants_count or "sum" not in ops or words & {"sum", "summed"})
    ):
        requested = next(iter(ops))
        if p.calculation not in ("running_total", "percent_of_total"):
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
            p.filters == [f for f in ctx.state.filters if removed and f.column not in removed], "filter"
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

    verify_ranking(ctx, p, raw)
    verify_date_field(ctx, fragment, p, raw)
    time_evidence(ctx, p, raw, words)
    check_changes(ctx, fragment, p, raw, words)


def check_changes(ctx, fragment, p, raw, words):
    """Compare concrete requested fields with the proposed grouping and current checkpoint."""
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
        if ctx.state.source == p.source and words & {"now", "regroup"}:
            # A complete restatement with the continuation bit missing may
            # not silently discard a restriction on the same analysis.
            check(set(ctx.state.filters) <= set(p.filters), "operand_conflict")
            check(not ctx.state.start or bool(p.start), "date")

    if words & {"duplicate", "duplicates", "duplicated"}:
        check(p.calculation == "duplicates", "calculation")
    if words & {"running", "cumulative"}:
        check(p.calculation == "running_total", "calculation")
