"""Match explicit operations with their individual, authorized analytical subjects.

This is independent evidence, not a text-to-query path. Only the planner can propose
a measure. A matching verb somewhere else in the question is insufficient.
"""

import re

from apps.interactive.constraints import find_fields, names_for
from apps.interactive.language import cues
from apps.interactive.query import check
from apps.interactive.wire import Column, Metric, Table

_TERMS = {
    "sum": "sum|summed|total|totals|combined",
    "avg": "average|avg|mean",
    "min": "min|minimum",
    "max": "max|maximum",
    "stddev": "stddev|standard deviation",
    "median": "median",
    "count_distinct": "(?:count|number|how many)(?: of)? (?:the )?(?:distinct|different|unique)|(?:distinct|unique) count",
    "count": "count|counts|number of|how many",
}
_ACTION = re.compile(r"\b(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _TERMS.items()) + r")\b")
_GLUE = re.compile(r"(?:\s|[-(),:]|\b(?:of|the|all|a|an|for|ka|ki|ke)\b|का|की|के)*")
_LIST = re.compile(r"\s*(?:,|and|, and|&|plus|as well as)\s*(?:the\s+)?")
_POST = re.compile(r"^\s+(?:(?:का|की|के|ka|ki|ke)\s+)?")
_COUNT_NOUN = re.compile(r"\b(?:of\s+)?(?:the\s+)?number of\s*(?:the\s+)?$")


def evidence(text, start, end, keys, refs):
    """Collect operators next to this actual label, including a shared operand."""
    prefix = text[:start]
    operations = []
    verbs = list(_ACTION.finditer(prefix))
    at = len(prefix)
    for hit in reversed(verbs):
        gap = prefix[hit.end() : at]
        if operations:
            if operations == ["count"] and _COUNT_NOUN.search(prefix) and _GLUE.fullmatch(gap):
                if hit.group() != "total" or any(
                    isinstance(refs[k], Column) and "sum" in refs[k].aggregates for k in keys
                ):
                    operations.clear()
                else:
                    break
            elif not _LIST.fullmatch(gap):
                break
        elif not _GLUE.fullmatch(gap):
            break
        # "Percent of total" is a calculation, not evidence for a sum.
        if hit.group() == "total" and re.search(
            r"\b(?:percent|percentage|share) of (?:the )?$", prefix[: hit.start()]
        ):
            break
        operations.append(hit.lastgroup)
        at = hit.start()
    if not operations and (post := _POST.match(text[end:])):
        hit = _ACTION.match(text, end + post.end())
        if hit and re.match(
            r"\s*(?:$|[,.?!;)]|\b(?:and|by|per|from|for|in|each|over|chahiye|dikhao)\b|दिखाओ)",
            text[hit.end() :],
        ):
            operations.append(hit.lastgroup)
    return operations


def measure_names(ctx, fragment, source):
    names = names_for(ctx, fragment, {source})
    for m in ctx.metrics:
        if m.table == source:
            for word in (m.name, *fragment.metrics[m.id].get("aliases", [])):
                names[cues(word)].add(m.id)
    table = ctx.refs()[source].name.rsplit(".", 1)[-1]
    for word in (table, "row", "record", "entry"):
        names[cues(word)].add(source)
    return names


def normalized_measures(ctx, fragment, p):
    refs = ctx.refs()
    obligations = []
    for m in p.measures:
        ref = refs[m.ref]
        if isinstance(ref, Metric):
            definition = fragment.metrics[m.ref]
            obligations.append((m.ref, definition["operation"]))
        else:
            obligations.append((m.ref, m.aggregate))
    return obligations


def verify_measures(ctx, fragment, p, raw, text):
    refs = ctx.refs()
    actual = normalized_measures(ctx, fragment, p)
    previous = ctx.state if raw.follow_up else None
    fields = find_fields(text, measure_names(ctx, fragment, p.source))
    required = set()
    known_metrics = set()
    prior_end = 0
    last = []
    for start, end, keys in fields:
        metric_keys = {k for k in keys if isinstance(refs[k], Metric)}
        if metric_keys:
            # A certified name or approved synonym is a stronger declaration
            # than a coincidental word in the description of an input column.
            check(len(metric_keys) == len(keys) == 1, "metric_ambiguous")
            key = next(iter(metric_keys))
            known_metrics.add(key)
            required.add((key, fragment.metrics[key]["operation"]))
        actions = evidence(text, start, end, keys, refs)
        if (
            not actions
            and last
            and _LIST.fullmatch(text[prior_end:start])
            and not re.match(
                r"\s*(?:[<>=!]|\b(?:is|equals|below|under|above|over|between|from|in|with)\b)",
                text[end:],
            )
        ):
            actions = last
        prior_end = end
        last = actions
        for action in actions:
            choices = set()
            for key in keys:
                obj = refs[key]
                if isinstance(obj, Table):
                    if action == "count":
                        choices.add((key, action))
                elif isinstance(obj, Column):
                    if action in obj.aggregates:
                        choices.add((key, action))
                elif fragment.metrics[key]["operation"] == action:
                    choices.add((key, action))
            check(len(choices) == 1, "metric_operator")
            required.update(choices)
    for m in p.measures:
        if (
            m.ref not in fragment.metrics
            or m.ref in known_metrics
            or previous
            and m in previous.measures
        ):
            continue
        # Direct aggregation may use a certified equivalent only if it cannot add
        # hidden conditions, combine fields or change the named measure.
        d = fragment.metrics[m.ref]
        inputs = {c.id for c in ctx.columns if c.table == p.source and c.name == d["field"]}
        if not any(d.get(key) for key in ("where", "exclude", "subtract")) and len(inputs) == 1:
            bound = (next(iter(inputs)), d["operation"])
            if bound in required:
                required.remove(bound)
                required.add((m.ref, d["operation"]))
                continue
        check(False, "metric_certified")
    if required:
        check(required <= set(actual), "metric_missing")
        # A model may not append an unrelated calculation to a fully bound list.
        if not previous or raw.measures:
            inherited = set(normalized_measures(ctx, fragment, previous)) if previous else set()
            check(set(actual) <= required | inherited, "metric_extra")
    elif len(actual) > 1:
        # Without an independently bound list, a grouping label can accidentally
        # become a second aggregate. Only an unchanged saved list may carry over.
        check(previous and p.measures == previous.measures, "metric_extra")
    return bool(required)
