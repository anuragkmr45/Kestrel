"""Validate short analytical changes against the single accepted, re-bound checkpoint.

The planner still supplies every new field, value, operation and date. This layer can
only carry forward verified slots, or ask for clarification when a slot disagrees.
"""

import re
from itertools import pairwise

from apps.interactive.constraints import (
    SELECTION,
    SELECTION_GLUE,
    additive_grouping,
    find_fields,
    names_for,
    operator,
    retained_selection,
    selection_words,
)
from apps.interactive.entities import projected_matches
from apps.interactive.language import cues, literal, word_tokens
from apps.interactive.period_check import calendar_mentions, period_offset
from apps.interactive.query import check
from apps.interactive.ranking import direction, requested_limit
from apps.interactive.wire import Column, Filter, Proposal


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
    "averaged": "avg",
    "max": "max",
    "maximum": "max",
    "min": "min",
    "minimum": "min",
    "total": "sum",
    "sum": "sum",
    "summed": "sum",
    "median": "median",
    "count": "count",
}
_GLUE = _terms(
    "and or the a an for of at by in to as from those them that this these it now back "
    "then same with what about how use make do again apply please only just also instead "
    "replace change switch move set analysis results result data numbers figures "
    "reporting show give display down is were was me keep prior last previous current "
    "next all available across over during between through range against ki ka ke ko liye se "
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
    words = set(word_tokens(text))
    if {"summed", "up"} <= words:
        words.remove("up")
    requested = {_AGGREGATIONS[word] for word in words if word in _AGGREGATIONS}
    if len(requested) == 1 and words <= _GLUE | set(_AGGREGATIONS):
        return next(iter(requested))
    return None


def bound_aggregate(text, ctx, fragment, prior, added=()):
    """Recognize an operation in a compound edit after masking only bound operands.

    A member predicate and an operation can be stated in separate clauses. The
    operation parser remains strict: authorized member labels and the one prior
    measure may be removed, while any other field or business word still makes
    the operation ambiguous.
    """
    if not prior or len(prior.measures) != 1:
        return None
    refs = ctx.refs()
    measure = refs[prior.measures[0].ref]
    if not isinstance(measure, Column):
        return None
    text = cues(text)
    spans = []
    for item in added:
        if not item.value:
            return None
        value = refs[item.value]
        matches = list(projected_matches(text, value.label, ctx, fragment, item.column))
        for alias in fragment.mentions.get(item.value, ()):
            matches.extend(projected_matches(text, alias, ctx, fragment, item.column))
        unique = {(m.start(), m.end()) for m in matches}
        if len(unique) != 1:
            return None
        spans.extend(unique)
    names = names_for(ctx, fragment, {t.id for t in ctx.tables})
    fields = find_fields(text, names)
    for start, end, keys in fields:
        if keys != {measure.id}:
            return None
        spans.append((start, end))
    # Reject overlapping labels rather than risk making a business term vanish.
    spans = sorted(set(spans))
    if any(left[1] > right[0] for left, right in pairwise(spans)):
        return None
    masked = list(text)
    for start, end in spans:
        masked[start:end] = " " * (end - start)
    return direct_aggregate("".join(masked))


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


def operand_slot(ctx, fragment):
    """Identify a short change using a single authorized value, independently of the model.

    Do not infer a predicate from a pronoun, an arbitrary noun or a partial list.
    The original wording must select a value. The proposal must supply the same
    field, polarity and value before the other accepted slots can carry over.
    """
    prior = ctx.state
    if not prior or not fragment.saved:
        return None
    text = retained_selection(cues(ctx.question), ctx, fragment)
    refs = ctx.refs()
    active = {prior.source}
    for link in prior.links:
        active.update((refs[refs[link].left].table, refs[refs[link].right].table))
    hits = {}
    for value in ctx.values:
        if refs[value.column].table not in active or refs[value.column].type != "text":
            continue
        # An earlier filter in the same projection is not evidence of a new edit.
        for label in (value.label, *fragment.mentions.get(value.id, ())):
            if not label.strip():
                continue
            for match in projected_matches(text, label, ctx, fragment, value.column):
                hits.setdefault(match.span(), set()).add(value.id)
    if len(hits) != 1:
        return None
    (left, right), matches = next(iter(hits.items()))
    rest = list(text)
    rest[left:right] = " " * (right - left)
    labels = find_fields("".join(rest), names_for(ctx, fragment, active))
    measure_field = prior.measures[0].ref if len(prior.measures) == 1 else None
    measure_mentioned = False
    for a, b, keys in labels:
        if not any(refs[v].column in keys for v in matches):
            if keys != {measure_field}:
                return None
            measure_mentioned = True
        rest[a:b] = " " * (b - a)
    wording = "".join(rest)
    words = selection_words(wording, ctx, fragment)
    allowed_compound = (
        set(_AGGREGATIONS) | {"apply", "aggregation", "operation", "set", "to"}
        if measure_mentioned
        else set()
    )
    if words - SELECTION - SELECTION_GLUE - allowed_compound or re.search(
        r"""[^\w\u0900-\u097f\s"'“”‘’,.?!।=<>≠]""", wording
    ):
        return None
    value_labels = [ids for _, _, ids in labels if ids != {measure_field}]
    if value_labels:
        matches = {v for v in matches if all(refs[v].column in ids for ids in value_labels)}
    check(len(matches) == 1 and not fragment.ambiguous, "ambiguous")
    key = next(iter(matches))
    col = refs[key].column
    # A leading conjunction continues the conversation. A conjunction
    # following the operand can announce a second, missing value.
    how = operator(text[:left], text[right:])
    compound_aggregate = bound_aggregate(
        text,
        ctx,
        fragment,
        prior,
        (Filter(column=col, op=how, value=key),),
    )
    if measure_mentioned and not compound_aggregate:
        return None
    check(
        "or" not in words
        and (not re.search(r"\band\b", text[right:]) or compound_aggregate)
        and not re.search(r"\bnot\s+(?:only|just|exclude|remove|omit|except|without)\b", wording)
        and not (how == "ne" and words & {"only", "just", "keep", "include"}),
        "operand_conflict",
    )
    return col, how, key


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
    added = set(p.filters) - previous_filters
    if added and retained_selection(text, ctx, fragment) != text:
        # filter_change validates the complete preservation clause and
        # requires the independently bound operand before carrying it over.
        return p

    dates = list(calendar_mentions(text))
    rest = list(text)
    shift = period_offset(text)
    if shift:
        a, b, _, _ = shift
        rest[a:b] = " " * (b - a)
    for match in dates:
        rest[match.start() : match.end()] = " " * (match.end() - match.start())
    # A short edit can name both a grouping or period and a new selection.
    # Mask only the explicitly projected labels to classify the other edit.
    # The unmodified question must still prove every predicate and dimension.
    refs = ctx.refs()
    for f in added:
        if not f.value or refs[f.column].type != "text":
            return p
        hits = [
            match
            for label in (refs[f.value].label, *fragment.mentions.get(f.value, ()))
            if label.strip()
            for match in projected_matches(text, label, ctx, fragment, f.column)
        ]
        if not hits:
            return p
        for hit in hits:
            rest[hit.start() : hit.end()] = " " * (hit.end() - hit.start())
    targets, remaining = group_slots("".join(rest), ctx, fragment)
    for f in prior.filters:
        if f.value:
            remaining = re.sub(literal(cues(ctx.refs()[f.value].label)), " ", remaining)
    words = selection_words(remaining, ctx, fragment)
    period = bool(shift or dates or _RELATIVE.search(text) or words & _PERIOD or all_periods(ctx))
    compare = bool(words & _COMPARISON)
    extend = "add" in words and bool(words & {"keep", "retain", "preserve"})
    grouping = bool(targets and (words & _GROUP or extend))
    slot = operand_slot(ctx, fragment) if added else None
    bound_member_edit = slot and len(added) == 1 and any(
        (f.column, f.op, f.value) == slot for f in added
    )
    op = (
        bound_aggregate(text, ctx, fragment, prior, added)
        if bound_member_edit
        else direct_aggregate(text)
    )
    if added and not (grouping or period or compare or op):
        return p
    ranking = any(direction(text))
    if not (period or grouping or compare or ranking or op):
        return p
    allowed = _GLUE | _GROUP | _PERIOD | _COMPARISON | {"years", "periods", "time"}
    if added:
        allowed |= SELECTION | SELECTION_GLUE
    if grouping:
        allowed |= {"too", "well", "retain", "preserve", "as", "answers", "add"}
    if shift:
        allowed |= {"go", "window", "shift", "slide", "advance", "push", "roll", "interval", "timeframe"}
        check(not (words - allowed or words & {"or", "not"} or targets), "date")
    if ranking:
        # Numeric cardinality is verified again against the resolved rank.
        if requested_limit(text) is not None:
            remaining = re.sub(r"\b(?:top|bottom|which|first)\s+[\w\u0900-\u097f]+\b", " ", remaining)
        words = set(word_tokens(remaining))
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
    if added:
        check(p.edit in {"add", "replace"}, "filter")
    else:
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
        drill = additive_grouping(text)
        if drill:
            wanted.update(prior.dimensions)
        proposed = set(p.dimensions)
        if p.calculation == "drill":
            check(drill, "grouping")
            proposed.update(prior.dimensions)
        if added:
            # A named filter column may also be groupable. group_evidence
            # verifies the exact group list against the original clauses.
            check(proposed and proposed <= wanted, "grouping")
        else:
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
