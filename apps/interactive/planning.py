"""Interpret the measured plan. The model never selects a connection or supplies SQL."""

import re
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext

from apps.interactive.catalogue import browse, permit, references, snapshot
from apps.interactive.changes import (
    all_periods,
    bound_aggregate,
    checkpoint_change,
    operand_slot,
)
from apps.interactive.constraints import clear_scope, predicate_text, verify_currency_request
from apps.interactive.entities import projected_matches, vocabulary
from apps.interactive.inspection import verify_inspection
from apps.interactive.intent import verify_intent
from apps.interactive.language import cues, folded, literal, noun_forms, word_tokens
from apps.interactive.period_check import calendar_mentions
from apps.interactive.query import NUMERIC, Clarify, check, execute
from apps.interactive.ranking import include_ties
from apps.interactive.wire import Column, Filter, Metric, Proposal, Table, Value, ordered_links
from src.kestrel.http.contract import encode

QUESTIONS = {
    "metric": "Which certified metric or explicit operation on a column should I use?",
    "metric_subject": "Which field or certified measure should the calculation use? Choose a name from the catalogue.",
    "metric_ambiguous": "More than one calculation fits that name. Specify the source and measure.",
    "metric_operator": "That operation could not be matched to a single eligible field. Specify the field and aggregation.",
    "metric_certified": "The proposed metric has a different definition. Use its certified name or specify an operation on a column.",
    "metric_missing": "The proposed calculation did not cover every measure you requested. Name each measure and its operation.",
    "metric_extra": "The proposal added a calculation I could not verify. State only the measures you want to see.",
    "filter_missing": "A requested condition is missing or reversed. State which values to include or exclude.",
    "filter_extra": "The proposal added an unrequested filter. Confirm which conditions should apply.",
    "grouping_missing": "The proposal omitted a requested grouping. Name the fields to group by.",
    "grouping_extra": "The proposal introduced an unexpected grouping. Confirm the grouping and filters separately.",
    "operand_missing": "The proposed filter did not match your selection. Specify the field and value to keep or exclude.",
    "operand_conflict": "This edit would also change another condition. Name the field and the exact replacement.",
    "edit_measure": "The proposed change would alter the previous measure. Confirm which calculation to keep.",
    "interrupted": "The last change was not confirmed. Restate the full question with its filters and dates, or choose Branch from here on a verified answer.",
    "date": "Which date field and complete reporting period should I use?",
    "grouping": "Which authorized field should define each group?",
    "filter": "Which field and value should I filter on? You can choose a value from the active analysis.",
    "units": "These units cannot be combined. Select a single currency or group by its currency field.",
    "scope": "Choose the dataset or the authorized relationship you want to analyze.",
    "path": "Which relationship should connect these sources? Choose a linking field from Explore data.",
    "calculation": "Please specify the calculation and its grouping. This combination cannot be verified.",
    "ambiguous": "Which dataset, measure or period did you mean? Your previous analysis is unchanged.",
    "unavailable": "I could not find an authorized definition or a safe way to do that. Explore the catalogue for available fields and metrics.",
}


@dataclass(frozen=True)
class Answer:
    phase: str
    message: str
    result: dict | None = None
    hold_code: str | None = None


def clarification(reason, *, model=False):
    # Classify at the decision point. Never copy an exception message, a
    # measurement or an arbitrary model string into a diagnostic field.
    code = reason if type(reason) is str and reason in QUESTIONS else "ambiguous"
    phase = "unsupported" if code == "unavailable" else "clarify"
    return Answer(
        phase,
        QUESTIONS[code],
        hold_code="model_" + phase if model else code,
    )


def previous(ctx, fragment):
    check(ctx.state and fragment.saved, "scope")
    return ctx.state, fragment.saved


def retain_links(plan, ctx):
    refs = ctx.refs()
    needed = {
        refs[k].table
        for k in (
            plan.dimensions + [f.column for f in plan.filters] + ([plan.date] if plan.date else [])
        )
    }
    keep = []
    for left, target, right in reversed(list(ordered_links(plan.source, plan.links, refs))):
        if target in needed:
            needed.add(refs[left].table)
            link = next(
                e.id for e in ctx.links if e.id in plan.links and {e.left, e.right} == {left, right}
            )
            keep.append(link)
    return keep[::-1]


def exclude(ctx, fragment, prior):
    saved = fragment.saved
    check(
        len(prior.dimensions) == 1
        and prior.grain == "none"
        and prior.rank in ("top", "bottom")
        and saved["rows"]
        and not saved.get("truncated")
        and not (
            saved["state"].get("include_ties")
            and len(saved["rows"]) > 1
            and saved["rows"][0][1] == saved["rows"][1][1]
        ),
        "grouping",
    )
    name = prior.dimensions[0]
    value = saved["rows"][0][0]
    check(value and name in ctx.role("filter"), "filter")
    # Grouped rows contain physical values. Bind their reviewed public names
    # before checkpointing a rank exclusion, even if no label was typed.
    choices = list(vocabulary(fragment.columns[name]["rules"]))
    if choices:
        names = {label for label, param, _ in choices if param == value}
        check(len(names) == 1, "filter")
        label = names.pop()
        check(all(k != label or param == value for k, param, _ in choices), "filter")
    else:
        label = value
    existing = next((x for x in ctx.values if x.column == name and x.label == label), None)
    if not existing:
        check(len(ctx.values) < 20, "filter")
        existing = Value(id=f"v{len(ctx.values) + 1}", column=name, label=label)
        ctx = context_copy(ctx, values=[*ctx.values, existing])
        keys = {**fragment.keys, existing.id: ["v", *fragment.keys[name][1:], label]}
        fragment = replace(fragment, keys=keys, parameters={**fragment.parameters, existing.id: value})
    else:
        check(fragment.parameters.get(existing.id, label) == value, "filter")
    return ctx, fragment, Filter(column=name, op="ne", value=existing.id)


def context_copy(ctx, **changes):
    return type(ctx).model_validate({**ctx.model_dump(), **changes})


def filter_change(p, request, fragment):
    """Bind an independently recognizable predicate edit to the accepted checkpoint.

    The model may restate the complete plan and omit its continuation flag. Require
    affirmative evidence for the edit and reject every other proposed state change.
    The usual predicate, scope, semantic and SQL checks still follow this step.
    """
    prior = request.state
    if p.edit == "clear":
        clear_scope(request, fragment, p)
        return inherit_fields(p, request, fragment)
    slot = operand_slot(request, fragment)
    if slot:
        target = Filter(column=slot[0], op=slot[1], value=slot[2])
        old = set(prior.filters)
        declared = set(p.filters)
        # A fresh broad query must never stand in for a requested filter.
        check(target in declared or target in old and p.edit == "inherit", "operand_missing")
        check(declared <= old | {target}, "operand_conflict")
        same_field = [f for f in old if f.column == target.column]
        if p.edit == "replace":
            check(
                len(same_field) == 1 and target.op == same_field[0].op == "eq",
                "operand_conflict",
            )
        if set(cues(request.question).split()) & {"switch", "change", "replace", "instead"}:
            check(p.edit == "replace" and same_field, "operand_conflict")
        if p.edit == "replace":
            # A partial echo of earlier filters on a different column may
            # not delete the rest of that column's exclusions or bounds.
            echoed = {f.column for f in declared} - {target.column}
            check(all(f in declared for f in old if f.column in echoed), "operand_conflict")
        return inherit_fields(p, request, fragment)
    if not prior or not fragment.saved or p.edit not in ("add", "replace") or not p.filters:
        return p
    text = cues(request.question)
    refs = request.refs()
    # Account for an explicit value using only labels in this authorized projection.
    # A value from history alone is insufficient. Never remove unknown business words.
    mentioned = False
    for f in p.filters:
        if not f.value:
            continue
        names = {refs[f.value].label, *fragment.mentions.get(f.value, ())}
        for word in sorted(names, key=len, reverse=True):
            for match in reversed(list(projected_matches(text, word, request, fragment, f.column))):
                text = text[: match.start()] + " " + text[match.end() :]
                mentioned = True
    if not mentioned:
        return p
    for key in {f.column for f in p.filters}:
        rule = fragment.columns[key]["rules"]
        for label in (refs[key].name, *rule.get("aliases", [])):
            text = re.sub(literal(cues(label)), " ", text)
    words = set(word_tokens(text))
    actions = frozenset(
        [
            "keep",
            "switch",
            "change",
            "replace",
            "only",
            "just",
            "same",
            "those",
            "these",
            "that",
            "them",
            "restrict",
            "filter",
            "limit",
            "exclude",
            "excluding",
            "except",
            "without",
            "omit",
            "skip",
            "instead",
            "narrow",
            "also",
            "add",
            "include",
            "remaining",
        ]
    )
    glue = frozenset(
        [
            "please",
            "show",
            "use",
            "but",
            "and",
            "not",
            "then",
            "now",
            "results",
            "rows",
            "breakdown",
            "view",
            "this",
            "it",
            "as",
            "well",
            "from",
            "with",
            "where",
            "in",
            "the",
            "of",
            "to",
            "for",
            "is",
            "equals",
            "equal",
            "on",
            "above",
            "below",
            "को",
            "ko",
            "तक",
            "रखो",
            "rakho",
            "दिखाओ",
            "dikhao",
        ]
    )

    if not words & actions or words - actions - glue:
        return p
    if words & {"switch", "change", "replace"}:
        check(
            p.edit == "replace" and {f.column for f in p.filters} <= {f.column for f in prior.filters},
            "filter",
        )
    return inherit_fields(p, request, fragment)


def inherit_fields(p, request, fragment):
    prior = request.state
    check(prior and fragment.saved and not fragment.ambiguous, "ambiguous")
    check(not p.source or p.source == prior.source, "scope")
    if p.measures and p.measures != prior.measures:
        added = set(p.filters) - set(prior.filters)
        check(
            len(p.measures) == len(prior.measures) == 1
            and p.measures[0].ref == prior.measures[0].ref
            and bound_aggregate(request.question, request, fragment, prior, added)
            == p.measures[0].aggregate,
            "edit_measure",
        )
    check(not p.dimensions or p.dimensions == prior.dimensions, "grouping")
    check(not p.links or p.links == prior.links, "scope")
    reporting = p.edit == "clear" and any(calendar_mentions(cues(request.question)))
    check(not p.date or p.date == prior.date or reporting and not prior.date, "date")
    check(
        not p.start or reporting or (p.start, p.end_exclusive) == (prior.start, prior.end_exclusive),
        "date",
    )
    check(p.grain in ("none", prior.grain) and p.comparison in ("none", prior.comparison), "date")
    check(p.calculation in ("none", prior.calculation), "calculation")
    check(p.order in ("auto", prior.order), "grouping")
    check(p.rank in ("none", "same") or (p.rank, p.limit) == (prior.rank, prior.limit), "grouping")
    # Inherit non-filter fields only from the same re-bound, authorized checkpoint.
    # Never supply a missing predicate, invent an operation, or change its polarity.
    patch = {
        "follow_up": True,
        "grain": prior.grain,
        "dimensions": prior.dimensions,
        "order": prior.order,
        "calculation": prior.calculation,
        "comparison": prior.comparison,
    }
    if p.rank == "none":
        patch.update(rank=prior.rank, limit=prior.limit)
    return Proposal.model_validate({**p.model_dump(), **patch}).scoped(request)


def validated_plan(proposal, request, fragment):
    checked = checkpoint_change(proposal.scoped(request), request, fragment)
    raw = filter_change(checked, request, fragment)
    ctx, fragment, plan = resolve(raw, request, fragment)
    semantic_check(ctx, fragment, plan, raw)
    return ctx, fragment, plan


def resolve(raw, ctx, fragment):
    p = Proposal.model_validate(raw.model_dump()).scoped(ctx)
    check(p.intent == "query", "scope")
    prior = ctx.state if p.follow_up else None
    if p.follow_up:
        previous(ctx, fragment)
    else:
        check(fragment.matches and fragment.tables[p.source]["id"] in fragment.matches, "scope")
    filters = list(prior.filters) if prior else []
    clear_all = False
    if p.edit == "exclude_first":
        ctx, fragment, f = exclude(ctx, fragment, prior)
        filters.append(f)
    elif p.edit == "clear":
        removed = clear_scope(ctx, fragment, p)
        clear_all = not removed
        filters = [f for f in filters if removed and f.column not in removed]
    elif p.edit in ("add", "replace"):
        if p.edit == "replace":
            # Replacing an attribute never removes a constraint on another attribute.
            changed = {x.column for x in p.filters}
            filters = [f for f in filters if f.column not in changed]
        filters = list(dict.fromkeys(filters + p.filters))
    check(len(filters) <= 6, "filter")
    for col in {f.column for f in filters}:
        eq = {f.value for f in filters if f.column == col and f.op == "eq"}
        ne = {f.value for f in filters if f.column == col and f.op == "ne"}
        check(len(eq) <= 1 and not eq & ne, "filter")
    refs = ctx.refs()
    measures = p.measures or (prior.measures if prior else [])
    dims = p.dimensions or (prior.dimensions if prior and p.grain == "none" else [])
    if p.calculation == "drill":
        check(prior and p.dimensions, "grouping")
        dims = list(dict.fromkeys(prior.dimensions + p.dimensions))
    source = p.source or prior.source
    start, end = p.start, p.end_exclusive
    when, grain = p.date, p.grain
    full_period = all_periods(ctx)
    if full_period:
        check(not start and p.comparison == "none", "date")
    if prior:
        if not start and not full_period:
            start, end = prior.start, prior.end_exclusive
        when = when or prior.date
        if grain == "none" and not p.dimensions:
            grain = prior.grain
    # Never infer a business date from the first timestamp in an unrelated relation.
    if not when and (start or grain != "none"):
        dates = {refs[m.ref].date for m in measures if isinstance(refs[m.ref], Metric)}
        if not dates:
            dates = {k for k in ctx.role("date") if refs[k].table == source}
        check(len(dates) == 1 and all(dates), "date")
        when = next(iter(dates))
    if grain != "none":
        dims = [c for c in dims if c != when]
    elif full_period:
        when = ""
    compare = p.comparison
    if prior and compare == "none" and prior.comparison != "none" and not p.start and not full_period:
        compare = prior.comparison
    check(compare == "none" or start, "date")
    rank, limit = p.rank, p.limit
    if rank == "same":
        check(
            prior
            and prior.rank in ("top", "bottom")
            and len(prior.dimensions) == 1
            and prior.grain == "none"
            and fragment.saved["rows"]
            and not fragment.saved.get("truncated"),
            "grouping",
        )
        # A fixed cohort must preserve membership. Never rerank different data silently.
        key = prior.dimensions[0]
        members = [r[0] for r in fragment.saved["rows"]]
        check(key in ctx.role("filter") and all(m is not None for m in members), "filter")
        cohort = (key, members)
        rank, limit = "none", 0
    else:
        cohort = None
        if prior and not clear_all and (saved_cohort := fragment.saved["state"].get("cohort")):
            name = next((k for k, v in fragment.keys.items() if v == saved_cohort["key"]), None)
            check(name and name in ctx.role("filter"), "filter")
            cohort = (name, saved_cohort["members"])
    if cohort:
        fragment = replace(fragment, cohort=cohort)
    if prior and p.edit == "exclude_first" and rank == "none" and dims == prior.dimensions:
        rank, limit = prior.rank, prior.limit
    links = p.links or (prior.links if prior else [])
    if prior:
        links = list(dict.fromkeys(links + prior.links))
    changes = {
        "source": source,
        "measures": measures,
        "dimensions": dims,
        "date": when,
        "grain": grain,
        "start": start,
        "end_exclusive": end,
        "comparison": compare,
        "rank": rank,
        "limit": limit,
        "filters": filters,
        "links": links,
        "edit": "replace" if filters else "inherit",
        "follow_up": False,
        "reason": "none",
    }
    plan = Proposal.model_validate({**p.model_dump(), **changes}).scoped(ctx, previous=True)
    keep = retain_links(plan, ctx)
    if not prior:
        check(set(keep) == set(plan.links), "scope")
    if cohort:
        check(refs[cohort[0]].table == source or keep, "filter")
    plan = Proposal.model_validate({**plan.model_dump(), "links": keep}).scoped(ctx, previous=True)
    return ctx, replace(fragment, include_ties=include_ties(ctx, fragment, plan, raw)), plan


def verify_paths(ctx, fragment, plan, raw):
    """Unique target keys protect the grain. Parallel foreign keys also need the right meaning."""
    if not plan.links:
        return
    check(not fragment.truncated_links, "path")
    refs = ctx.refs()
    wording = cues(ctx.question)
    for left, target, right in ordered_links(plan.source, plan.links, refs):
        origin = refs[left].table
        candidates = {}
        for edge in ctx.links:
            a, b = edge.left, edge.right
            if refs[a].table == target and edge.kind == "one_one":
                a, b = b, a
            if refs[a].table == origin and refs[b].table == target:
                candidates[(a, b)] = edge.id
        chosen = (left, right)
        check(chosen in candidates, "path")
        if len(candidates) == 1:
            continue
        # A shared key such as the target primary key is not a discriminator.
        labels = {}
        for path in candidates:
            for column in path:
                for label in (refs[column].name, *fragment.columns[column]["rules"].get("aliases", ())):
                    labels.setdefault(cues(label), set()).add(path)
        evidence = [
            paths
            for name, paths in labels.items()
            if len(paths) < len(candidates) and name and re.search(literal(name), wording)
        ]
        if not evidence and raw.follow_up and ctx.state and candidates[chosen] in ctx.state.links:
            continue
        check(evidence and set.intersection(*evidence) == {chosen}, "path")


def semantic_check(ctx, fragment, plan, raw):
    """Reject an omitted concrete constraint or an ungrounded metric, without a question script."""
    refs = ctx.refs()
    verify_paths(ctx, fragment, plan, raw)
    verify_currency_request(ctx, fragment, plan)
    words = set(word_tokens(folded(ctx.question)))
    for item in plan.measures:
        ref = refs[item.ref]
        if isinstance(ref, Table):
            continue
        if raw.follow_up and ctx.state:
            if item in ctx.state.measures:
                continue
            if (
                len(ctx.state.measures) == 1
                and ctx.state.measures[0].ref == item.ref
                and bound_aggregate(
                    ctx.question,
                    ctx,
                    fragment,
                    ctx.state,
                    set(plan.filters) - set(ctx.state.filters),
                )
                == item.aggregate
            ):
                continue
        info = fragment.metrics[ref.id] if isinstance(ref, Metric) else fragment.columns[ref.id]["rules"]
        sources = [ref.name, *info.get("aliases", [])]
        if isinstance(ref, Column):
            sources.append(ref.description)
        else:
            sources.append(info["description"])
        evidence = set(word_tokens(folded(" ".join(sources)))) - {
            "of",
            "to",
            "for",
            "per",
            "in",
            "and",
            "by",
            "the",
            "a",
            "on",
            "with",
            "at",
            "sum",
            "total",
            "avg",
            "average",
            "count",
            "only",
        }
        check(any(form in words for t in evidence for form in noun_forms(t)), "metric_subject")

    used_tables = {plan.source}
    for _, target, _ in ordered_links(plan.source, plan.links, refs):
        used_tables.add(target)
    # Every explicitly named relation must contribute to the verified query. A
    # nearby name, a current selection or an older grant cannot substitute for it.
    used_refs = {
        plan.date,
        *plan.dimensions,
        *(m.ref for m in plan.measures),
        *(f.column for f in plan.filters),
    }
    for label, field in references(ctx.question):
        candidates = [t.id for t in ctx.tables if t.name == label]
        if not candidates:
            candidates = [t.id for t in ctx.tables if t.name.casefold() == label.casefold()]
        check(len(candidates) == 1 and candidates[0] in used_tables, "scope")
        if field:
            visible = [c for c in (*ctx.columns, *ctx.metrics) if c.table == candidates[0]]
            targets = [c.id for c in visible if c.name == field] or [
                c.id for c in visible if c.name.casefold() == field.casefold()
            ]
            check(len(targets) == 1 and targets[0] in used_refs, "scope")
    conditions = predicate_text(ctx, fragment, raw)
    mentioned = {
        v.label.casefold()
        for v in ctx.values
        if refs[v.column].table in used_tables
        and refs[v.column].type == "text"
        and next(projected_matches(conditions, v.label, ctx, fragment, v.column), None)
    }
    accounted = {
        word.casefold()
        for f in plan.filters
        if f.value
        for word in (refs[f.value].label, *fragment.mentions.get(f.value, ()))
    }
    for m in plan.measures:
        if m.ref in fragment.metrics:
            accounted.update(v.casefold() for v in fragment.metrics[m.ref].get("where", {}).values())
    check(mentioned <= accounted, "filter_missing")
    verify_intent(ctx, fragment, plan, raw)


def charts(result, measure=0):
    """Eligible views for a zero-based measure, independent of grouping width."""
    if result.get("kind") != "query" or not result.get("rows"):
        return []
    count = result["dimensions"]
    types = result["types"]
    rows = result["rows"]
    if type(measure) is not int or not 0 <= measure < len(types) - count:
        return []
    index = count + measure
    possible = [] if measure else ["table"]
    if count == 0 and len(rows) == 1 and len(types) == 1 and rows[0][0] is not None:
        possible.append("kpi")
    if not count or types[index] not in NUMERIC or len(rows) > 60:
        return possible
    if not any(row[index] is not None for row in rows):
        return possible
    # Never imply a common numerical axis across different or unknown currencies.
    for key in result.get("currency_groups", []):
        if any(row[key] is None or row[key] != rows[0][key] for row in rows):
            return possible
    possible.append("bar")
    plan = result["plan"]
    series = result.get("aggregates", [])
    if (
        count == 1
        and types[0] in NUMERIC | {"date", "timestamp"}
        and len(rows) > 1
        and (
            plan["rank"] == "none"
            and plan["order"] == "auto"
            and all(row[0] is not None for row in rows)
        )
    ):
        possible.append("line")
        if types[0] in NUMERIC and series == ["count"] and len(types) == 2:
            possible.append("histogram")
    if (
        count == 2
        and 1 < len({r[1] for r in rows}) <= 8
        and series
        and all(op in ("sum", "count") for op in series)
        and len(types) == count + len(series)
        and not result.get("truncated")
        and plan["rank"] == "none"
        and plan["calculation"] in ("none", "drill", "nulls")
    ):
        possible.append("stacked")
    return possible


def chart(result, requested):
    allowed = charts(result)
    if requested != "auto":
        check(requested == "table" or requested in allowed, "grouping")
        return requested
    return next((x for x in ("kpi", "line", "stacked", "bar") if x in allowed), "table")


def shown(value, unit=""):
    if value is None:
        return "no value"
    return f"{value} {unit}".strip()


def describe(view):
    """State checked facts only. Never combine rows, extrapolate, or imply an unseen maximum."""
    rows = view["rows"]
    if not rows:
        return "No groups matched the selected filters and period."
    labels, count, units = view["columns"], view["dimensions"], view["units"]

    def group(row):
        return " / ".join(shown(v) for v in row[:count])

    def fact(row, i):
        qualifier = units[i]
        return f"{labels[i]} = {shown(row[i], qualifier)}"

    def detail(row):
        parts = [group(row), *(fact(row, k) for k in range(count, len(labels)))]
        if (
            view["plan"].get("calculation") in ("growth", "decline")
            and view["plan"].get("comparison", "none") != "none"
            and len(row) >= count + 3
            and all(v is not None for v in row[count : count + 2])
        ):
            with localcontext() as calculation:
                calculation.prec = 96
                delta = Decimal(row[count]) - Decimal(row[count + 1])
                parts.append("Change = " + shown(format(delta, "f"), units[count]))
        return " · ".join(x for x in parts if x)

    if len(rows) == 1:
        return detail(rows[0])
    prefix = f"{len(rows)} groups"
    if view["truncated"]:
        prefix = f"First {len(rows)} groups on this page"
    elif view["plan"]["rank"] != "none":
        prefix = f"{len(rows)} ranked groups shown"
    if view["currency_groups"] or view["types"][count] not in NUMERIC:
        return f"{prefix}. First row — {detail(rows[0])}"
    filled = [(Decimal(r[count]), r) for r in rows if r[count] is not None]
    if not filled:
        return f"{prefix}. No non-null values for {labels[count]}."
    missing = len(rows) - len(filled)
    suffix = f" {missing} missing." if missing else ""
    low, high = min(v for v, _ in filled), max(v for v, _ in filled)
    name = labels[count]
    if low == high:
        return (
            f"{prefix}. All {len(filled)} reported values agree on {fact(filled[0][1], count)}.{suffix}"
        )

    def endpoint(value):
        members = [r for v, r in filled if v == value]
        label = group(members[0])
        if len(members) > 1:
            label += f" and {len(members) - 1} more tied"
        return f"{shown(members[0][count], units[count])} ({label})"

    return (
        f"{prefix}. Among these groups, {name} ranges from {endpoint(low)} to {endpoint(high)}.{suffix}"
    )


def present(ctx, fragment, plan, data):
    out = data.output
    refs = ctx.refs()
    groups = out.labels[: out.dimensions]
    measures = out.labels[out.dimensions :]
    source = refs[plan.source].name
    filters = [
        {"column": refs[f.column].name, "op": f.op, "value": refs[f.value].label if f.value else None}
        for f in plan.filters
    ]
    if fragment.cohort:
        filters.append(
            {
                "column": refs[fragment.cohort[0]].name,
                "op": "in prior selection",
                "value": str(len(fragment.cohort[1])),
            }
        )
    period = (
        (plan.start + " to " + plan.end_exclusive + " exclusive")
        if plan.start
        else "All available dates"
    )
    summary = f"{source}. {', '.join(measures)}. {period}."
    if groups:
        summary += " Grouped by " + ", ".join(groups) + "."
    if filters:
        summary += " Active filters on " + ", ".join(f["column"] for f in filters) + "."
    state = fragment.checkpoint(plan)
    if fragment.include_ties:
        state["include_ties"] = True
        summary += " Include tied ranks within the row budget."
    if fragment.cohort:
        state["cohort"] = {"key": fragment.keys[fragment.cohort[0]], "members": fragment.cohort[1]}
    view = {
        "kind": "query",
        "columns": out.labels,
        "types": out.types,
        "units": out.units,
        "currency_groups": out.currency_groups,
        "aggregates": out.aggregates,
        "dimensions": out.dimensions,
        "rows": data.rows,
        "truncated": data.truncated,
        "elapsed": data.elapsed,
        "state": state,
        "summary": summary[:420],
        "plan": {
            "source": source,
            "measures": measures,
            "group": groups,
            "dates": period,
            "filters": filters,
            "rank": plan.rank,
            "limit": plan.limit,
            "order": plan.order,
            "calculation": plan.calculation,
            "comparison": plan.comparison,
            "tables": [schema + "." + name for schema, name, _ in out.relations],
            "definitions": out.definitions,
            "snapshot": ctx.snapshot,
        },
    }
    if fragment.access.inspect:
        view["sql"] = out.query.sql
        view["parameters"] = {k: str(v) for k, v in out.query.args.items()}
    view["charts"] = charts(view)
    view["chart"] = chart(view, plan.chart)
    encode(view, 28500)
    return Answer("answered", describe(view)[:735], view)


def schema(p, ctx, fragment, warehouse, actor):
    refs = ctx.refs()
    names = fragment.tables
    key = p.source or (ctx.state.source if ctx.state and p.follow_up else "")
    if p.reason in ("columns", "relationships", "metric") and not key:
        if len(fragment.matches) == 1:
            key = next((k for k, r in names.items() if r["id"] == fragment.matches[0]), "")
        if not key and p.reason != "metric":
            raise Clarify("scope")
    if p.reason == "columns":
        fields = ["Column", "Data type", "Description", "Operations"]
        with warehouse.session(actor) as db:
            snapshot(db, fragment.access)
            page = browse(db, query="", domain="", after="", table=names[key]["id"], category="column")
        rows = [
            [r["name"], r["type"], r["description"], ", ".join(r["aggregates"])] for r in page["items"]
        ]
    elif p.reason == "relationships":
        fields = ["Source", "Target", "Cardinality"]
        rows = [
            [
                refs[refs[e.left].table].name + "." + refs[e.left].name,
                refs[refs[e.right].table].name + "." + refs[e.right].name,
                e.kind,
            ]
            for e in ctx.links
            if key in (refs[e.left].table, refs[e.right].table)
        ]
    elif p.reason == "metric":
        fields = ["Metric", "Source", "Certified definition", "Unit"]
        rows = [
            [m.name, refs[m.table].name, m.definition, m.unit]
            for m in ctx.metrics
            if not key or m.table == key
        ]
    else:
        fields = ["Object", "Type", "Description"]
        if fragment.matches:
            rows = [
                [t.name, t.kind, t.description]
                for t in ctx.tables
                if names[t.id]["id"] in fragment.matches
            ]
        else:
            with warehouse.session(actor) as db:
                snapshot(db, fragment.access)
                page = browse(db, query="", domain="", after="", table=0, category="table")
            rows = [[r["name"], r["kind"], r["description"]] for r in page["items"]]
    if not rows:
        return clarification("unavailable")
    return Answer(
        "answered",
        "From your authorized catalogue. Explore data for further pages.",
        {"kind": "schema", "columns": fields, "chart": "table", "charts": [], "rows": rows},
    )


def answer(proposal, request, fragment, warehouse, actor, *, scope, cancel):
    permit(scope == fragment.access.scope_version)
    try:
        p = proposal.scoped(request)
        if p.intent == "unsupported":
            return clarification("unavailable", model=True)
        if p.intent == "clarify":
            return clarification("interrupted" if fragment.interrupted else p.reason, model=True)
        if p.intent == "schema":
            return schema(p, request, fragment, warehouse, actor)
        if p.intent in ("visualize", "explain", "sql", "dashboard"):
            _, saved = previous(request, fragment)
            verify_inspection(request, p)
            result = saved.copy()
            if p.intent == "sql":
                permit(fragment.access.inspect and result.get("sql"))
            if p.intent in ("visualize", "dashboard"):
                result["chart"] = chart(result, p.chart)
            result["inspection"] = p.intent
            return Answer(
                "answered",
                {
                    "visualize": "Here is the same verified result in the selected view.",
                    "explain": result["summary"] + " " + " ".join(result["plan"]["definitions"]),
                    "dashboard": "Choose a name and save this verified result to a private dashboard.",
                    "sql": "Here is the validated, parameterized SQL used for your previous result.",
                }[p.intent][:740],
                result,
            )
        ctx, fragment, plan = validated_plan(p, request, fragment)
        data = execute(warehouse, actor, ctx, fragment, plan, cancel=cancel)
        return present(ctx, fragment, plan, data)
    except Clarify as exc:
        reason = str(exc)
        if fragment.interrupted and reason in {"scope", "ambiguous", "metric"}:
            reason = "interrupted"
        return clarification(reason)
    except (KeyError, ValueError, OverflowError):
        return clarification("calculation")
