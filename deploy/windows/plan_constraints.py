"""Independent, bounded lexical evidence for the dynamic planner.

Only the current question and authorized aliases participate. This module cannot
resolve new entities, grant an operation, execute SQL or write accepted state.
"""
from dataclasses import dataclass
import re

from .plan_labels import (AGGREGATION, BOUNDARY, COUNT, DECIMAL, DISTINCT, GROUP, INCLUDE, INTERVAL, LIST, NEGATIVE,
                          OPERATOR, SUFFIX_INCLUDE, SUFFIX_NEGATIVE,
                          after, before, cohort, comparison, fields, folded, group_fields, has, mentions,
                          measure_delta, measure_hits, operator_hits, phrase,
                          ranked_change, ranking as requested_ranking, selection, source_clause, suffix_bound, table_terms)
from .plan_periods import MONTH, POINT, calendar_window, calendar_years, time_signal
from .proposal import require

RESET = (r"new (?:analysis|question|dataset|topic|report)|start (?:over|fresh)|reset (?:context|everything)|"
         r"independent(?:ly)?|switch (?:to|domains?)|naya (?:sawal|analysis)|नया (?:सवाल|विश्लेषण)")
REFERENCE = (r"same|those|them|that|these|it|previous (?:analysis|result|filters?)|remaining|as before|"
             r"instead|keep|unchanged|what about|ki jagah|ke badle|how about|also|wahi|wohi|us(?:i|ko|me|mein)|"
             r"baaki|unhi|वही|उसी|उसमें|उनमें|बाकी|इसे|इन्हें|पिछले परिणाम|की जगह|की बजाय")
ACTION = (r"add|remove|omit|exclude|restrict|filter|narrow|change|swap|replace|only|limit|"
          r"sirf|keval|hatao|hata|badlo|rakho|सिर्फ|केवल|हटाएँ|हटाओ|रखें|बदलें|छोड़कर")
MISSING = r"missing|lacks?|absent|unknown|null|unrecorded|bina|gayab|darj nahi|गायब|अनुपलब्ध|मान नहीं|दर्ज नहीं"
PRESENT = r"populated|present|recorded|non[ -]?null|not null|maujood|दर्ज|भरे हुए|उपलब्ध"
DISJUNCTION = r"or|either|ya|या|अथवा"
SORT = r"sort|sorted|order|ordered|ascending|descending|क्रम|chhote se|bade se"


def inconsistent(conditions):
    """Compare aliases for identity only. Label ordering is not database ordering."""
    relation = {"lt": 1, "eq": 2, "gt": 4, "le": 3, "ge": 6, "ne": 5}
    equal, choices = {}, {}
    terms = set(conditions)
    for field, op, value in terms:
        if op == "is_null" and any(col == field and test != op for col, test, _ in terms):
            return True
        if op == "eq" and equal.setdefault(field, value) != value:
            return True
        if op in relation:
            key = (field, value)
            choices[key] = choices.get(key, 7) & relation[op]
            if not choices[key]:
                return True
    return False


# "Minimum A for X" does not bind X to A. Only an explicit comparator
# adjacent to an attribute provides independent evidence for that link.
ATTRIBUTE_COMPARISON = (r"(?:(?:is|was|are|were) )?(?:is|equals?|equal to|"
                        r"is not|not equal to|does not equal|named|called|set to|:|"
                        + "|".join(words for op, words, _ in OPERATOR if op in {"ge", "le", "gt", "lt"})
                        + r"|==?|!=|<>|≠|[<>]=?|[≥≤])")


OPERAND_CUE = rf"(?:{NEGATIVE})|for|with|where|in|from|only|just|include|including|sirf|keval|सिर्फ|केवल"
SYNTAX = re.compile("|".join((INCLUDE, NEGATIVE, SUFFIX_INCLUDE, GROUP, LIST, COUNT, DISTINCT, DISJUNCTION,
                              *AGGREGATION.values(), r"and|number|please|plus|where|top|bottom|by|year|month|day")))


VALUE_LIST = rf"(?:{LIST}|\s+plus\s+)"


def exclusion_field(text, names, qualified, offset, scope):
    """A final reserved word may name one more member of the same explicit exclusion."""
    field = None
    for a, b, ids in reversed(names):
        if not re.fullmatch(LIST, text[b:offset]) or len(ids) != 1:
            break
        current = scope.values[ids[0]]["column"]
        if field and field != current:
            break
        if a in qualified:
            return current if qualified[a][1] == "ne" else None
        if before(NEGATIVE, text[:a]):
            return current
        field, offset = current, a
    return None


ORDERED = {"lt", "le", "gt", "ge"}


def second_bound(bridge, suffix):
    """An omitted field in a pair of bounds inherits the first operand's field."""
    link = re.fullmatch(r"(?:(?:and|aur|और) |, *)(.*)", bridge.strip())
    if link and re.fullmatch(ATTRIBUTE_COMPARISON, link[1]):
        return comparison(link[1], "")
    first = re.fullmatch(r"(.+) (?:and|aur|और)", bridge.strip())
    if first and suffix_bound(first[1], entire=True):
        return suffix_bound(suffix)
    return None


def value_occurrences(text, scope, years, hits):
    """Qualify projected aliases by one adjacent field, never by catalogue order."""
    date_spans = [m.span() for m in (*years, *POINT.finditer(text))]
    names, qualified = [], {}
    for a, b, ids in mentions(text, scope.values, "label"):
        if any(left <= a and b <= right for left, right in date_spans):
            continue
        quoted = a and b < len(text) and (text[a-1], text[b]) in (
            ('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"))
        if quoted:
            a, b = a - 1, b + 1
        elif SYNTAX.fullmatch(text[a:b]):
            # Saved aliases may also occur as prepositions or operators.
            # Treat them as members only in an explicit comparison or a
            # continuation of the same projected exclusion.
            rest = text[b:].strip(" .?!।॥")
            if rest and not after(r"and|by|aur|और|in|for|where|with", rest):
                continue
            col = exclusion_field(text, names, qualified, a, scope)
            if col:
                ids = [key for key in ids if scope.values[key]["column"] == col]
            elif not before(r"equals?|equal to|is", text[:a]) and not text[:a].rstrip().endswith("="):
                continue
        prior = next((h for h in reversed(hits) if h[1] <= a), None)
        following = next((h for h in hits if h[0] >= b), None)
        field = None
        if prior and not prior[3]:
            start, end, _, _ = prior
            outer = before(rf"(?:{NEGATIVE})(?: the)?", text[:start])
            gap = text[end:a].strip()
            suffix = suffix_bound(text[b:])
            if suffix and gap in ("", "is", "was", "are", "were"):
                field, op = prior, suffix
                if outer:
                    ids = []
            elif re.fullmatch(ATTRIBUTE_COMPARISON, gap):
                field, op = prior, comparison(gap, "") or "eq"
                if outer:
                    if op != "eq":
                        ids = []  # A negated comparison needs clarification.
                    op = "ne"
            elif not gap and before(rf"(?:{OPERAND_CUE})(?: the)?", text[:start]):
                field, op = prior, "ne" if outer else "eq"
        if not field and names:
            left, right, prior_ids = names[-1]
            carry = second_bound(text[right:a], text[b:])
            if (carry in ORDERED and left in qualified and qualified[left][1] in ORDERED
                    and len(prior_ids) == 1):
                column = scope.values[prior_ids[0]]["column"]
                ids = [key for key in ids if scope.values[key]["column"] == column]
                qualified[a] = (qualified[left][0], carry)
        if (following and not following[3] and not text[b:following[0]].strip()
                and (field or before(rf"(?:{OPERAND_CUE})(?: the)?", text[:a]))):
            if field:
                ids = []  # Conflicting qualifiers cannot resolve one another.
            field, op = following, "ne" if before(rf"(?:{NEGATIVE})(?: the)?", text[:a]) else "eq"
        if field:
            ids = [key for key in ids if scope.values[key]["column"] in field[2]]
            qualified[a] = field[0], op
        names.append((a, b, ids))
    return names, qualified


def incomplete_threshold(text, scope, hits, names, qualified):
    """Require an authorized whole numeric operand for each explicit bound."""
    linked = {start for start, _ in qualified.values()}
    for start, end, ids, short in hits:
        if short or start in linked or not any(scope.columns[c]["type"] in ("integer", "number") for c in ids):
            continue
        tail = text[end:].lstrip()
        if after(rf"{ATTRIBUTE_COMPARISON}|exceeds?|exceeding", tail):
            if after(rf"(?:(?:is|was|are|were) )?(?:{MISSING_CUE}|{PRESENT_CUE})", tail):
                continue
            if after(r"over", tail) and time_signal(scope, tail):
                continue
            return True
    for a, b, ids in names:
        if not any(scope.columns[scope.values[v]["column"]]["type"] in ("integer", "number") for v in ids):
            continue
        if not re.fullmatch(DECIMAL, text[a:b]):
            continue
        if (re.search(r"[+\-−]$|[0-9][.,]$", text[:a]) or re.match(r"[.,][0-9]|\s*%", text[b:])
                or after(r"percent|hundred|thousand|million|billion|lakhs?|crores?", text[b:])):
            return True
    return False


def retained_frame(text, hits, names, state):
    """Remove only a whole retention clause, checked against the accepted grouping."""
    if not state or len(names) != 1:
        return text, False
    # Mask projected fields without changing any lexical offsets.
    masked = list(text)
    for i, j, _, short in hits:
        if not short:
            masked[i:j] = "\0" * (j-i)
    directive = (r"(?:(?:keep(?:ing)?|retain(?:ing)?|preserv(?:e|ing)|maintain(?:ing)?) (?:it )?"
                 r"(?:the )?(?:(?:same|existing|current|previous) )?|(?:with|using) (?:the )?(?:same|existing) )"
                 r"(?:(\0+) )?(?:grouping|split|breakdown|groups|grouped)(?: by (\0+))?")
    phrase_text = "".join(masked)
    connector = r"(?:[,;] *(?:and )?| (?:and|but|while) )"
    a, b, _ = names[0]
    match = re.match(directive + connector, phrase_text[:a])
    if not match:
        tail = re.compile(r"(?:" + connector + r"| (?=with |using ))" + directive + r"[ .?!।॥]*$")
        match = tail.search(phrase_text, b)
    if not match:
        return text, False
    dims = state["dimensions"]
    if not dims and state["grain"] == "none":
        return text, True
    for slot in (1, 2):
        if match[slot] and not any((i, j) == match.span(slot) and len(ids) == 1 and ids[0] in dims
                                   for i, j, ids, _ in hits):
            return text, True
    start, end = match.span()
    return text[:start] + " " * (end-start) + text[end:], False


def interval_operators(text, hits, scope, years):
    """Bind an explicit two-sided numeric range to one field, never to arbitrary labels."""
    result = {}
    for match in INTERVAL.finditer(text):
        if any(match.start() <= y.start() < match.end() for y in years):
            continue
        fields = [keys for _, end, keys, short in hits if not short and end <= match.start()
                  and text[end:match.start()].strip() in ("", "is", "is not", "not", "outside")]
        if not fields:
            continue
        if (len(fields[0]) != 1 or before("is not|not|outside", text[:match.start()])
                or (match[1] == "between") != (match[3] == "and")):
            return None
        column, = fields[0]
        if scope.columns[column]["type"] not in {"number", "integer"}:
            return None
        for group, op in ((2, "ge"), (4, "le")):
            keys = [v for v, row in scope.values.items()
                    if row["column"] == column and folded(row["label"]) == match[group]]
            if len(keys) != 1:
                return None
            result[match.span(group)] = (column, op, keys[0])
    return result


def predicates(text, scope, found, intervals, qualified):
    # No interpolation of names in the system prompt. Only request-scoped aliases leave this pass.
    if intervals is None or set(intervals) - {(a, b) for a, b, _ in found}:
        return (), True, False
    if not found:
        return (), False, False
    if len(found) > 12 or any(not ids for _, _, ids in found):
        return (), True, False
    clauses = []
    # An old value named solely as the operand of a replacement is not an
    # additional equality. Bind the direction only against the accepted state.
    previous = scope.context["state"]
    replacements = {}
    if previous:
        prior = {(f["column"], f["value"]) for f in previous["filters"] if f["op"] == "eq"}
        for i, (_, end, left) in enumerate(found[:-1]):
            start, _, right = found[i + 1]
            if len(left) != 1 or len(right) != 1:
                continue
            bridge = text[end:start].strip()
            old, fresh = i, i + 1
            if bridge in {"instead of", "in place of", "rather than"}:
                old, fresh = fresh, old
            elif bridge not in {"ki jagah", "की जगह", "की बजाय", "ke badle", "के बदले", "ko badal kar",
                                "with", "to"}:
                continue
            elif bridge in {"with", "to"} and not has(r"change|replace|swap|switch|from", text[:end]):
                continue
            a, b = found[old][2][0], found[fresh][2][0]
            col = scope.values[a]["column"]
            if a != b and col == scope.values[b]["column"] and (col, a) in prior:
                replacements[old] = None
                replacements[fresh] = (col, "eq", b)
    for i, (a, b, aliases) in enumerate(found):
        if (a, b) in intervals:
            clauses.append(intervals[a, b])
            continue
        if i in replacements:
            if replacements[i]:
                clauses.append(replacements[i])
            continue
        gap = text[found[i-1][1] if i else 0:a]
        tail = text[b:found[i+1][0] if i+1 < len(found) else None]
        if len(aliases) != 1:
            # Leave ambiguous names to entity resolution. Do not choose by list order.
            if a in qualified or comparison(gap, tail):
                return (), True, False
            continue
        alias, = aliases
        row = scope.values[alias]
        col = row["column"]
        op = comparison(gap, tail)
        if a in qualified:
            field, expected = qualified[a]
            outer = before(rf"(?:{NEGATIVE})(?: the)?", text[:field])
            if op and expected != op and not (outer and expected == "ne" and op == "eq"):
                return (), True, False
            op = expected
        if (op == "eq" and scope.columns[col]["type"] in ("number", "integer", "date", "timestamp")
                and not has(re.escape(folded(scope.columns[col]["name"])), gap + " " + tail)
                and not gap.rstrip().endswith("=")):
            op = None
        joined = i and re.fullmatch(VALUE_LIST, gap)
        if (not op and joined and clauses and clauses[-1][2] in found[i-1][2]
                and clauses[-1][1] in {"eq", "ne"}
                and (clauses[-1][1] == "ne" or scope.columns[col]["type"] == "text")):
            op = clauses[-1][1]
        if joined and ((op == "ne" and after(SUFFIX_NEGATIVE, tail))
                       or (op == "eq" and after(SUFFIX_INCLUDE, tail))):
            # Bind unmarked items to the final postposition, preserving mention order.
            previous_items = []
            for n in reversed(range(i)):
                _, end, ids = found[n]
                if len(ids) != 1 or not re.fullmatch(VALUE_LIST, text[end:found[n+1][0]]):
                    break
                key = ids[0]
                field = scope.values[key]["column"]
                if any(k == key for _, _, k in clauses) or (op == "eq" and scope.columns[field]["type"] != "text"):
                    break
                previous_items.append((field, op, key))
            clauses.extend(reversed(previous_items))
        if op:
            clauses.append((col, op, alias))
    return tuple(dict.fromkeys(clauses)), len(found) > 1 and has(DISJUNCTION, text), len(replacements) // 2


# A value edit needs one operand from this request. History and descriptions
# cannot supply an operand. Treat a partly resolved list as ambiguous.
EDIT_WORDS = frozenset((
    "now then and but please show keep use give me too the results rows those these that this them it same also add "
    "for of in with from to on where is equals equal filter limit restrict narrow switch change instead "
    "what how about only just include including except exclude excluding without skip omit not leave out "
    "sirf keval ko ab rakho dikhao ke liye me mein nahi hatao chhod chhodkar kar do se ussi wahi grouping table "
    "उसी नतीजे में "
    "अब सिर्फ केवल को रखें रखो दिखाओ के लिए में नहीं छोड़कर हटाओ हटा कर दें"
).split())
TIGHTEN = r"only|just|except|exclude|excluding|skip|omit|restrict|narrow|filter to|what about|how about|sirf|सिर्फ|केवल"


def single_change(scope, text, hits, names):
    """Constrain short text edits to a unique projected field on the accepted join path."""
    state = scope.context["state"]
    marked = has(TIGHTEN, text)
    if not names:
        if marked and not has(r"clear|remove|reset|filters?|all|unfiltered|date|group|sort", text):
            return None, "hold"
        return None, None
    if len(names) != 1:
        return None, None
    (a, b, aliases), = names
    label = folded(scope.values[aliases[0]]["label"]) if aliases else text[a:b]
    if not any(ch.isalpha() for ch in label):
        return None, None
    left, right = text[:a], text[b:]
    following = next((h for h in hits if h[0] >= b), None)
    if (following and not following[3] and not text[b:following[0]].strip()
            and before(rf"(?:{OPERAND_CUE})(?: the)?", left)):
        aliases = [k for k in aliases if scope.values[k]["column"] in following[2]]
        right = text[following[1]:]
    attributes = [(i, j, keys) for i, j, keys, short in hits if not short and j <= a]
    if len(attributes) > 1:
        return None, None
    if attributes:
        i, j, keys = attributes[0]
        # An explicit request to keep a prior field before adding another
        # predicate does not qualify the operand of the second clause.
        prior = set(state["dimensions"]) | {f["column"] for f in state["filters"]} if state else set()
        split = re.match(r"(?: (?:results|rows|filters?))? (?:but|and) ", left[j:])
        if split and has(r"retain|keep|preserve", left[:i]):
            if len(keys) != 1 or keys[0] not in prior:
                return None, "hold"
            left = left[j + split.end():]
        else:
            aliases = [k for k in aliases if scope.values[k]["column"] in keys]
            left = left[:i] + " " + left[j:]
    left = re.sub(r"\b(?:do not|don['’]t) (?:show|include|keep)\b", "exclude", left)
    rest = " ".join((left + " " + right).split()).strip(" .,?:।॥")
    if re.search(r"\b(?:not only|not excluding|do not exclude|don['’]t exclude)\b", rest):
        return None, "hold"
    words = set(re.sub(r"!=|<>|≠|==?|[,!?“”‘’\"']", " ", rest).split())
    if words - EDIT_WORDS:
        return None, "hold" if marked else None
    if (not state or len(aliases) != 1 or label in EDIT_WORDS
            or any(i < b and a < j for i, j, _, _ in hits)
            or list(mentions(label, scope.metrics)) or list(mentions(label, scope.tables))):
        return None, "hold"
    alias, = aliases
    column = scope.values[alias]["column"]
    if scope.columns[column]["type"] != "text":
        return None, None
    linked = scope.graph(state["source"], state["links"])
    if scope.columns[column]["table"] not in linked:
        return None, "hold"
    tail = right.strip(" .,!?:।॥“”‘’\"'")
    if tail and not re.fullmatch(r"only|instead|please|too|nahi|नहीं|rakho|रखें|dikhao|दिखाओ|"
                                 + SUFFIX_INCLUDE + "|" + SUFFIX_NEGATIVE, tail):
        return None, "hold"
    negative = re.findall(phrase(r"skip|omit|leave out|except|exclude|excluding|without|not|nahi|नहीं|"
                                 + SUFFIX_NEGATIVE) + r"|!=|<>|≠", rest)
    if len(negative) > 1 or (negative and words & {"only", "just", "keep", "include", "सिर्फ", "sirf"}):
        return None, "hold"
    op = "ne" if negative else "eq"
    old = [(f["op"], f["value"]) for f in state["filters"] if f["column"] == column]
    if words & {"switch", "change", "instead"} and (len(old) != 1 or old[0][0] != "eq" or op != "eq"):
        return None, "hold"
    replace = (op == "eq" and len(old) == 1 and old[0][0] == "eq" and old[0][1] != alias
               and not words & {"also", "add", "same"})
    if op == "eq" and old and not replace and ("eq", alias) not in old:
        return None, "hold"
    return (column, op, alias), "replace" if replace else "add"


@dataclass(frozen=True)
class Evidence:
    follow: bool | None
    required: tuple
    grouped: tuple
    count: tuple | None
    blocked: bool
    exact_filters: bool
    simple_aggregate: bool
    keep_measure: bool
    period: tuple | None
    ranking: tuple | None
    neutral_order: bool
    period_edit: bool
    untimed: bool
    filter_edit: str | None
    measures: tuple
    exact_groups: bool
    grain: str | None
    group_edit: bool
    drill: bool
    retain: bool
    rank_edit: bool
    plain: bool
    change: str | None
    exclude_first: bool
    value_edit: bool
    measure_edit: bool
    aggregate: str | None
    source: str | None

    def describe(self):
        result = {}
        if self.source:
            result["source"] = self.source
        if self.follow is not None:
            result["follow_up"] = self.follow
        if self.required:
            result["required_filters"] = self.required
        if self.grouped:
            result["required_groups"] = self.grouped
        if self.count:
            result["count_target"] = self.count
        if self.measures:
            result["measure_pairs"] = self.measures
        elif self.keep_measure:
            result["keep_prior_measure"] = True
        if self.aggregate:
            result["aggregate"] = self.aggregate
        if self.period:
            result["calendar_bounds"] = self.period
        if self.ranking:
            result["rank_limit"] = self.ranking
        if self.filter_edit:
            result["edit"] = self.filter_edit
        if self.grain:
            result["grain"] = self.grain
        if self.retain:
            result["rank"] = "same"
        if self.change:
            result["calculation"] = self.change
        if self.exclude_first:
            result["edit"] = "exclude_first"
        return result

    def check(self, plan, base, prior=None):
        """Constrain only executable proposals. Clarification and refusal remain possible."""
        require(not self.blocked and (self.follow is None or plan["follow_up"] == self.follow), "invalid_plan_edit")
        require(not self.source or base == self.source, "invalid_plan_scope")
        if self.period:
            require(tuple(plan[k] for k in ("date", "start", "end_exclusive", "comparison")) == self.period,
                    "invalid_plan_date")
        if self.period or self.grain:
            require(plan["grain"] == (self.grain or "none"), "invalid_plan_date")
        if self.untimed:
            require(not any(plan[k] for k in ("date", "start", "end_exclusive"))
                    and plan["grain"] == plan["comparison"] == "none", "invalid_plan_date")
        if self.filter_edit:
            require(plan["follow_up"] and plan["edit"] == self.filter_edit, "invalid_plan_edit")
        if self.value_edit or self.measure_edit:
            require((not plan["measures"] if self.value_edit else plan["edit"] == "inherit" and not plan["filters"])
                    and prior and plan["chart"] == "auto" and not plan["dimensions"] and not plan["links"]
                    and not any(plan[k] for k in ("date", "start", "end_exclusive"))
                    and plan["rank"] == plan["comparison"] == plan["grain"] == plan["calculation"] == "none"
                    and plan["order"] == "auto", "invalid_plan_edit")
        if self.simple_aggregate:
            require(plan["rank"] == "none", "invalid_plan_edit")
        if self.ranking:
            side, limit = self.ranking
            require((plan["rank"], plan["limit"]) == self.ranking and
                    plan["order"] in {"auto", "asc" if side == "bottom" else "desc"}, "invalid_plan_edit")
        if self.keep_measure:
            require(prior and (not plan["measures"] or plan["measures"] == prior["measures"]), "invalid_plan_metric")
        if self.retain:
            require(plan["follow_up"] and plan["rank"] == "same", "invalid_plan_edit")
        if self.plain:
            require(plan["calculation"] == "none", "invalid_plan_edit")
        if self.change:
            require(plan["calculation"] == self.change and plan["comparison"] != "none", "invalid_plan_metric")
        if self.exclude_first:
            require(plan["edit"] == "exclude_first" and plan["rank"] == "none" and plan["order"] == "auto",
                    "invalid_plan_edit")
        if self.rank_edit or self.exclude_first:
            require(prior and (self.exclude_first or plan["edit"] == "inherit")
                    and not plan["filters"] and not plan["dimensions"]
                    and not any(plan[k] for k in ("date", "start", "end_exclusive"))
                    and plan["grain"] == plan["comparison"] == "none", "invalid_plan_edit")
        if self.period_edit or self.group_edit:
            require(prior and plan["edit"] == (self.filter_edit or "inherit")
                    and (self.required or not plan["filters"])
                    and plan["order"] == "auto" and plan["rank"] == ("same" if self.retain else "none")
                    and plan["calculation"] == ("drill" if self.drill else "none"), "invalid_plan_edit")
        if self.period_edit and not self.group_edit:
            require(not plan["dimensions"] or plan["dimensions"] == prior["dimensions"], "invalid_plan_edit")
        if self.group_edit and not self.period:
            require(not any(plan[k] for k in ("date", "start", "end_exclusive")) and plan["grain"] == "none"
                    and plan["comparison"] == "none", "invalid_plan_date")
        seen = {(x["column"], x["op"], x["value"]) for x in plan["filters"]}
        require(set(self.required) <= seen and set(self.grouped) <= set(plan["dimensions"]), "invalid_plan_edit")
        if self.exact_filters or self.value_edit:
            require(set(self.required) == seen, "invalid_plan_edit")
        if self.exact_groups:
            require(set(self.grouped) == set(plan["dimensions"]), "invalid_plan_edit")
        if self.measures:
            require(tuple((m["ref"], m["aggregate"]) for m in plan["measures"]) == self.measures,
                    "invalid_plan_metric")
        elif self.aggregate:
            require(len(plan["measures"]) == 1 and plan["measures"][0]["aggregate"] == self.aggregate,
                    "invalid_plan_metric")
        elif len(plan["measures"]) > 1:
            require(prior and plan["measures"] == prior["measures"], "invalid_plan_metric")
        if self.count:
            col, op = self.count
            require(plan["measures"] == [{"ref": col or base, "aggregate": op}] and plan["calculation"] != "nulls",
                    "invalid_plan_metric")
        if prior and plan["edit"] in {"add", "replace"}:
            seen = effective_filters(prior, seen, plan["edit"])
        require(len(seen) <= 6 and not inconsistent(seen), "invalid_plan_edit")


def effective_filters(state, proposed, action):
    """A replacement removes conditions on its own fields only. Never mutate accepted state."""
    removed = {field for field, _, _ in proposed} if action == "replace" else set()
    return set(proposed) | {(f["column"], f["op"], f["value"]) for f in state["filters"]
                            if f["column"] not in removed}


def filter_edit(state, text, values, replacing):
    if replacing:
        return "replace"
    if not values:
        return None
    old = {item["column"] for item in state["filters"]}
    if (not old.intersection(field for field, _, _ in values)
            or has(r"also|keep|and exclude|add|retain|as well|too|bhi|भी|और जोड़ें", text)
            or all(op == "ne" for _, op, _ in values)):
        return "add"
    return None


EMPTY = r"empty|blank|खाली|khali"
ROW_NAME = r"rows?|records?|पंक्तियों|पंक्तियाँ"
# A multiword negation takes precedence over its parts.
MISSING_CUE = rf"not present|not populated|not recorded|not available|{MISSING}|nulls"
PRESENT_CUE = rf"not missing|not absent|{PRESENT}"


def unresolved_target(scope, text, names, hits, metrics):
    """Do not execute a partial selection or silently drop an unprojected grouping."""
    if has(r"unless|except when|not in", text) or names and has(DISJUNCTION, text):
        return True
    targets = {a for a, *_ in (*names, *hits, *metrics)}
    # A noun after a selection marker can be a relation, a calendar
    # expression, an analytical operation or an actual projected member.
    for row in scope.tables.values():
        for term in table_terms(row):
            targets.update(m.start() for m in re.finditer(phrase(re.escape(term)), text))
    cues = phrase(r"for|in|within|from|where|with|by|and not") + r" (?:the )?"
    syntax = rf"(?:{MISSING_CUE}|{PRESENT_CUE}|{EMPTY}|{COUNT}|{GROUP}|{ROW_NAME}|{SYNTAX.pattern}|"
    syntax += r"all|same|those|these|remaining|both|this|prior|each|every|each of|current|a|an|the)"
    spans = (*names, *hits, *metrics)
    for cue in re.finditer(cues, text):
        if cue.end() in targets or any(i <= cue.start() < j for i, j, *_ in spans):
            continue
        right = text[cue.end():]
        if cue[0] == "and not ":
            bounds = ("not " + text[cue.end():a].strip() for a, _, _ in names if a >= cue.end())
            if any(re.fullmatch(ATTRIBUTE_COMPARISON, part) and comparison(part, "") in ORDERED for part in bounds):
                continue
        if scope.context["state"] and after(REFERENCE, right):
            continue
        if re.match(BOUNDARY, right) and not after(syntax, right):
            # Do not use a later, unrelated date to satisfy this operand.
            head = re.split(r",| " + phrase(r"and|or|by|for|in|where|with"), right, maxsplit=1)[0]
            if not time_signal(scope, head):
                return True
    return False


PERIOD_CHANGE = r"(?:change|shift|move|replace|switch|update) (?:the )?(?:calendar )?(?:year|month|quarter|week|day|period|window|date range)"


def incomplete_members(text, hits, names, metrics, qualified, *, period=None):
    """Hold a partial value list or an explicit comparison without its operand.

    Public names are data. Ignore connectors and polarity words inside them.
    A second predicate may be a field test, a projected value or a nullness test.
    """
    masked = list(text)
    anchors = set()
    for a, b, *_ in (*names, *metrics, *hits):
        anchors.add(a)
        masked[a:b] = " " * (b - a)
    outside = "".join(masked)
    if has(r"(?:don['’]t|do not|not|without) (?:only|except|skip|exclud(?:e|ed|ing)|omit|ignore|not)", outside):
        return True
    labels = {a for a, _, _ in names}
    fields_with_value = {a for a, _ in qualified.values()}
    carried = [(b, c) for (a, b, _), (c, _, _) in zip(names, names[1:])
               if a in qualified and c in qualified and qualified[a][0] == qualified[c][0]
               and qualified[a][1] in ORDERED and qualified[c][1] in ORDERED]
    # An explicit comparison sign must bind to a projected field. Do not
    # reinterpret an unavailable field as the owner of a known value.
    for sign in re.finditer(r"[<>=≠≥≤!]+", outside):
        if any(b <= sign.start() < c for b, c in carried):
            continue
        if sign.group() != "!" and not any(a in fields_with_value and b <= sign.start()
                                           and text[b:sign.start()].strip() in ("", "is", "was", "are", "were")
                                           for a, b, *_ in hits):
            return True
    for a, b, _, short in hits:
        if short or a in fields_with_value or any(i <= a and b <= j for i, j, _ in names):
            continue
        suffix = text[b:].lstrip()
        if re.match(r"^(?::|(?:set to|equals?|equal to|is|does not equal) )", suffix):
            if not after(rf"(?:is )?(?:{MISSING_CUE}|{PRESENT_CUE}|{EMPTY})", suffix):
                return True
        member_slot = before(r"for|in|with|where", text[:a]) or any(
            j <= a and re.fullmatch(LIST, text[j:a]) for _, j, _ in names)
        if (suffix and member_slot
                and not after(rf"(?:{MISSING_CUE}|{PRESENT_CUE}|{EMPTY})|by|per|filter|in|between|from|"
                              r"except|excluding|not|and|where|is|for|above|below|over|under", suffix)
                and re.match(BOUNDARY, suffix)):
            return True
    for m in re.finditer(r"""(?<!\w)(?:"[^"]*"|'[^']*'|“[^”]*”|‘[^’]*’)(?!\w)""", text):
        if m.start() not in labels and not any(a == m.start()+1 and b == m.end()-1 for a, b, *_ in (*hits, *metrics)):
            return True
    for cue in re.finditer(phrase(r"except(?: for)?|skip|leave out|exclud(?:e|ing)|omit|without|ignor(?:e|ing)|but not")
                           + r"(?: (?:both|all|the))? *", text):
        if any(a <= cue.start() < b for a, b, _ in names):
            continue
        if cue.end() in labels | fields_with_value:
            continue
        if not names and after(rf"the|first|largest|highest|top|{MISSING_CUE}|{PRESENT_CUE}", text[cue.end():]):
            continue
        return True
    for _, end, _ in names:
        connection = re.match(r"\s*(?:, *|(?:and|aur|और|&) +)(?:(?:and|aur|और) +)?", text[end:])
        if not connection or any(b == end for b, _ in carried):
            continue
        other = end + connection.end()
        if period and after(PERIOD_CHANGE, text[other:]):
            continue
        if other not in anchors and not after(
                rf"(?:{NEGATIVE})|but|with|for|in|by|where|{MISSING_CUE}|{PRESENT_CUE}|"
                r"(?:group|order|sort|rank)(?:ed)? by|(?:retain|keep|preserve|show|find|calculate|display|retaining|keeping|preserving)",
                text[other:]):
            return True
    return False


def null_bindings(text, scope, hits, names, values, *, rows):
    """A nullness cue belongs to a local field. Never infer an empty string from a null."""
    conditions, populated = [], []
    covered = [(a, b) for a, b, ids in names if any(value in ids for _, _, value in values)]
    matches = list(re.finditer(phrase(rf"{MISSING_CUE}|{PRESENT_CUE}|{EMPTY}"), text))
    for signal in matches:
        start, end = signal.span()
        if (has(DISTINCT, text) and has(COUNT, text) and re.fullmatch(PRESENT_CUE, signal.group())
                and not has(r"where|whose|with|when", text[:start])):
            # Descriptive distinct counts already exclude nulls.
            continue
        if signal.group() == "recorded" and not (has(COUNT, text) or before("is|was|are|were", text[:start])):
            continue  # As a past-tense verb this is not a missing-value test.
        if any(left <= start and end <= right for left, right in covered):
            continue  # approved placeholder, including a named empty-string value
        if any(a <= start and end <= b for a, b, _, _ in hits):
            continue  # part of an identifier
        nearby = []
        for a, b, keys, short in hits:
            if short:
                continue
            if b <= start and re.fullmatch(
                    r"(?:(?:is|was|are|were|values?|का|की|के|ka|ki|ke|में|mein)\s*)*", text[b:start].strip()):
                nearby.append((start-b, keys, True))
            if a >= end and re.fullmatch(
                    r"(?:(?:values?|entries) )?(?:(?:of|in|for) )?(?:(?:a|an|the) )?", text[end:a].lstrip()):
                nearby.append((a-end, keys, False))
        if not nearby:
            if signal.group() in ("bina", "बिना") and values:
                continue
            if has(COUNT, text) or before(r"is|was|were|are|where|with|without", text[:start]):
                return (), (), True
            continue  # An isolated adjective is not a command to filter a column.
        gap = min(d for d, _, _ in nearby)
        local = [(keys, suffix) for d, keys, suffix in nearby if d == gap]
        if len(local) != 1 or len(local[0][0]) != 1 or re.fullmatch(EMPTY, signal.group()):
            return (), (), True
        (field,), suffix = local[0]
        present = bool(re.fullmatch(PRESENT_CUE, signal.group()))
        col = scope.columns[field]
        if (present and not rows and has(COUNT, text) and not conditions and len(matches) == 1
                and not (suffix and before(r"is|are|was|were", text[:start]))
                and "count" in col["aggregates"]):
            populated.append(field)
        elif "filter" not in col["roles"] or "filter" not in scope.grants:
            return (), (), True
        else:
            conditions.append((field, "not_null" if present else "is_null", ""))
    return tuple(dict.fromkeys(conditions)), tuple(populated), bool(conditions and has(DISJUNCTION, text))


def counting(scope, text, hits, targets, names, metrics, values):
    count = has(COUNT, text) and not metrics
    rows = has(ROW_NAME, text) or re.search(r"\bcount\s*\(\s*\*\s*\)", text)
    nulls, populated, uncertain = null_bindings(text, scope, hits, names, values, rows=rows)
    if not count or uncertain:
        return None, nulls, uncertain
    direct = set()
    for a, _, keys, short in hits:
        if not short and re.search(phrase(COUNT) + rf"\s*(?:\(\s*)?(?:of )?(?:the )?(?:(?:{DISTINCT}) )?$", text[:a]):
            direct.update(keys)
    if len(direct) > 1:
        return None, nulls, True
    if not direct and (rows or nulls):
        return ("", "count"), nulls, False
    if not direct and not populated and not has(DISTINCT, text):
        return None, nulls, False
    candidates = direct or set(populated) or set(targets)
    if len(candidates) != 1:
        return None, nulls, True
    field, = candidates
    op = "count_distinct" if has(DISTINCT, text) else "count"
    return (field, op), nulls, op not in scope.columns[field]["aggregates"]


def projection_only(scope, text, hits, metrics):
    """Recognize a complete measure/group expression with no selection clause."""
    remaining = list(text)
    for slot in re.finditer(phrase("in|from") + r" (?:the )?\0", text):
        remaining[slot.start():slot.end()] = " " * len(slot[0])
    subjects = measure_hits(text, scope, hits, metrics)
    for start, end, *_ in (*hits, *subjects, *metrics, *operator_hits(text)):
        remaining[start:end] = " " * (end-start)
    modifiers = phrase(rf"{GROUP}|{DISTINCT}|{ROW_NAME}|the|all|of|and|plus|का|की|के|और|ka|ki|ke|aur|"
                       r"show|please|report|find|calculate|display")
    return not re.sub(modifiers, "", "".join(remaining)).strip(" .?!,()&।॥")


def grouping_change(scope, text, hits, grouped, delta):
    """Bind explicit retention to prior dimensions, never to a lookalike field."""
    if not delta:
        return grouped, False, False
    state = scope.context["state"]
    additive = bool(grouped and (has(r"also (?:group|split|break|by|per)", text)
                    or any(key in grouped and after(r"too|as well", text[b:])
                           for _, b, ids, _ in hits for key in ids)))
    retain = []
    for index, (a, b, ids, _) in enumerate(hits):
        if not before(r"(?:keep|retain|preserve)(?: the)?", text[:a]):
            continue
        clause = re.match(r"\s+(?:(?:grouping|breakdown|groups) )?and (add|group|split|break)\b", text[b:])
        if not clause:
            continue
        if len(ids) != 1 or ids[0] not in state["dimensions"]:
            return (), False, True
        retain.append(ids[0])
        if clause[1] == "add":
            if index+1 >= len(hits):
                return (), False, True
            start, _, choices, _ = hits[index+1]
            if (len(choices) != 1 or choices[0] not in scope.role("group")
                    or text[b+clause.end():start].strip() not in ("", "the")):
                return (), False, True
            grouped = (*grouped, choices[0])
    if not (additive or retain):
        return grouped, False, False
    if not grouped or has(r"instead|replace|rather than", text):
        return (), False, True
    existing = state["dimensions"] if additive else retain
    return tuple(dict.fromkeys([*existing, *grouped])), True, False


def inspect(scope):
    text, source, invalid_source = source_clause(scope)
    state = scope.context["state"]
    years = calendar_years(scope, text)
    hits = fields(text, scope)
    names, qualified = value_occurrences(text, scope, years, hits)
    invalid_threshold = incomplete_threshold(text, scope, hits, names, qualified)
    text, invalid_frame = retained_frame(text, hits, names, state)
    # Literal content is never a second aggregation, grouping, time or negation cue.
    masked = list(text)
    for a, b, _ in names:
        if a in qualified or text[a] in "\"'‘“" or SYNTAX.fullmatch(text[a:b]):
            masked[a:b] = "\0" * (b-a)
    text = "".join(masked)
    hits = [hit for hit in hits if text[hit[0]:hit[1]].strip(" \0")]
    intervals = interval_operators(text, hits, scope, years)
    values, ambiguous, changes = predicates(text, scope, names, intervals, qualified)
    replacing = bool(changes)
    follow = None
    foreign = False
    verbs = operator_hits(text)
    calculate = bool(verbs) or has(r"sabse kam|sabse zyada", text)
    retain, invalid_cohort = cohort(text, state)
    ranking, exclude_first, invalid_rank = requested_ranking(text, state, retain)
    change, conflicted = ranked_change(text) if ranking else (None, False)
    metrics = list(mentions(text, scope.metrics))
    ambiguous |= invalid_source or invalid_threshold or invalid_frame
    ambiguous |= unresolved_target(scope, text, names, hits, metrics)
    delta = bool(state and not metrics and not calculate and not has(RESET, text))
    period, grain, invalid_time = calendar_window(scope, text, years, delta=delta,
                                                  grounded=bool(state or metrics or calculate or ranking))
    ambiguous |= incomplete_members(text, hits, names, metrics, qualified, period=period)
    if state and not period and (has(PERIOD_CHANGE, text) or has(rf"(?:change|switch) to (?:{MONTH})", text)):
        invalid_time = True
    # An explicit aggregation phrase such as "highest value" describes a
    # measure. Its adjective alone cannot also request ranking or time groups.
    rank_words = list(text)
    for start, end, _ in verbs:
        rank_words[start:end] = " " * (end - start)
    ranked = ranking or has(r"rank|ranking|ranked|leading|top|bottom|highest|lowest|greatest|fewest|first|last place|"
                 r"sheersh|शीर्ष|निचले|neeche|सबसे कम वाले", "".join(rank_words))
    if state:
        foreign = bool(source and source != state["source"]) or any(
            state["source"] not in ids for _, _, ids in mentions(text, scope.tables))
        if has(RESET, text):
            follow = False
        elif not foreign:
            modification = after(ACTION, text) or has(r"narrow|restrict|filter|instead|बदलो|हटाकर", text)
            edit = delta and (period or grain or (values and has(ACTION + r"|just|except|without|excluding", text)))
            if replacing or has(REFERENCE, text) or modification or edit:
                follow = True

    grouped, targets, uncertain_group = group_fields(text, scope, hits, {a for a, _ in qualified.values()})
    grouped, extended, invalid_extension = grouping_change(scope, text, hits, grouped, delta and not foreign)
    ambiguous |= invalid_extension
    group_edit = bool(delta and not foreign and grouped and not (ranked or grain or retain or exclude_first)
                      and not has(r"clear|reset|remove|unfiltered|drop", text)
                      and (extended or follow or after(r"now|group|split|by|per|break|drill|grouping|ab|अब", text)))
    drill = group_edit and has(r"drill|further break|subdivide", text)
    rank_edit = bool(delta and ranking and not (foreign or hits or values or grain or period or retain or change)
                     and state["dimensions"] and not has(r"remove|replace|exclude|clear|reset", text))
    if group_edit or retain or rank_edit or exclude_first:
        follow = True
    measures, unclear = selection(scope, text, hits, metrics, grouped)
    count, nulls, unknown_count = counting(scope, text, hits, targets, names, metrics or measures, values)
    values += nulls
    if source:
        ambiguous |= bool(has(DISJUNCTION, text) or (has("where|with", text) and not (values or period)))
        ambiguous |= bool(has(rf"by (?:{MISSING_CUE}|{PRESENT_CUE})", text) and not nulls)
    unclear |= any(op in ("count", "count_distinct") and (k, "is_null", "") in nulls for k, op in measures)
    if len(nulls) == 1 and has(COUNT, text):
        for (_, b, left, _), (a, _, right, _) in zip(hits, hits[1:]):
            if re.fullmatch(LIST, text[b:a]) and nulls[0][0] in [*left, *right]:
                unclear = True
    blocked = bool(ambiguous or invalid_rank or len(values) > 6 or len(set(grouped)) > 4 or (replacing and not follow)
                   or (ranking and ("rank" not in scope.grants or ranking[1] > scope.budget["rows"]))
                   or (period and ("date" not in scope.grants or
                                   (period[3] != "none" and "compare" not in scope.grants))))
    candidate = not (calculate or period or grain or grouped or ranking or retain or exclude_first or changes or nulls)
    if (metrics and not names) or (has(RESET, text) and not after("switch to", text)):
        candidate = False
    operand, action = single_change(scope, text, hits, names) if candidate else (None, None)
    blocked |= action == "hold"
    if operand:
        follow, values, required_edit = True, (operand,), action
    else:
        required_edit = filter_edit(state, text, values, replacing) if follow else None
    effective = effective_filters(state, values, required_edit) if required_edit else values
    blocked |= bool(uncertain_group or len(effective) > 6 or inconsistent(effective)
                    or (grouped and "group" not in scope.grants) or (values and "filter" not in scope.grants))
    # A partial match cannot erase another condition. Only specialize the
    # decoder when the full projected value set mentioned here was resolved.
    exact = bool(values and len(values) - len(nulls) + changes == len(names)
                 and (intervals or not has("between", text))
                 and not has(r"unless|except when", text) and not has(DISJUNCTION, text))
    # A compound change may edit grouping together with a period or a
    # resolved predicate. Do not fill other slots from unrelated aliases.
    if group_edit and (values or names) and not (required_edit and exact):
        blocked = True
    keep = bool(follow and not metrics and not calculate and not grouped
                and (values or period or has(r"period|year|week|month|quarter|वर्ष|साल|mahina|saal", text))
                and not has(r"metric|measure|another|different|compare|comparison|ratio|change to", text))
    if operand or group_edit or rank_edit or exclude_first or (follow and delta and period and not grouped):
        keep = True
    period_edit = bool(keep and period and not values and not ranked and not has(
        r"remove|clear|exclude|reset|without|except|missing|only|drop|unfiltered|हटाएँ|हटाओ|बिना|hatao", text))
    if keep and period and not ranked and exact and required_edit and has(PERIOD_CHANGE, text):
        period_edit = True
    simple = calculate and not ranked and state is None
    if simple and (count or measures) and not (names or values) and projection_only(scope, text, hits, metrics):
        exact = True
    untimed = bool(state is None and period is None and (calculate or metrics or ranking)
                   and not time_signal(scope, text))
    blocked |= bool(unclear or unknown_count or invalid_time or invalid_cohort or (grain and "date" not in scope.grants)
                    or (retain and ("rank" not in scope.grants or foreign or has(RESET, text)))
                    or (drill and "drill" not in scope.grants))
    if count:
        measures = ()
    if measures:
        keep = False
    if exclude_first:
        blocked |= bool(foreign or not delta or values or period or grain or grouped or "filter" not in scope.grants)
    if change:
        blocked |= bool(conflicted or change not in scope.grants or "compare" not in scope.grants
                        or period and period[3] == "none")
    group_words = (r"group|groups|grouped|per|by|each|every|har|हर|प्रति|प्रत्येक|"
                   r"breakdown|split|across|according|wise|वार|अनुसार|hisab|hisaab|anusar|mutabik")
    exact_groups = bool(group_edit or (simple and exact and grouped)
                        or (simple and (values or count or measures) and not has(group_words, text))
                        or (grouped and not has(r"and|then|aur|और", text) and "," not in text)
                        or len(grouped) > 1)
    calculations = (r"running|rolling|cumulative|moving|growth|decline|drop|increase|decrease|percentage|percent|"
                    r"ratio|proportion|share|duplicate|duplicates|repeated|repeat|drill|गिरावट|वृद्धि|प्रतिशत|"
                    r"lagatar|pratishat|vriddhi|giravat|sanchayi|संचयी")
    plain = bool(not change and (rank_edit or exclude_first or
                 (state is None and (count or measures) and not has(calculations, text)
                  and "%" not in text)))
    amended = None
    if not (values or names or ranking or grouped or period or grain or retain or exclude_first or count):
        amended = measure_delta(scope, text, metrics, measures)
        if amended is not None:
            blocked |= not amended
            follow, keep, measures = True, False, amended
    aggregate = None
    if not (measures or count or keep or change or has(calculations, text)):
        # The named operation can be certain even when the model must resolve
        # the operand. Do not read an operator out of a value or field label.
        verbs = {op for a, b, op in operator_hits(text)
                 if not any(i <= a and b <= j for i, j, *_ in (*hits, *metrics, *names))}
        if len(verbs) == 1:
            aggregate, = verbs
        elif verbs:
            blocked = True
    return Evidence(follow, values, grouped, count, blocked, exact,
                    simple, keep, period, ranking, simple and not has(SORT, text), period_edit, untimed, required_edit,
                    measures, exact_groups, grain, group_edit, drill, retain, rank_edit, plain, change, exclude_first,
                    bool(operand), bool(amended), aggregate, source)
