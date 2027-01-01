"""Check independently grounded constraints against a proposed plan. Never repair an answer."""

import re
from collections import defaultdict
from itertools import pairwise

from apps.interactive.entities import mask_literal_operators, projected_matches
from apps.interactive.language import WORD_CHAR, cues, literal, noun_forms, word_tokens
from apps.interactive.period_check import calendar_mentions, calendar_numbers, period_offset
from apps.interactive.query import NUMERIC, Clarify, check, typed
from apps.interactive.ranking import direction
from apps.interactive.wire import Column, Table, ordered_links

_NEG = r"(?:exclude|excluding|except|without|skip|omit|omitting|leave out|other than|but not|not|unequal to|remove|drop|apart from|neither|besides)"
_RANGE = (
    (
        "ge",
        r"(?:>=|≥|\b(?:ge|at least|(?:no|not) (?:less|lower|fewer) than|greater than or equal to|not below|not under))",
    ),
    (
        "le",
        r"(?:<=|≤|\b(?:le|at most|(?:no|not) (?:more|higher|greater) than|less than or equal to|up to|not above|not over))",
    ),
    ("gt", r"(?:>|\b(?:above|over|more than|greater than|exceeds?|higher than))"),
    ("lt", r"(?:<|\b(?:below|under|less than|fewer than|lower than))"),
)
_COMPARISON = re.compile(
    r"(?:(?:is|was|must be|should be)\s+)?(?:"
    + "|".join(pattern for _, pattern in _RANGE)
    + r"|!=|<>|≠|=|not equal to|does not equal|unequal to|equal to|equals?|exactly|is not|is|was|not|between)(?=\W|$|\d)"
)
_CONDITION = re.compile(
    r"\b(?:where|with|without|exclude|excluding|except|omit|omitting|skip|other than)\s+(?:the )?$"
)
_NUMBER = re.compile(r"(?<![\w.-])-?\d{1,18}(?:\.\d{1,8})?(?![\w-]|\.\d)")
_NULL = re.compile(
    r"\b(?:missing|absent|nulls?|unrecorded|unknown|incomplete|present|non[- ]?null|populated|blank|empty|"
    r"(?:has|have) (?:no (?:recorded )?value|a value|not been recorded)|not recorded)\b"
)
_GROUP = r"(?:by|per|for each|each|every|across|breakdown of|grouped on)"


def _terms(words):
    return frozenset(words.split())


SELECTION = _terms(
    "keep retain include select focus restrict narrow limit filter show use exclude excluding "
    "except without skip omit omitting remove drop only just replace change switch instead "
    "not including wahi dikhana dikhao rakho रखो दिखाओ"
)
SELECTION_GLUE = _terms(
    "now again then please me the on in with to from for of at as a an also it this these "
    "those them results result rows that same and or what how about is equals equal where "
    "particular but all remaining everything row leave out add too give ko ka ki ke liye "
    "ab aur भी अब को का की के लिए और में"
)


def selection_words(text, ctx, fragment):
    """A deictic aggregate label may only refer to a compatible saved measure."""
    prior = ctx.state
    if prior and re.search(r"\b(?:those|these|same)\s+totals\b", text):
        check(
            all(
                fragment.metrics[m.ref]["operation"] == "sum"
                if m.ref in fragment.metrics
                else m.aggregate == "sum"
                for m in prior.measures
            ),
            "edit_measure",
        )
        text = re.sub(r"\b(those|these|same)\s+totals\b", r"\1 results", text)
    return set(word_tokens(text))


def verify_currency_request(ctx, fragment, plan):
    """A combined amount must not turn into a guessed filter or separate series.

    Use only authorized currency dimensions from the proposed measures. This
    supplies a specific refusal before subject and grouping checks. Compilation
    still enforces the independent unit rule for every accepted calculation.
    """
    refs = ctx.refs()
    fields = set()
    for m in plan.measures:
        if isinstance(refs[m.ref], Table):
            continue
        rule = fragment.metrics.get(m.ref) or fragment.columns[m.ref]["rules"]
        if not rule.get("operation", m.aggregate).startswith("count") and rule.get("currency"):
            fields.add(rule["currency"])
    if not fields or fragment.ambiguous:
        return
    question = cues(ctx.question)
    text = mask_literal_operators(question, ctx, fragment, plan.filters)
    if not re.search(
        r"\b(?:sum|totals?|avg|average|mean|min|minimum|max|maximum|median|pool|combined?|"
        r"add|mix|merge|aggregate)\b|मिलाकर|mila kar",
        text,
    ):
        return
    # Changing denominations or requesting separate series does not imply
    # a combined amount. An exclusion elsewhere can still leave a conflict.
    if re.search(
        r"\b(?:separate(?:ly)?|respectively|instead|replace|change|rather than|split|breakdown|"
        r"(?:not|never|without) (?:combining|mixing|adding|combine|mix|add))\b",
        text,
    ):
        return
    scope = {plan.source, *(t for _, t, _ in ordered_links(plan.source, plan.links, refs))}
    visible = {c.id for c in ctx.columns if c.table in scope and "filter" in c.roles}
    spans = value_spans(ctx, fragment, question, visible)
    parameters = {(v.column, v.label): fragment.parameters.get(v.id, v.label) for v in ctx.values}
    included = defaultdict(set)
    for start, end, op in comparisons(question, spans, {}):
        if op == "eq":
            for column, label in spans[(start, end)]:
                included[column].add(parameters[(column, label)])
    for c in ctx.columns:
        if c.table != plan.source or c.name not in fields or c.type != "text":
            continue
        names = {
            c.name,
            *fragment.columns[c.id]["rules"].get("aliases", []),
            "currency",
            "denomination",
            "मुद्रा",
            "मुद्राओं",
        }
        terms = {literal(form) for name in names for form in noun_forms(cues(name))}
        unit = "(?:" + "|".join(sorted(terms)) + ")"
        if re.search(r"\b(?:per|each|every|by|grouped on)\s+(?:the\s+)?" + unit, text) or re.search(
            unit + r"(?:[- ]wise\b|\s+के अनुसार)", text
        ):
            continue
        combining = re.search(
            r"(?:\b(?:all|both|mixed|different|multiple|across|ignoring|ignore|irrespective of|regardless of|"
            r"sabhi)|सभी)\s+(?:the\s+)?" + unit,
            text,
        )
        check(len(included[c.id]) < 2 and not combining, "units")


def check_conjunction(ctx, filters, parameters=None):
    """SQL uses conjunction. Reject impossible intervals before planning SQL."""
    refs = ctx.refs()
    for key in {f.column for f in filters}:
        conditions = [f for f in filters if f.column == key]
        ops = {f.op for f in conditions}
        check("is_null" not in ops or len(ops) == 1, "filter")
        pairs = [
            (f.op, typed((parameters or {}).get(f.value, refs[f.value].label), refs[key]))
            for f in conditions
            if f.value
        ]
        excluded = {v for op, v in pairs if op == "ne"}
        lows = [(v, op == "gt") for op, v in pairs if op in {"gt", "ge", "eq"}]
        highs = [(v, op == "lt") for op, v in pairs if op in {"lt", "le", "eq"}]
        if lows and highs:
            low, strict_low = max(lows)
            high, strict_high = min(highs, key=lambda x: (x[0], not x[1]))
            if refs[key].type == "integer":
                low += int(strict_low)
                high -= int(strict_high)
                check(low <= high and high - low + 1 > sum(low <= x <= high for x in excluded), "filter")
            else:
                check(
                    low < high
                    or low == high
                    and not strict_low
                    and not strict_high
                    and low not in excluded,
                    "filter",
                )


def names_for(ctx, fragment, scope):
    names = defaultdict(set)
    tables = {t.id: t.name for t in ctx.tables}
    for c in ctx.columns:
        if c.table not in scope:
            continue
        qualified = tables[c.table] + "." + c.name
        for raw in (c.name, qualified, *fragment.columns[c.id]["rules"].get("aliases", [])):
            name = cues(raw)
            if name:
                names[name].add(c.id)
    return names


def find_fields(text, names):
    # Keep the longest label at each occurrence. A shared alias is ambiguous.
    hits = []
    forms = defaultdict(set)
    for name, keys in names.items():
        for form in noun_forms(name):
            forms[form].update(keys)
    for form in sorted(forms, key=len, reverse=True):
        for m in re.finditer(literal(form), text):
            if not any(i < m.end() and j > m.start() for i, j, _ in hits):
                hits.append((m.start(), m.end(), names.get(form) or forms[form]))
    return sorted(hits)


_PRESERVE = re.compile(
    r"^(?:(?:keep(?:ing)?|retain(?:ing)?|preserv(?:e|ing)|maintain(?:ing)?) (?:it )?(?:the )?"
    r"(?:(?:same|current|previous|existing) )?|(?:with|using) (?:the )?(?:same|current|existing) )"
)
_GROUP_LABEL = re.compile(
    r"(?:(?:(.+) )?(?:grouping|breakdown|split|groups)|(?:grouped|grouping|breakdown|split) by (.+))$"
)


def retained_selection(text, ctx, fragment):
    """Separate a verified instruction to keep the grouping from its selection.

    Match an entire clause. A partial field name or another dimension cannot
    stand in for the saved grouping. Never discard the selection itself.
    """
    if not ctx.state or not re.search(r"\b(?:grouping|groups|grouped|breakdown|split)\b", text):
        return text
    check(
        not re.search(
            r"\bnot (?:the )?(?:same |current |previous )?(?:grouping|breakdown|split|groups)\b", text
        ),
        "grouping",
    )
    for join in re.finditer(
        r"[,;]\s*(?:and )?| (?:and|while|but) | (?=with (?:the )?(?:same|current|existing) )", text
    ):
        start, end = text[: join.start()].strip(), text[join.end() :].strip()
        for directive, selection in ((end, start), (start, end)):
            action = _PRESERVE.match(directive)
            if not action:
                continue
            match = _GROUP_LABEL.fullmatch(directive[action.end() :].rstrip(" .?!।"))
            if not match:
                continue
            prior = ctx.state
            check(selection and (prior.dimensions or prior.grain != "none"), "grouping")
            name = match[1] or match[2]
            if name:
                scope = {
                    prior.source,
                    *(t for _, t, _ in ordered_links(prior.source, prior.links, ctx.refs())),
                }
                fields = find_fields(name, names_for(ctx, fragment, scope))
                keys = {k for a, b, ids in fields if a == 0 and b == len(name) for k in ids}
                check(len(keys) == 1 and keys <= set(prior.dimensions), "grouping")
            return selection
    return text


def clear_scope(ctx, fragment, raw):
    """A clear proposal never silently drops unrelated fields or a saved cohort."""
    old = ctx.state
    check(raw.edit == "clear" and raw.follow_up and old and old.filters and not raw.filters, "filter")
    text = cues(ctx.question).strip(" ?.!।")
    words = word_tokens(text)
    check(set(words) & {"remove", "clear", "reset", "drop", "forget"}, "filter")
    anchors = {
        "filter",
        "filters",
        "condition",
        "conditions",
        "constraint",
        "constraints",
        "restriction",
        "restrictions",
        "फ़िल्टर",
        "फिल्टर",
        "shart",
        "शर्त",
    }
    check(set(words) & (anchors | {"everything"}), "filter")
    # Certify the requested target by visible, whole names. A novel qualifier
    # must never be interpreted as permission to clear the whole result.
    fields = names_for(ctx, fragment, {c.table for c in ctx.columns})
    found = find_fields(text, fields)
    selected = set()
    removal = list(text)
    for a, b, keys in found:
        check(len(keys) == 1, "ambiguous")
        key = next(iter(keys))
        check(key in {f.column for f in old.filters}, "filter")
        selected.add(key)
        removal[a:b] = " " * (b - a)
    if raw.start:
        for date_hint in calendar_mentions(text):
            removal[date_hint.start() : date_hint.end()] = " " * (date_hint.end() - date_hint.start())
    rest = set(word_tokens("".join(removal)))
    if selected and rest & {"all", "every"}:
        rest -= {"show", "display", "list", "in", "during", "year"}
    check(
        rest
        <= anchors
        | {
            "please",
            "just",
            "now",
            "the",
            "those",
            "current",
            "applied",
            "remove",
            "clear",
            "reset",
            "drop",
            "forget",
            "on",
            "from",
            "for",
            "these",
            "this",
            "only",
            "and",
            "all",
            "every",
            "everything",
            "ka",
            "ki",
            "ke",
            "ko",
            "का",
            "की",
            "के",
            "को",
            "से",
            "सभी",
            "sab",
            "aur",
            "और",
        },
        "filter",
    )
    if selected:
        check(not rest & {"everything"}, "filter")
    else:
        check(
            rest
            & {
                "all",
                "everything",
                "every",
                "filters",
                "conditions",
                "constraints",
                "restrictions",
                "सभी",
                "sab",
            },
            "filter",
        )
    return selected


def nearest(fields, start, end, eligible, *, default=False):
    distance = []
    for left, right, keys in fields:
        keys = keys & eligible
        if keys and (right <= start or left >= end):
            distance.append((max(start - right, left - end), keys))
    if not distance:
        return set(eligible) if default else set()
    best = min(d for d, _ in distance)
    return set.union(*(keys for d, keys in distance if d == best))


def local_fields(text, fields, start, end):
    # An adjacent condition on the other side of AND cannot capture this value.
    split = r"[,;]|\b(?:and|where|excluding|but|with|or)\b"
    lo = max((m.end() for m in re.finditer(split, text[:start])), default=0)
    next_cue = re.search(split, text[end:])
    hi = end + next_cue.start() if next_cue else len(text)
    return [hit for hit in fields if lo <= hit[0] and hit[1] <= hi]


def operator(before, after, *, another_operand=False):
    # Comparators belong to the adjacent value. Reject unsupported alternatives.
    if re.search(
        r"\b(?:not|never|without|don't|do not|मत|mat)\s+(?:exclude|excluding|drop|skip|omit|omitting|remove|except|without|not)\b",
        before,
    ) or re.match(r"\s+(?:ko |को )?(?:not (?:excluded|omitted)|(?:except|remove) not)\b", after):
        raise Clarify("operand_conflict")
    for op, cue in _RANGE:
        if re.search(cue + r"\s*$", before) or re.match(r"\s+(?:or )?" + cue + r"\b", after):
            return op
    if re.search(r"(?:!=|<>|≠)\s*$", before):
        return "ne"
    clause = re.split(r"(?:\b(?:but|and|where|while|then)\b|[,;])", before)[-1]
    # A connective before another value starts that next condition. In
    # "in A except B" the first value is positive, the second is negative.
    # Keep explicit postpositions and terminal suffixes on their own value.
    suffix = re.match(r"\s+(?:ko |को )(?:except|without|not|remove)\b", after)
    terminal = not another_operand and re.fullmatch(r"\s+(?:except|without|not|remove)[\s?.!,।]*", after)
    if (
        re.search(r"\b" + _NEG + r"\b", clause)
        or re.search(r"\b(?:everything|everyone|all|anything) but\s+$", before)
        or re.match(r"\s+not (?:included|allowed|kept)\b", after)
        or suffix
        or terminal
    ):
        return "ne"
    return "eq"


def additive_grouping(text):
    """A breakdown replaces its dimensions unless the user asks to add one."""
    return bool(
        re.search(
            r"\b(?:drill|also (?:show |display |break (?:it )?down |group |split )?(?:by|per|group|split)|"
            r"(?:by|per) [^,;]{1,80} (?:as well|too)|in addition to (?:the )?(?:existing|current|previous) grouping)\b",
            text,
        )
    )


def group_evidence(ctx, fragment, p, prior, text, fields):
    required = set()
    ranked = any(direction(text))
    # A missing relation or unknown dimension cannot turn a breakdown into
    # a scalar answer or repeat an earlier grouping unchanged.
    shift = period_offset(text)
    for marker in re.finditer(r"\b(?:by|per|for each|each|every)\s+(?:the\s+)?", text):
        if shift and shift[0] <= marker.start() < shift[1]:
            continue
        pos = marker.end()
        if re.match(r"(?:day|week|month|quarter|year)s?\b", text[pos:]):
            continue
        if re.search(r"\b(?:sort|sorted|order|ordered|rank|ranked)\s+$", text[: marker.start()]):
            continue
        if (
            ranked
            and marker[0].strip().startswith("by")
            and not re.search(r"\b(?:group|grouped|down|split)\s+$", text[: marker.start()])
        ):
            # Ranking by a measure is checked independently of the group.
            continue
        target = next((keys for a, _, keys in fields if a == pos), None)
        if target:
            # A predicate-only column cannot simply disappear when the user
            # asks for a dimension. Date buckets are verified separately.
            check(target & ctx.role("group") or p.grain != "none" and p.date in target, "grouping")
            continue
        table_used = any(
            re.match(literal(form), text[pos:])
            for key in p.dimensions
            for form in noun_forms(ctx.refs()[ctx.refs()[key].table].name.rsplit(".", 1)[-1])
        )
        check(table_used, "grouping")
    allowed = set(prior.dimensions if prior else [])
    retained = set()
    active = False
    prev = 0
    for left, right, keys in fields:
        group = keys & ctx.role("group")
        if not group:
            continue
        pre, post = text[prev:left], text[right:]
        explicit = re.search(r"\b" + _GROUP + r"\s+(?:the\s+)?$", pre) or re.match(r"[- ]wise\b", post)
        if (
            prior
            and re.search(r"\b(?:keep|retain|preserve) (?:the )?$", pre)
            and re.match(r"\s+(?:(?:grouping|groups|breakdown) )?and (?:add|group|split|break)\b", post)
        ):
            check(len(group) == 1 and group <= set(prior.dimensions), "grouping")
            retained.update(group)
        if retained and re.fullmatch(r"\s+(?:(?:grouping|groups|breakdown) )?and add (?:the )?", pre):
            explicit = True
        active = bool(explicit or active and re.fullmatch(r"\s*(?:,|,? and|&|/|then by)\s*", pre))
        prev = right
        if active:
            check(len(group) == 1, "grouping")
            key = next(iter(group))
            if key != p.date or p.grain == "none":
                required.add(key)
        if (
            active
            or ranked
            or re.search(
                r"\b(?:which|who|what|compare|breakdown|rank|kaun|kis)\b|कौन|किस",
                text,
            )
            or re.match(r"\s+(?:breakdown|ranking|split|groups?)\b", post)
        ):
            allowed.update(group)
    # Reject a grouping invented in lieu of a requested predicate.
    check(required <= set(p.dimensions), "grouping_missing")
    if required:
        replacing = re.search(r"\b(?:instead|replace|rather than)\b", text)
        adding = additive_grouping(text)
        if prior and adding:
            retained.update(prior.dimensions)
        check(not retained or not replacing, "grouping")
        if prior or replacing:
            check(set(p.dimensions) == required | retained, "grouping")
    for key in p.dimensions:
        c = ctx.refs()[key]
        if key not in allowed:
            table = ctx.refs()[c.table].name.rsplit(".", 1)[-1]
            check(
                re.search(literal(table), text)
                and re.search(r"\b(?:by|per|each|which|top|bottom|rank)\b", text),
                "grouping_extra",
            )


def verify_presence_target(text, fields, literals, plan):
    """A missing link or unspecified entity is not evidence for a nullable attribute."""
    # Only a registered name or an understood comparison can consume a negative
    # cue. A missing reference can be an unmatched key or a withheld relation.
    spans = [*literals, *((a, b) for a, b, _ in fields)]
    for cue in re.finditer(
        r"\b(?:no|lacks?|lacking|unmatched|not associated with|not assigned to)\b", text
    ):
        if any(a <= cue.start() and cue.end() <= b for a, b in spans):
            continue
        tail = text[cue.start() :]
        check(
            _COMPARISON.match(tail)
            or (
                re.search(r"\b(?:has|have) $", text[: cue.start()])
                and re.match(r"no (?:recorded )?value\b", tail)
            ),
            "filter",
        )
    for a, b, keys in fields:
        left, right = text[:a], text[b:]
        after = right.lstrip()
        if re.search(r"\b(?:with|having|have|has) (?:a|an|any) $", left):
            of = re.match(r"\s+of\s+", right)
            check(
                _COMPARISON.match(after)
                or _NULL.match(after)
                or (
                    of
                    and any(
                        start == b + of.end() and any(k in keys for k, _ in opts)
                        for (start, _), opts in literals.items()
                    )
                ),
                "filter",
            )
        if re.match(r"(?:has|have|exists|does not exist)\b", after):
            # A grouped superlative uses "has" as a verb of comparison.
            # Only exempt the adjacent rank cue for the proposed dimension.
            rank = re.match(r"(?:has|have) (?:the )?(\w+)\b", after)
            check(
                _NULL.match(after)
                or (
                    rank
                    and any(direction(rank[1]))
                    and plan.rank in {"top", "bottom"}
                    and keys.intersection(plan.dimensions)
                ),
                "filter",
            )
        if re.search(r"\b(?:missing|absent|null|unrecorded) (?:the |a |an )?$", left):
            check(
                not re.match(
                    r"\s+(?:links?|records?|matches?|references?|relationships?|codes?|keys?|ids?)\b",
                    right,
                ),
                "path",
            )


def suffix_negative(tail):
    """A postposed negation belongs to this condition, not the next value."""
    return bool(
        re.match(
            r"\s+not(?:\s+(?:hai|hain|है|हैं|था|थे))?(?=\s+(?:and|by|but|in|where|count)\b|[.!?,।॥]|$)", tail
        )
    )


def null_evidence(ctx, fragment, p, prior, text, fields, scope):
    refs = ctx.refs()
    targets = {
        c.id
        for c in ctx.columns
        if c.table in scope and ("filter" in c.roles or "count" in c.aggregates)
    }
    actual = {(f.column, f.op) for f in p.filters if not f.value}
    if p.calculation == "nulls":
        check(
            len(p.measures) == 1
            and isinstance(refs[p.measures[0].ref], Column)
            and p.measures[0].aggregate == "count",
            "metric",
        )
        actual.add((p.measures[0].ref, "is_null"))
    old = {(f.column, f.op) for f in prior.filters if not f.value} if prior else set()
    if prior and prior.calculation == "nulls":
        old.update((m.ref, "is_null") for m in prior.measures)
    expected = set()
    for m in _NULL.finditer(text):
        # The longest authorized identifier may itself contain a cue. A
        # column named "missing minutes" does not imply an IS NULL predicate.
        if any(a <= m.start() and m.end() <= b for a, b, _ in fields):
            continue
        before, after = text[: m.start()], text[m.end() :]
        keyset = nearest(local_fields(text, fields, *m.span()), *m.span(), targets)
        check(len(keyset) == 1, "filter")
        key = next(iter(keyset))
        present = m.group() in (
            "present",
            "nonnull",
            "non-null",
            "non null",
            "populated",
            "has a value",
            "have a value",
        )
        clause = re.split(r"\bwith\b", before)[-1]
        negated = operator(clause, after) == "ne" or bool(re.search(r"\bignore\s+$", clause))
        if suffix_negative(after):
            check(operator(clause, "") == "eq", "operand_conflict")
            negated = True
        if m.group() in ("empty", "blank") or any(
            m.group() in {cues(x) for x in fragment.mentions.get(f.value, ())}
            and f.column == key
            and f.value
            for f in p.filters
        ):
            check(
                any(
                    f.column == key
                    and f.value
                    and (m.group() not in ("empty", "blank") or fragment.parameters.get(f.value) == "")
                    for f in p.filters
                ),
                "filter",
            )
            continue
        op = "not_null" if present != negated else "is_null"
        if (
            op == "not_null"
            and len(p.measures) == 1
            and p.measures[0].ref == key
            and p.measures[0].aggregate in ("count", "count_distinct")
            and p.calculation == "none"
            # A count modifier describes the aggregate. A WHERE predicate is
            # separate and can remove entire groups, even those with count zero.
            and re.search(r"\b(?:count|many|number)(?: of)?(?: distinct| unique)? $", before)
        ):
            continue
        expected.add((key, op))
    check(expected <= actual <= expected | old, "filter")
    # A null predicate can target a different field than the count. Check
    # the predicate here and bind each operator to its subject in verify_measures.
    if re.search(r"\b(?:count|many|number)\b", text) and not re.search(
        r"\b(?:unique|distinct|different)\b", text
    ):
        check(all(m.aggregate != "count_distinct" for m in p.measures), "metric")
    if not expected and re.search(r"\b(?:count|many|number)\b", text):
        for start, end, ids in fields:
            # A named numerical quantity can itself be aggregated. "Number of"
            # alone still requires a count. Never infer a nested count or map a
            # group label to an unrelated numeric column.
            quantity = re.search(
                r"\b(minimum|min|maximum|max|average|avg|mean|median|sum|total)\s+(?:of\s+(?:the\s+)?)?number of\s+(?:the\s+)?$",
                text[:start],
            )
            # "Total number" can also count entities. Only bind a sum when
            # one unambiguous field is explicitly additive in this catalogue.
            if (
                quantity
                and quantity[1] == "total"
                and not any("sum" in refs[key].aggregates for key in ids)
            ):
                quantity = None
            if quantity:
                operation = {
                    "minimum": "min",
                    "maximum": "max",
                    "average": "avg",
                    "mean": "avg",
                    "total": "sum",
                }.get(quantity[1], quantity[1])
                check(
                    len(ids) == 1
                    and refs[next(iter(ids))].type in NUMERIC
                    and any(m.ref in ids and m.aggregate == operation for m in p.measures),
                    "metric",
                )
                continue
            if re.search(
                r"\b(?:count|count of|how many|number of)\s+(?:(?:distinct|unique|non[- ]null|the)\s+)?$",
                text[:start],
            ):
                check(
                    any(m.ref in ids and m.aggregate.startswith("count") for m in p.measures), "metric"
                )


def predicate_text(ctx, fragment, raw):
    """Only the old operand of a proven, directional replacement is historical."""
    text = cues(ctx.question)
    if raw.edit != "replace" or not raw.follow_up or not ctx.state:
        return text
    refs = ctx.refs()

    def positions(f):
        names = [refs[f.value].label, *fragment.mentions.get(f.value, ())]
        return {
            match.span()
            for name in names
            if name
            for match in projected_matches(text, name, ctx, fragment, f.column)
        }

    replacements = []
    for new in raw.filters:
        if new.op != "eq" or refs[new.column].type != "text":
            continue
        previous = [f for f in ctx.state.filters if f.column == new.column]
        if len(previous) != 1 or previous[0].op != "eq" or previous[0].value == new.value:
            continue
        old = previous[0]
        for a, b in positions(old):
            for c, d in positions(new):
                if b < c:
                    hint = text[:a]
                    between = text[b:c].strip()
                    bound = re.search(
                        r"\b(?:replace|substitute|switch|change|move|swap|shift|from)\s+(?:[\w-]+\s+){0,2}$",
                        hint,
                    )
                    if (bound and between in ("with", "to", "for", "by")) or between == "instead":
                        replacements.append((a, b))
                elif d < a and text[d:a].strip() in ("instead of", "rather than", "in place of"):
                    replacements.append((a, b))
    if not replacements:
        return text
    check(
        not re.search(
            r"\b(?:never|not|without|except|exclude|excluding|ignore|unless|नहीं|मत|nahi|mat|don['’]t)\b",
            text,
        ),
        "filter",
    )
    chars = list(text)
    for a, b in set(replacements):
        chars[a:b] = " " * (b - a)
    return "".join(chars)


_INTRODUCER = re.compile(r"\b(?:for|in|from|with|at|on|where|including|include)\s+")
_ANALYTICAL_TARGET = re.compile(
    r"(?:each|every|all|those|these|remaining|same|earlier|previous|prior|last|next|this|current|"
    r"everywhere|today|yesterday|tomorrow|now|year|month|day|week|quarter|ytd|mtd|qtd|"
    r"ties|tied|descending|ascending|rank|top|bottom|least|most|"
    r"not|non|without|no|no more than|above|below|over|under|less|more|"
    r"highest|lowest|first|largest|smallest|percent|percentage|"
    r"sum|count|total|min|max|minimum|maximum|average|avg|mean|median|distinct|unique)\b"
)


_AFTER_VALUE = (
    SELECTION
    | SELECTION_GLUE
    | _terms(
        "by per each every during since until through between before after than including "
        "excluded instead rather wise group split ordered sorted ranked order sort grouped "
        "vs versus and nor across from please using when which was were has had is are did "
        "included together plus as well से पर तक करो hai"
    )
)


def verify_selection_targets(ctx, fragment, plan, text, fields, literals, scope):
    """Reject a partial selection even if one field or one operand was recognized.

    A revoked catalogue member must never turn "for <member>" into an
    unfiltered aggregate. These spans are evidence of a possible subject
    only. Other checks still require the exact field, comparison and value.
    """
    anchors = list(_INTRODUCER.finditer(text))
    if not anchors and not literals:
        return
    refs = ctx.refs()
    spans = set(literals)
    spans.update((a, b) for a, b, _ in fields)
    for mention in calendar_mentions(text):
        spans.add(mention.span())
        if mention["whole"] and (
            qualifier := re.search(r"\b(?:calendar\s+)?year\s+$", text[: mention.start()])
        ):
            # This is an adjacent qualifier of the already recognized year,
            # not permission to skip an arbitrary operand before a later date.
            # Independent period checks still require the exact query window.
            spans.add((qualifier.start(), mention.end()))
    labels = {refs[k].name for k in scope}
    labels.update(refs[k].name.rsplit(".", 1)[-1] for k in scope)
    for m in plan.measures:
        ref = refs[m.ref]
        if isinstance(ref, Table):
            labels.update(("record", "entry", "row"))
        elif ref.unit:
            labels.add(ref.unit)
        if m.ref in fragment.metrics:
            labels.update([ref.name, *fragment.metrics[m.ref].get("aliases", [])])
    for name in labels:
        for alias in noun_forms(cues(name)):
            spans.update(m.span() for m in re.finditer(literal(alias), text))
    starts = {a for a, _ in spans}

    aggregate_names = {
        "sum": "sum", "total": "sum", "avg": "avg", "average": "avg", "mean": "avg",
        "min": "min", "minimum": "min", "max": "max", "maximum": "max",
        "count": "count", "median": "median",
    }

    def compound_measure_operation(tail):
        prior = ctx.state
        if not prior or len(prior.measures) != 1 or len(plan.measures) != 1:
            return False
        old, new = prior.measures[0], plan.measures[0]
        if old.ref != new.ref or old.aggregate == new.aggregate:
            return False
        match = re.match(
            r"(?:and\s+)?(?:(?:use|apply)\s+|change\s+(?:the\s+)?aggregation\s+to\s+)"
            r"(?:the\s+)?([a-z]+)\b",
            tail,
        )
        if not match or aggregate_names.get(match[1]) != new.aggregate:
            return False
        start = len(text) - len(tail)
        remainder = tail[match.end() :].strip()
        measure_names = {refs[new.ref].name}
        if new.ref in fragment.columns:
            measure_names.update(fragment.columns[new.ref]["rules"].get("aliases", ()))
        if new.ref in fragment.metrics:
            measure_names.update(fragment.metrics[new.ref].get("aliases", ()))
        if remainder.startswith("of "):
            remainder = remainder[3:].strip()
        if remainder:
            found = [
                (a - start, b - start, keys)
                for a, b, keys in fields
                if a >= start and b <= len(text)
            ]
            if len(found) != 1 or found[0][2] != {new.ref}:
                return False
            _, b, _ = found[0]
            if remainder != text[start + match.end() : start + b].strip():
                return False
        return True

    def operand_at(start):
        at = start
        while at not in starts:
            leading = re.match(r"""(?:(?:the|a|an|also)\s+|["'“‘]\s*)""", text[at:])
            if not leading:
                break
            at += leading.end()
        if at in starts:
            return
        tail = text[at:]
        if comparison := _COMPARISON.match(tail):
            value = _NUMBER.match(text, len(text) - len(tail[comparison.end() :].lstrip()))
            if value and value.span() in literals:
                return
        check(
            _ANALYTICAL_TARGET.match(tail)
            or _NULL.match(tail)
            or re.match(
                r"(?:by|per|using|sort|order|group|regroup|compare|split|except|exclude|excluding|omit|omitting|without)\b",
                tail,
            )
            or re.match(
                r"(?:change|shift|move) (?:the )?(?:period|year|month|quarter|week|day|window)\b", tail
            )
            or re.match(r"(?:the )?(?:first|second|third|fourth) quarter\b", tail)
            or compound_measure_operation(tail),
            "operand_missing",
        )

    for cue in anchors:
        if not any(a <= cue.start() < b for a, b in spans):
            operand_at(cue.end())
    for left, end in literals:
        if any(a <= left and end < b for a, b in spans):
            continue
        more = re.match(
            r"""["'”’]?(?:\s+(?:ko|को) except)?\s*(?:,\s*(?:and\s+)?|(?:and|&)\s+)""", text[end:]
        )
        if more and end + more.end() < len(text):
            start = end + more.end()
            if not _INTRODUCER.match(text, start):
                operand_at(start)
            continue
        # A short known name must not swallow a longer unregistered one.
        # Compare whole words, leaving explicit field names and independent
        # analytical clauses to the corresponding validators.
        if not any(refs[key].type == "text" for key, _ in literals[(left, end)]):
            continue
        suffix = re.match(r"""\s+([\w\u0900-\u097f]+)""", text[end:])
        if suffix and end + suffix.start(1) not in starts:
            word = suffix[1]
            check(word in _AFTER_VALUE or _ANALYTICAL_TARGET.match(word), "operand_missing")


def require_explicit_operands(ctx, fragment, raw, text, fields, literals, visible):
    """A clearly introduced but unrecognized value must not disappear.

    A match on a different field, or elsewhere in the utterance, cannot discharge
    this obligation. Nulls and changes to saved filters have separate evidence.
    """
    refs = ctx.refs()
    options = {k for k in visible if refs[k].type in ("text", "boolean")}
    if raw.edit in {"clear", "exclude_first"}:
        return

    def require_at(pos, keys):
        tail = text[pos:]
        m = re.match(r"""\s*(?:["'“‘]\s*)?""", tail)
        start = pos + m.end()
        if _NULL.match(text, start) or re.match(
            r"(?:non[- ](?:null|empty|blank)|not (?:null|missing|empty|blank|present))\b", text[start:]
        ):
            return
        hits = {
            (key, value)
            for (a, _), pairs in literals.items()
            if a == start
            for key, value in pairs
            if key in keys
        }
        check(hits, "filter")

    for start, end, keys in fields:
        nouns = keys & options
        if not nouns:
            continue
        before, after = text[:start], text[end:]
        op = re.match(
            r"\s*(?:=|!=|<>|≠|\b(?:(?:is|was)(?: not)?|equals|equal to|named|called|set to|of value)\b)\s*",
            after,
        )
        # Questions about a grouping such as "which team is first" do not state a value.
        grouped = re.search(r"\b(?:which|what|by|per|every|each)\s+$", before)
        if op and not grouped:
            # "is not recorded" is a single missing-value predicate.
            if re.match(r"\s+(?:is|was) not recorded\b", after):
                continue
            require_at(end + op.end(), nouns)
        elif re.search(
            r"\b(?:from|in|where|with|for|excluding|except|without|exclude|omit|including)\s+(?:the\s+)?$",
            before,
        ):
            if not after.strip(" ?!,.;") or re.match(
                r"\s*(?:[,;.!?]|\b(?:by|per|and|from|between|with|as|on|in|at|for|instead|across|during|using|if|to|filter|values?|names?|codes?|wise|only|when|has|where)\b)",
                after,
            ):
                continue
            require_at(end, nouns)
    # An inclusion request cannot vanish just because the bounded vocabulary
    # does not contain its value. Leave time, rank and named calculations to
    # their own independent checks.
    if ctx.state:
        introduced = re.match(
            r"^(?:(?:now|please|then|show|use|me|the|ab|अब)\s+)*"
            r"(?:only|just|keep|retain|focus on|restrict to|limit to|filter to|narrow to|"
            r"what about|how about|for|including|include|select)\s+",
            text,
        )
        if introduced or literals and raw.follow_up:
            # Mask every identified phrase independently. A single good match
            # cannot cover another, unregistered value in the same selection.
            remaining = list(text)
            for a, b in [*literals, *((a, b) for a, b, _ in fields)]:
                remaining[a:b] = " " * (b - a)
            tail = "".join(remaining)
            analytical = (
                any(direction(tail))
                or calendar_numbers(tail)
                or any(re.search(literal(cues(m.name)), text) for m in ctx.metrics)
                or re.search(
                    r"\b(?:top|bottom|first|last|previous|current|years?|months?|weeks?|quarters?|"
                    r"days?|yesterday|today|by|per|each|every|wise|group|compare|count|sum|total|"
                    r"minimum|min|maximum|max|avg|average|mean|median|distinct|between|above|below|over|under)\b",
                    tail,
                )
            )
            if not analytical and not _NULL.search(text):
                residue = selection_words(tail, ctx, fragment)
                check(residue <= SELECTION | SELECTION_GLUE, "operand_missing")
                check(literals or fields, "operand_missing")

    # Only registered units or an explicit scoped literal can support a
    # requested denomination. Never guess an exchange rate or drop a code.
    units = {
        refs[m.ref].unit.casefold()
        for m in raw.measures
        if not isinstance(refs[m.ref], Table) and refs[m.ref].unit
    }
    for code in re.finditer(
        r"\b(?i:in|denominated in|in currency|expressed in|currency of)\s+([A-Z]{3})\b", ctx.question
    ):
        word = code[1].casefold()
        if word in units | {"mtd", "qtd", "ytd"} or any(cues(c.name) == word for c in ctx.columns):
            continue
        check(
            any(
                cues(v.label) == word or word in fragment.mentions.get(v.id, ())
                for v in ctx.values
                if v.column in options
            ),
            "units",
        )

    # A list of exclusions must be fully accounted for. Do not accept the first
    # member while ignoring a second unknown value or a filtered-out column.
    for match in re.finditer(
        r"\b(?:exclude|excluding|except|omitting|omit|without|other than)\s+(?:the\s+)?", text
    ):
        if re.search(r"\b(?:ko|को) $", text[: match.start()]):
            head = re.sub(r"\s+(?:ko|को) $", "", text[: match.start()])
            check(any(b == len(head) for _, b in literals), "filter")
            continue
        start = match.end()
        if _NULL.match(text, start):
            continue
        field_end = next((b for a, b, keys in fields if a == start and keys & options), None)
        if field_end is not None:
            candidate = re.match(r"\s+(?:(?:is|equals)\s+)?", text[field_end:])
            if not candidate or _NULL.match(text, field_end + candidate.end()):
                continue
            start = field_end + candidate.end()
        elif any(a == start for a, _, _ in fields):
            continue
        require_at(start, options)
        while True:
            end = max((b for a, b in literals if a == start), default=start)
            if end == start:
                break
            sep = re.match(r"\s*(?:, and|,|and|&|nor)\s+", text[end:])
            if not sep:
                break
            start = end + sep.end()
            if any(a == start for a, _, _ in fields) or re.match(
                r"(?:with|for|where|by|from|in|using|show|order|sort|group|regroup|then|exclude|excluding|except|only|also|keep|compare|remove|without|"
                r"(?:change|shift|move) (?:the )?(?:period|year|month|quarter|week|day|window))\b",
                text[start:],
            ):
                break
            require_at(start, options)


def verify_numeric_operands(text, fields, refs, literals, intervals, temporal):
    """Each stated condition needs its own value on the specified field.

    Scanning projected numbers alone cannot detect a missing bound, a
    malformed decimal or an unsupported field-to-field comparison.
    """
    for (_, end), pairs in literals.items():
        if not any(refs[k].type in NUMERIC for k, _ in pairs):
            continue
        tail = text[end:]
        check(
            not re.match(
                r"\s*(?:%|,\d|[<>≤≥=]|\b(?:percent|hundred|thousand|million|billion|lakhs?|crores?)\b|"
                r"(?:over|under|ge|le) not\b)",
                tail,
            ),
            "operand_conflict",
        )
        # A second threshold can omit its field, never its value.
        join = re.match(r"\s*(?:,|and\b|but\b)\s*", tail)
        if join and (more := _COMPARISON.match(tail, join.end())):
            position = len(text) - len(tail[more.end() :].lstrip())
            bound = _NUMBER.match(text, position)
            check(bound and bound.span() in literals, "operand_missing")
    for start, end, keys in fields:
        before = text[:start]
        after = text[end:].lstrip()
        condition = _CONDITION.search(before)
        null_target = re.sub(r"^(?:(?:is|was) )?(?:not |non[- ]?)?", "", after)
        if _NULL.match(null_target) or _NULL.match(re.sub(r"^(?:is|was) ", "", after)):
            continue  # null_evidence has already validated the exact field and polarity
        check(not condition or after.strip(" ?!.।॥"), "operand_missing")
        numeric = {k for k in keys if refs[k].type in NUMERIC}
        if not numeric:
            continue
        check(
            not re.match(r"(?:exceeding|less|more|has|greater|positive|negative|zero)\b", after)
            or _COMPARISON.match(after),
            "operand_missing",
        )
        op = _COMPARISON.match(after)
        if not (op or condition):
            continue
        rest = after[op.end() :].lstrip() if op else after
        pos = len(text) - len(rest)
        value = _NUMBER.match(text, pos)
        if (
            op
            and op[0] in {"between", "over"}
            and (
                value
                and value.span() in temporal
                or re.match(
                    r"(?:the |this |last |previous |current )*(?:year|month|week|quarter|day|period|time)\b",
                    rest,
                )
            )
        ):
            continue
        if not op and after.startswith("from "):
            value = _NUMBER.match(text, len(text) - len(after[5:].lstrip()))
            if value and value.span() in temporal:
                continue
            check(value and value.span() in intervals, "operand_missing")
        check(
            value and any(key in numeric for key, _ in literals.get(value.span(), ())), "operand_missing"
        )
        if op and op[0].endswith("between"):
            check(value.span() in intervals, "operand_missing")
        if re.search(r"\b" + _NEG + r"\s+(?:the )?$", before):
            check(operator(text[: value.start()], text[value.end() :]) == "ne", "operand_conflict")


def numeric_intervals(text, fields, numbers, temporal):
    """Bind both ends to the same nearby numeric field, independently of date spans."""
    values = {}
    for lower, upper in pairwise(_NUMBER.finditer(text)):
        if lower.span() in temporal or upper.span() in temporal:
            continue
        before = text[: lower.start()]
        connector = text[lower.end() : upper.start()].strip()
        between = re.search(r"\b(between|from)\s+$", before)
        if not between or (between[1], connector) not in {
            ("between", "and"),
            ("from", "to"),
            ("from", "through"),
        }:
            continue
        check(
            not re.search(r"\b(?:not|excluding|except|outside)\s+$", before[: between.start()]), "filter"
        )
        local = local_fields(text, fields, lower.start(), upper.end())
        candidates = nearest(local, lower.start(), upper.end(), numbers)
        check(len(candidates) == 1, "filter")
        key = next(iter(candidates))
        values[lower.span()] = (key, "ge")
        values[upper.span()] = (key, "le")
    return values


def value_spans(ctx, fragment, text, visible):
    """Keep the exact location of every approved bound label, including aliases."""
    refs = ctx.refs()
    literals = defaultdict(set)
    for v in ctx.values:
        if v.column not in visible:
            continue
        if refs[v.column].type in ("number", "integer"):
            continue
        for label in (v.label, *fragment.mentions.get(v.id, ())):
            for m in projected_matches(text, label, ctx, fragment, v.column):
                literals[m.span()].add((v.column, v.label))
    return literals


def postposed_exclusions(text, spans):
    """Bind a trailing exclusion to its adjacent list, never to an earlier clause."""
    excluded = set()
    markers = {
        hit.end()
        for hit in re.finditer(r"\bko except\b", text)
        if not any(a <= hit.start() and hit.end() <= b for a, b in spans)
    }
    for i, (_, b) in enumerate(spans):
        end = spans[i + 1][0] if i + 1 < len(spans) else len(text)
        tail = text[b:end]
        # Double negation and unrecognized commands are not positive filters.
        if re.match(r"\s+(?:ko|को|ka|का|ki|की|ke|के)\s+", tail) and re.search(
            rf"(?<!{WORD_CHAR})(?:mat|मत|na|न|not)(?!{WORD_CHAR})", tail
        ):
            raise Clarify("operand_conflict")
        if re.match(
            r"\s+(?:(?:ko|को|ke|के) )?(?:"
            r"(?:मत|mat|na|न)\s|"
            r"not (?:remove|except|exclude|hata\w*|chhod\w*|हटा|छोड़|बल्कि|balki)|"
            r"(?:remove|except|exclude|hata\w*|chhod\w*|हटा|छोड़) (?:not|मत|mat)|"
            r"(?:shaa?mil|शामिल|include) (?:not|मत|mat|na|न)|alag )",
            tail,
        ):
            raise Clarify("operand_conflict")
        suffix = re.match(r"\s+(?:ko|को) except\b", tail)
        if not suffix:
            continue
        markers.discard(b + suffix.end())
        rest = tail[suffix.end() :]
        more = i + 1 < len(spans)
        if more:
            # An adjacent member needs its own direction.
            check(
                rest.lstrip().startswith(",")
                or re.match(r"\s+(?:and|but|by|where|in|for|from|per)\b", rest),
                "operand_conflict",
            )
        else:
            check(not re.match(r"[\s,]*(?:and|but|then|for|in|where)\b", rest), "operand_missing")
        remainder = rest.strip(" ,.!?।॥")
        if remainder:
            check(
                re.match(
                    r"(?:and|but|by|where|in|for|from|per|show|group|then|count|dikhao|दिखाओ)\b",
                    remainder,
                ),
                "operand_conflict",
            )
            check(
                not re.search(r"\b(?:not|except|remove|include|exclude)\b", remainder),
                "operand_conflict",
            )
        j = i
        while j and re.fullmatch(r"\s*(?:and|,|, and|&)\s*", text[spans[j - 1][1] : spans[j][0]]):
            j -= 1
        head = text[spans[j - 1][1] if j else 0 : spans[j][0]]
        check(
            not re.search(r"\b(?:only|just|include|keep|not|except|exclude|without)\s+$", head),
            "operand_conflict",
        )
        excluded.update(spans[j : i + 1])
    check(not markers, "operand_missing")
    return excluded


def comparisons(text, literals, intervals):
    """Give each operand its own polarity, including a coordinated exclusion list."""
    prev = 0
    last = None
    items = sorted(literals, key=lambda t: (t[0], -t[1]))
    trailing = postposed_exclusions(text, items)
    for pos, (start, end) in enumerate(items):
        if start < prev:
            continue
        gap = text[prev:start]
        post = text[end : items[pos + 1][0] if pos + 1 < len(items) else None]
        op = (
            intervals[(start, end)][1]
            if (start, end) in intervals
            else operator(gap, post, another_operand=pos + 1 < len(items))
        )
        if (text[start:end] in {"empty", "blank"} and re.search(r"\bnon[- ]$", gap)) or suffix_negative(
            post
        ):
            check(operator(gap, "") == "eq", "operand_conflict")
            op = "ne"
        if last == "ne" and re.fullmatch(r"\s*(?:and|,|nor|, and|&)\s*", gap):
            op = "ne"
        if (start, end) in trailing:
            check(op in {"eq", "ne"} and operator(gap, "") == "eq", "operand_conflict")
            op = "ne"
        yield start, end, op
        prev = end
        last = op


def verify_predicates(ctx, fragment, p, raw):
    text = predicate_text(ctx, fragment, raw)
    refs = ctx.refs()
    prior = ctx.state if raw.follow_up else None
    selection = retained_selection(text, ctx, fragment)
    if selection != text:
        check(
            prior
            and prior.dimensions == p.dimensions
            and prior.grain == p.grain
            and (p.grain == "none" or prior.date == p.date),
            "grouping",
        )
        text = selection
    scope = {p.source, *(t for _, t, _ in ordered_links(p.source, p.links, refs))}
    fields = find_fields(text, names_for(ctx, fragment, scope))
    group_evidence(ctx, fragment, p, prior, text, fields)
    check(not fragment.ambiguous, "ambiguous")
    check_conjunction(ctx, p.filters, fragment.parameters)
    visible = {x.id for x in ctx.columns if x.table in scope and "filter" in x.roles}
    # A model-selected join path cannot erase the user's named operand on
    # another reachable source or silently decide between homonyms.
    for word, targets in fragment.member_targets.items():
        if not re.search(literal(cues(word)), text):
            continue
        check(visible & targets, "operand_missing")
        if targets - visible:
            all_fields = find_fields(text, names_for(ctx, fragment, {refs[k].table for k in targets}))
            for match in re.finditer(literal(cues(word)), text):
                nearby = local_fields(text, all_fields, *match.span())
                choice = nearest(nearby, *match.span(), targets)
                check(len(choice) == 1 and choice <= visible, "ambiguous")
    old = {(f.column, f.op, refs[f.value].label) for f in prior.filters if f.value} if prior else set()
    actual = {(f.column, f.op, refs[f.value].label) for f in p.filters if f.value}
    literals = value_spans(ctx, fragment, text, visible)
    verify_presence_target(text, fields, literals, p)
    null_evidence(ctx, fragment, p, prior, text, fields, scope)
    require_explicit_operands(ctx, fragment, raw, text, fields, literals, visible)
    # A filtered business metric has a predicate in its calculation. It cannot
    # account for a request to filter a different field or another measure.
    fixed = set()
    for m in p.measures:
        definition = fragment.metrics.get(m.ref, {})
        predicates = set()
        for group, op in (("where", "eq"), ("exclude", "ne")):
            for name, value in definition.get(group, {}).items():
                for item in ctx.columns:
                    if item.name == name and item.table == p.source:
                        predicates.add((item.id, op, value))
        fixed = predicates if m == p.measures[0] else fixed & predicates
    # Read numeric operands independently. Do not mistake a year or a rank limit for a threshold.
    numbers = {key for key in visible if refs[key].type in ("integer", "number")}
    temporal = calendar_numbers(text)
    intervals = numeric_intervals(text, fields, numbers, temporal)
    for m in _NUMBER.finditer(text):
        if m.span() in temporal:
            continue
        if m.span() in intervals:
            key, _ = intervals[m.span()]
            literals[m.span()].add((key, m.group()))
            continue
        before, after = text[: m.start()], text[m.end() :]
        if re.search(r"\b(?:top|bottom|first|last|which|best|worst)\s+$", before):
            continue
        op = operator(before, after)
        adjacent = [
            (start, end, keys)
            for start, end, keys in fields
            if keys & numbers
            and 0 <= m.start() - end <= 24
            and not re.search(
                r"\b(?:in|year|from|during|since|for|until|through)\b", text[end : m.start()]
            )
        ]
        if (
            op == "eq"
            and not adjacent
            and not re.search(r"(?:=|\b(?:equal to|equals|exactly))\s*$", before)
        ):
            continue
        if (
            len(m.group()) == 4
            and op == "eq"
            and not re.search(r"(?:=|\b(?:equal to|equals|exactly))\s*$", before)
        ):
            continue
        nearby = local_fields(text, fields, *m.span())
        keys = nearest(nearby or fields, *m.span(), numbers, default=True)
        check(len(keys) == 1, "filter")
        literals[m.span()].add((next(iter(keys)), m.group()))
    if raw.edit not in {"clear", "exclude_first"}:
        verify_numeric_operands(text, fields, refs, literals, intervals, temporal)
        verify_selection_targets(ctx, fragment, p, text, fields, literals, scope)
    if literals or actual or any(not f.value for f in p.filters):
        check(
            not re.search(
                r"\b(?:or|either|unless)\b(?!\s+equal to)",
                mask_literal_operators(text, ctx, fragment, p.filters),
            ),
            "filter",
        )
    expected = set()
    for start, end, op in comparisons(text, literals, intervals):
        options = literals[(start, end)]
        local = local_fields(text, fields, start, end)
        # A field can precede or qualify a text label. Check both sides
        # independently, so a contradictory qualifier cannot broaden a match.
        types = {refs[key].type for key, _ in options}
        for a, b, ids in local:
            before_value = b <= start and re.fullmatch(
                r"""\s*(?:(?:is|equals|of|not|equal to|is not|=|!=|<>)\s*)?["'“‘]?""", text[b:start]
            )
            after_value = "text" in types and a >= end and re.fullmatch(r"""["'”’]?\s+""", text[end:a])
            if before_value or after_value:
                explicit = {k for k in ids & visible if refs[k].type in types}
                if explicit:
                    options = {pair for pair in options if pair[0] in explicit}
        if len(options) > 1:
            candidates = nearest(local, start, end, {key for key, _ in options})
            options = {pair for pair in options if pair[0] in candidates}
        check(len(options) == 1, "ambiguous")
        key, label = next(iter(options))
        expected.add((key, op, label))
    check(expected <= actual | fixed, "filter_missing")
    check(actual <= expected | old or raw.edit == "exclude_first" and not raw.filters, "filter_extra")
    if old and raw.edit == "replace":
        for key, op, value in old - actual:
            # Replacing an equality with a different explicit value is unambiguous.
            # Replacing a range or a list of exclusions requires an explicit change.
            check(
                op == "eq"
                and any(k == key and how == "eq" for k, how, _ in expected)
                or re.search(r"\b(?:replace|instead|change|reset|switch|rather than)\b", text),
                "filter",
            )
    for k, op, value in fixed:
        for key, how, label in actual:
            if key == k:
                check(
                    not (
                        how == op == "eq"
                        and label != value
                        or {how, op} == {"eq", "ne"}
                        and value == label
                    ),
                    "filter",
                )
