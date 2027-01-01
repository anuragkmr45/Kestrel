"""Match explicit operations with their individual, authorized analytical subjects.

This is independent evidence, not a text-to-query path. Only the planner can propose
a measure. A matching verb somewhere else in the question is insufficient.
"""

import re

from apps.interactive.changes import bound_aggregate, direct_aggregate
from apps.interactive.constraints import find_fields, names_for
from apps.interactive.language import cues
from apps.interactive.query import check
from apps.interactive.wire import Column, Metric, Table

_TERMS = {
    "sum": "sum|summed|total|totals|combined",
    "avg": "average|averaged|avg|mean",
    "min": "min|minimum",
    "max": "max|maximum",
    "stddev": "stddev|standard deviation",
    "median": "median",
    "count_distinct": r"(?:count|number|how many)(?: of)?(?:\s+|\s*\(\s*)(?:the )?(?:distinct|different|unique)|(?:distinct|unique) count",
    "count": "count|counts|number of|how many",
}
_ACTION = re.compile(r"\b(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _TERMS.items()) + r")\b")
_GLUE = re.compile(
    r"(?:\s|[-(),:]|\b(?:of|the|all|a|an|for|those|these|ka|ki|ke|non[- ]null)\b|का|की|के)*"
)
_LIST = re.compile(r"\s*(?:,\s*and\b|,|and\b|&|plus\b|as well as\b)\s*(?:the\s+)?")
_POST = re.compile(r"^(?:\s+|\s*,\s*)(?:(?:का|की|के|ka|ki|ke)\s+)?")
_COUNT_NOUN = re.compile(r"\b(?:of\s+)?(?:the\s+)?number of\s*(?:the\s+)?$")
_ROWS = re.compile(r"\bcount\s*\(\s*\*\s*\)")
_ALTERNATIVE = re.compile(r"\b(?:either|or)\b(?!\s+(?:equal to|more|less)\b)")
_MISSING_PREFIX = re.compile(r"\b(?:missing|absent|null|unrecorded)\s+$")
_MISSING_SUFFIX = re.compile(
    r"\s+(?:(?:values?|names?|entries)\s+)?(?:(?:that|which)\s+)?(?:(?:is|are)\s+)?(?:missing|absent|nulls?|unrecorded)\b"
)
_NULL_MODIFIER = re.compile(
    r"\s+(?:(?:of|the|all)\s+)*(?:missing|absent|null|unrecorded|present|populated|non[- ]?null)\s+"
)
_NEXT_CLAUSE = re.compile(
    r"(?:for|during|from|in|where|with|except|without|exclude|excluding|omit|keep|"
    r"include|including|filter|before|after|between|until|since|only|by|per|each|"
    r"group|grouped|sort|sorted|rank|ranked|order|ordered|show|display|compare|"
    r"as|using|over|across|then|break|broken down|split|plot|chart|top|bottom)\b"
)


def evidence(text, start, end, keys, refs, accounted):
    """Collect operators next to this actual label, including a shared operand."""
    prefix = text[:start]
    operations = []
    verbs = list(_ACTION.finditer(prefix))
    at = len(prefix)
    for hit in reversed(verbs):
        gap = prefix[hit.end() : at]
        if operations:
            if operations == ["count_distinct"] and hit.group() == "total" and _GLUE.fullmatch(gap):
                accounted.add(hit.start())
                break
            if operations == ["count"] and _COUNT_NOUN.search(prefix) and _GLUE.fullmatch(gap):
                if hit.group() != "total" or any(
                    isinstance(refs[k], Column) and "sum" in refs[k].aggregates for k in keys
                ):
                    operations.clear()
                else:
                    accounted.add(hit.start())
                    break
            elif not _LIST.fullmatch(gap):
                break
        elif not _GLUE.fullmatch(gap) and not (
            hit.lastgroup == "count" and _NULL_MODIFIER.fullmatch(gap)
        ):
            break
        # "Percent of total" is a calculation, not evidence for a sum.
        if hit.group() == "total" and re.search(
            r"\b(?:percent|percentage|share) of (?:the )?$", prefix[: hit.start()]
        ):
            break
        operations.append(hit.lastgroup)
        accounted.add(hit.start())
        at = hit.start()
    if not operations and (post := _POST.match(text[end:])):
        hit = _ACTION.match(text, end + post.end())
        after = text[hit.end() :] if hit else ""
        if hit and hit.group() == "summed" and (particle := re.match(r"\s+up\b", after)):
            after = after[particle.end() :]
        if hit and re.match(
            r"\s*(?:$|[,.?!;)।॥]|\b(?:and|by|per|from|for|in|each|over|chahiye|dikhao|batao)\b|दिखाओ|बताओ)",
            after,
        ):
            op = hit.lastgroup
            if op == "count" and re.search(r"\b(?:unique|different|distinct)\s+$", prefix):
                op = "count_distinct"
            operations.append(op)
            accounted.add(hit.start())
            return operations, True
    return operations, False


def field_operations(text, fields, refs, accounted):
    """Bind an operation after a list to every named field in the list."""
    groups = [evidence(text, a, b, keys, refs, accounted) for a, b, keys in fields]
    for i, (operations, trailing) in enumerate(groups):
        if not trailing:
            continue
        # In "x and y ka yog", y cannot stand in for x. A preceding
        # calculation or a separate clause ends this shared list.
        left = i
        while left and _LIST.fullmatch(text[fields[left - 1][1] : fields[left][0]]):
            if groups[left - 1][0]:
                break
            groups[left - 1] = operations, False
            left -= 1
        prefix = text[: fields[left][0]]
        if connector := re.search(r"(?:\band|\bplus|&)\s+(?:the )?$", prefix):
            head = prefix[: connector.start()].rstrip(" ,")
            named = left > 0 and fields[left - 1][1] == len(head)
            complete = any(
                m.start() in accounted and m.end() == len(head) for m in _ACTION.finditer(head)
            )
            check(named or complete, "metric_missing")
    return [ops for ops, _ in groups]


def check_list(text, end, fields):
    """A coordinated list cannot silently end at its first known subject."""
    connector = _LIST.match(text, end)
    if not connector:
        return
    start = connector.end()
    check(
        any(a == start for a, _, _ in fields)
        or _ACTION.match(text, start)
        or _NEXT_CLAUSE.match(text, start),
        "metric_missing",
    )


def check_operations(text, fields, accounted, actual, previous, p, *, bound_edit=None):
    """Every explicit aggregate must bind to its own subject or a validated edit."""
    for verb in _ACTION.finditer(text):
        if verb.start() in accounted or any(a <= verb.start() < b for a, b, _ in fields):
            continue
        if p.calculation in ("running_total", "percent_of_total") and verb.group() == "total":
            continue
        if (
            previous
            and len(previous.measures) == 1
            and previous.measures[0].ref == p.measures[0].ref
            and len(p.measures) == 1
            and (bound_edit or direct_aggregate(text)) == verb.lastgroup == p.measures[0].aggregate
        ):
            continue
        # "Those totals" can refer back to a saved list of sums. An arbitrary
        # noun between an operation and a column may name a different metric.
        # A word in a description or a later filter cannot supply that subject.
        check(
            previous
            and p.measures == previous.measures
            and all(op == "sum" for _, op in actual)
            and verb.group() == "totals"
            and re.search(r"\b(?:those|these|same)\s+$", text[: verb.start()]),
            "metric_subject",
        )


def measure_names(ctx, fragment, source):
    names = names_for(ctx, fragment, {source})
    for m in ctx.metrics:
        if m.table == source:
            for word in (
                m.name,
                ctx.refs()[source].name + "." + m.name,
                *fragment.metrics[m.id].get("aliases", []),
            ):
                names[cues(word)].add(m.id)
    table = ctx.refs()[source].name.rsplit(".", 1)[-1]
    for word in (ctx.refs()[source].name, table, "row", "record", "entry"):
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
    check(not _ALTERNATIVE.search(text), "metric_ambiguous")
    accounted = set()
    for row in _ROWS.finditer(text):
        check_list(text, row.end(), fields)
        accounted.add(row.start())
    required = {(p.source, "count")} if accounted else set()
    known_metrics = set()
    prior_end = 0
    last = []
    operations = field_operations(text, fields, refs, accounted)
    for (start, end, keys), actions in zip(fields, operations, strict=True):
        if last and text[prior_end:start].isspace():
            # Adjacent arithmetic labels might name a longer unknown measure.
            # Exact registered phrases were already matched as a single span.
            check(
                not any(
                    isinstance(refs[k], Column) and set(last) & set(refs[k].aggregates) for k in keys
                )
                or any(f.column in keys for f in p.filters),
                "metric_ambiguous",
            )
        metric_keys = {k for k in keys if isinstance(refs[k], Metric)}
        if metric_keys:
            # A certified name or approved synonym is a stronger declaration
            # than a coincidental word in the description of an input column.
            check(len(metric_keys) == len(keys) == 1, "metric_ambiguous")
            key = next(iter(metric_keys))
            known_metrics.add(key)
            required.add((key, fragment.metrics[key]["operation"]))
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
        if actions or metric_keys:
            # A closing parenthesis or a generic field suffix is not a new
            # subject. Still check any list which continues after it.
            suffix = re.match(r"(?:\s+(?:names?|values?))?\s*\)?", text[end:])
            check_list(text, end + suffix.end(), fields)
        if actions and re.match(r"\s+(?:ids?|keys?|identifiers?|records?|codes?)\b", text[end:]):
            # A label is not evidence that it uniquely identifies an entity.
            # An actual declared compound identifier is matched as one field.
            check(not any(isinstance(refs[k], Column) for k in keys), "metric_subject")
        for action in actions:
            choices = set()
            for key in keys:
                obj = refs[key]
                if isinstance(obj, Table):
                    if action == "count":
                        choices.add((key, action))
                elif isinstance(obj, Column):
                    if action in obj.aggregates:
                        # Counting missing values means counting matching rows.
                        # COUNT(the_missing_column) would always produce zero.
                        if action.startswith("count") and (
                            any(f.column == key and f.op == "is_null" for f in p.filters)
                            or p.calculation == "nulls"
                        ):
                            check(
                                action == "count"
                                and (
                                    _MISSING_PREFIX.search(text[:start])
                                    or _MISSING_SUFFIX.match(text[end:])
                                ),
                                "metric_subject",
                            )
                            choices.add((key if p.calculation == "nulls" else p.source, "count"))
                        else:
                            choices.add((key, action))
                elif fragment.metrics[key]["operation"] == action:
                    choices.add((key, action))
            check(len(choices) == 1, "metric_operator")
            required.update(choices)
    bound_edit = (
        bound_aggregate(text, ctx, fragment, previous, set(p.filters) - set(previous.filters))
        if previous
        else None
    )
    check_operations(text, fields, accounted, actual, previous, p, bound_edit=bound_edit)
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
            additive = re.search(r"\b(?:also|add|include|alongside|retain|keep)\b", text)
            inherited = (
                set(normalized_measures(ctx, fragment, previous)) if previous and additive else set()
            )
            check(set(actual) <= required | inherited, "metric_extra")
    elif len(actual) > 1:
        # Without an independently bound list, a grouping label can accidentally
        # become a second aggregate. Only an unchanged saved list may carry over.
        check(previous and p.measures == previous.measures, "metric_extra")
    elif isinstance(refs[p.measures[0].ref], Table):
        # A guessed table-wide count is especially misleading when the user
        # named an unavailable entity. Missing-value targets must already
        # have passed the independent column and polarity check.
        missing = any(f.op in {"is_null", "not_null"} for f in p.filters) and re.search(
            r"\b(?:nulls?|missing|absent|present|populated|unrecorded|incomplete|nonnull)\b", text
        )
        prior = previous and p.measures == previous.measures and not _ACTION.search(text)
        check(prior or missing or p.calculation == "duplicates", "metric_subject")
    elif isinstance(refs[p.measures[0].ref], Column):
        # The presence of a numeric field alone is not a definition. Do not
        # let the planner choose between SUM, AVG, MIN and MAX on its own.
        inherited = previous and p.measures == previous.measures
        edit = (
            previous
            and len(previous.measures) == 1
            and previous.measures[0].ref == p.measures[0].ref
            and (bound_edit or direct_aggregate(text)) == p.measures[0].aggregate
        )
        check(inherited or edit or p.calculation in {"nulls", "duplicates"}, "metric_operator")
    return bool(required)
