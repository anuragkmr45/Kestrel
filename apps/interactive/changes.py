"""Validate short analytical changes against the single accepted, re-bound checkpoint.

The planner still supplies every new field, value, operation and date. This layer can
only carry forward verified slots, or ask for clarification when a slot disagrees.
"""

import re

from apps.interactive.constraints import find_fields, names_for
from apps.interactive.language import cues, literal
from apps.interactive.period_check import calendar_mentions, period_offset
from apps.interactive.query import check
from apps.interactive.ranking import direction, requested_limit
from apps.interactive.wire import Proposal


def _terms(words):
    return frozenset(words.split())


_PERIOD = _terms("year month quarter week day yesterday tomorrow today ytd mtd qtd dates period")
_COMPARISON = _terms("compare comparison vs versus compared comparing difference percentage percent")
_GROUP = _terms(
    "group grouping groups grouped regroup breakdown break split per each every by wise drill"
)
_AGGREGATIONS = {
    "mean": "avg",
    "avg": "avg",
    "average": "avg",
    "max": "max",
    "maximum": "max",
    "min": "min",
    "minimum": "min",
    "total": "sum",
    "sum": "sum",
    "median": "median",
    "count": "count",
}
_GLUE = _terms(
    "and or the a an for of at by in to as from those them that this these it now back "
    "then same with what about how use make do again apply please only just also instead "
    "replace change switch move set analysis results result data numbers figures "
    "reporting show give display down is were was me keep prior last previous current "
    "next all available across over during between through range against ki ka ke ko liye "
    "dikhao batao karo ab aur हमारे का के की को लिए और दिखाओ बताओ अब करो से तक"
)
_RELATIVE = re.compile(
    r"\b(?:previous|last|prior|current|this|next)\s+(?:year|month|quarter|week|day)\b"
)
_RESET = re.compile(
    r"\b(?:all (?:available )?(?:years|dates|periods|time)|any (?:year|date)|no date (?:filter|restriction))\b"
)


def all_periods(ctx):
    return bool(_RESET.search(cues(ctx.question)))


def direct_aggregate(text):
    """A reference-free aggregate edit has only one legal operand, the previous one."""
    words = set(re.findall(r"[\w\u0900-\u097f]+", text))
    requested = {_AGGREGATIONS[word] for word in words if word in _AGGREGATIONS}
    if len(requested) == 1 and words <= _GLUE | set(_AGGREGATIONS):
        return next(iter(requested))
    return None


def group_slots(text, ctx, fragment):
    # An unrelated projected table with a homonymous field is not a second
    # interpretation of an edit to the current source.
    reachable = {ctx.state.source}
    refs = ctx.refs()
    for _ in range(len(ctx.tables) - 1):
        for edge in ctx.links:
            left, right = refs[edge.left].table, refs[edge.right].table
            if left in reachable:
                reachable.add(right)
            if edge.kind == "one_one" and right in reachable:
                reachable.add(left)
    names = names_for(ctx, fragment, reachable)
    tokens = find_fields(text, names)
    selected = []
    chars = list(text)
    for a, b, keys in tokens:
        group = keys & ctx.role("group")
        if not group:
            continue
        selected.append(group)
        chars[a:b] = " " * (b - a)
    return selected, "".join(chars)


def checkpoint_change(p, ctx, fragment):
    prior = ctx.state
    if not (prior and fragment.saved) or p.intent != "query" or p.edit in ("clear", "exclude_first"):
        return p
    text = cues(ctx.question)
    if re.search(r"\b(?:new|start over|reset|separate)\b", text):
        return p
    # A value-bearing change needs independent predicate verification. Exact echoes
    # of earlier filters are allowed, but a shortened echo is not a replacement.
    previous_filters = set(prior.filters)
    if set(p.filters) - previous_filters:
        return p

    dates = list(calendar_mentions(text))
    rest = list(text)
    shift = period_offset(text)
    if shift:
        a, b, _, _ = shift
        rest[a:b] = " " * (b - a)
    for match in dates:
        rest[match.start() : match.end()] = " " * (match.end() - match.start())
    targets, remaining = group_slots("".join(rest), ctx, fragment)
    for f in prior.filters:
        if f.value:
            remaining = re.sub(literal(cues(ctx.refs()[f.value].label)), " ", remaining)
    words = set(re.findall(r"[\w\u0900-\u097f]+", remaining))
    period = bool(shift or dates or _RELATIVE.search(text) or words & _PERIOD or all_periods(ctx))
    compare = bool(words & _COMPARISON)
    grouping = bool(targets and words & _GROUP)
    ranking = any(direction(text))
    op = direct_aggregate(text)
    if not (period or grouping or compare or ranking or op):
        return p
    allowed = _GLUE | _GROUP | _PERIOD | _COMPARISON | {"years", "periods", "time"}
    if shift:
        allowed |= {"go", "window", "shift", "slide", "advance", "push", "roll", "interval", "timeframe"}
        check(not (words - allowed or words & {"or", "not"} or targets), "date")
    if ranking:
        # Numeric cardinality is verified again against the resolved rank.
        if requested_limit(text) is not None:
            remaining = re.sub(r"\b(?:top|bottom|which|first)\s+[\w\u0900-\u097f]+\b", " ", remaining)
        words = set(re.findall(r"[\w\u0900-\u097f]+", remaining))
        allowed = allowed | {
            "top",
            "bottom",
            "first",
            "last",
            "highest",
            "lowest",
            "only",
            "which",
            "largest",
            "smallest",
            "best",
            "worst",
        }
    if not op and (words - allowed or targets and not grouping and not ranking):
        return p
    check(not p.source or p.source == prior.source, "scope")
    check(not fragment.ambiguous, "ambiguous")
    check(not words & {"or", "not"}, "ambiguous")
    check(p.edit == "inherit" or set(p.filters) == previous_filters, "filter")
    patch = {"follow_up": True}
    if op:
        check(
            len(prior.measures) == len(p.measures) == 1
            and prior.measures[0].ref == p.measures[0].ref
            and p.measures[0].aggregate == op,
            "metric",
        )
    else:
        check(not p.measures or p.measures == prior.measures, "metric")
    check(p.calculation in ("none", prior.calculation, "drill" if grouping else "none"), "calculation")
    if grouping:
        check(all(len(group) == 1 for group in targets), "ambiguous")
        wanted = set.union(*targets)
        if "instead" in words and re.search(r"\binstead of\b", text):
            old = group_slots(text.split("instead of", 1)[1], ctx, fragment)[0]
            check(old and set.union(*old) <= set(prior.dimensions), "grouping")
            wanted -= set.union(*old)
        drill = bool(words & {"drill", "also"})
        if drill:
            wanted.update(prior.dimensions)
        proposed = set(p.dimensions)
        if p.calculation == "drill":
            check(drill, "grouping")
            proposed.update(prior.dimensions)
        check(wanted == proposed and wanted, "grouping")
    else:
        check(not p.dimensions or p.dimensions == prior.dimensions, "grouping")
        check(not p.links or p.links == prior.links, "scope")
    if p.calculation == "none" and prior.calculation != "drill":
        patch["calculation"] = prior.calculation
    check(p.grain in ("none", prior.grain), "date")
    if not grouping:
        patch["grain"] = prior.grain
    check(not p.date or not prior.date or p.date == prior.date, "date")
    if not period and not compare:
        check(not p.start or (p.start, p.end_exclusive) == (prior.start, prior.end_exclusive), "date")
    if not compare and not all_periods(ctx):
        check(p.comparison in ("none", prior.comparison), "date")
        patch["comparison"] = prior.comparison
    if not ranking:
        check(p.rank in ("none", "same") or (p.rank, p.limit) == (prior.rank, prior.limit), "grouping")
        check(p.order in ("auto", prior.order), "grouping")
        if p.rank == "none" and (not grouping or prior.dimensions == p.dimensions):
            patch.update(rank=prior.rank, limit=prior.limit, order=prior.order)
    return Proposal.model_validate({**p.model_dump(), **patch}).scoped(ctx)
