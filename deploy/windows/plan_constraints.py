"""Independent, bounded lexical evidence for the dynamic planner.

Only the current question and authorized aliases participate. This module cannot
resolve new entities, grant an operation, execute SQL or write accepted state.
"""
from dataclasses import dataclass
import re
from unicodedata import normalize

from .proposal import require

BOUNDARY = r"[\w\u0900-\u097f]"
RESET = (r"new (?:analysis|question|dataset|topic|report)|start (?:over|fresh)|reset (?:context|everything)|"
         r"independent(?:ly)?|switch (?:to|domains?)|naya (?:sawal|analysis)|नया (?:सवाल|विश्लेषण)")
REFERENCE = (r"same|those|them|that|these|it|previous (?:analysis|result|filters?)|remaining|as before|"
             r"instead|keep|unchanged|what about|ki jagah|ke badle|how about|also|wahi|wohi|us(?:i|ko|me|mein)|"
             r"baaki|unhi|वही|उसी|उसमें|उनमें|बाकी|इसे|इन्हें|पिछले परिणाम|की जगह|की बजाय")
ACTION = (r"add|remove|omit|exclude|restrict|filter|narrow|change|swap|replace|only|limit|"
          r"sirf|keval|hatao|hata|badlo|rakho|सिर्फ|केवल|हटाएँ|हटाओ|रखें|बदलें|छोड़कर")
NEGATIVE = (r"except(?: for)?|excluding|exclude|without|omit(?:ting)?|other than|leave out|"
            r"does not equal|is not|not equal to|not including|not|bina|बिना")
SUFFIX_NEGATIVE = (r"(?:(?:ko|को|भी|bhi|दोनों|dono)\s+)*(?:chhod(?:kar| kar| ke)|chod kar|"
                   r"hata(?:o| kar| do)|nikal do|छोड़कर|छोड़ के|हटा(?:एँ|ओ| कर| दें)|के अलावा)")
INCLUDE = (r"for|only|within|in|include|including|with|equals?|equal to|is|of|using|restricted to|"
           r"limited to|sirf|keval|सिर्फ|केवल")
SUFFIX_INCLUDE = r"ke liye|ka|ki|mein|me|wale|wali|में|के लिए|का|की|वाले|वाली"
GROUP = r"by|per|each|every|across|according to|group(?:ed)? on|har|हर|प्रति|प्रत्येक"
GROUP_AFTER = r"ke (?:hisab|hisaab|mutabik) se|के (?:हिसाब से|अनुसार)"
MISSING = r"missing|lacks?|absent|unknown|null|unrecorded|bina|gayab|darj nahi|गायब|अनुपलब्ध|मान नहीं|दर्ज नहीं"
COUNT = r"count|number of|how many|kitni|kitne|gino|sankhya|गिनती|कितने|कितनी|संख्या|गिनें"
DISTINCT = r"distinct|unique|different|alag(?:[ -]alag)?|भिन्न|अलग(?:-अलग)?"
PRESENT = r"populated|present|recorded|non[ -]?null|not null|maujood|दर्ज|भरे हुए|उपलब्ध"
DISJUNCTION = r"or|either|ya|या|अथवा"
LIST = r"\s*(?:(?:,|and|&|aur|और)\s*)+"
OPERATOR = (("ge", r"at least|not less than|no less than|कम से कम|kam se kam", (">=", "≥")),
            ("le", r"at most|no more than|not (?:greater|more) than|ज्यादा से ज्यादा", ("<=", "≤")),
            ("gt", r"greater than|more than|over|above", (">",)),
            ("lt", r"less than|below|under", ("<",)),
            ("ne", NEGATIVE, ("!=", "<>", "≠")), ("eq", INCLUDE, ("=",)))


def folded(text):
    return " ".join(normalize("NFKC", text).casefold().replace("_", " ").split()).translate(
        str.maketrans("०१२३४५६७८९", "0123456789"))


def phrase(pattern):
    return rf"(?<!{BOUNDARY})(?:{pattern})(?!{BOUNDARY})"


def has(pattern, text):
    return re.search(phrase(pattern), text) is not None


def before(pattern, text):
    return re.search(phrase(pattern) + r"\s*$", text) is not None


def after(pattern, text):
    return re.match(r"^\s*" + phrase(pattern), text) is not None


def mentions(text, metadata, field="name"):
    """A single match per span, longest name first. Duplicated aliases remain ambiguous."""
    names = {}
    for key, row in metadata.items():
        name = folded(row[field])
        if name:
            names.setdefault(name, []).append(key)
    if names:
        literal = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
        for hit in re.finditer(phrase(literal), text):
            yield hit.start(), hit.end(), names[hit.group()]


def comparison(prefix, suffix):
    left, right = prefix.rstrip(), suffix.lstrip()
    if after(SUFFIX_NEGATIVE, right):
        return "ne"
    if after(r"se zyada|se adhik|से अधिक|से ज्यादा", right):
        return "gt"
    if after(r"se kam|से कम", right):
        return "lt"
    if left.endswith(("!=", "<>", "≠")):
        return "ne"
    for op, clause, signs in OPERATOR:
        if before(clause, left) or left.endswith(signs):
            return op
    if after(SUFFIX_INCLUDE, right):
        return "eq"
    return None


def predicates(text, scope):
    # No interpolation of names in the system prompt. Only request-scoped aliases leave this pass.
    found = list(mentions(text, scope.values, "label"))
    if not found:
        return (), False, False
    if len(found) > 12:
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
        if i in replacements:
            if replacements[i]:
                clauses.append(replacements[i])
            continue
        gap = text[found[i-1][1] if i else 0:a]
        tail = text[b:found[i+1][0] if i+1 < len(found) else None]
        if len(aliases) != 1:
            # Leave ambiguous names to entity resolution. Do not choose by list order.
            if comparison(gap, tail):
                return (), True, False
            continue
        alias, = aliases
        row = scope.values[alias]
        col = row["column"]
        op = comparison(gap, tail)
        if (op == "eq" and scope.columns[col]["type"] in ("number", "integer", "date", "timestamp")
                and not has(re.escape(folded(scope.columns[col]["name"])), gap + " " + tail)
                and not gap.rstrip().endswith("=")):
            op = None
        if not op and clauses and re.fullmatch(LIST, gap) and clauses[-1][1] == "ne":
            op = "ne"
        if op == "ne" and i and re.fullmatch(LIST, gap) and after(SUFFIX_NEGATIVE, tail):
            # A final postposition can apply to all members of a coordinated phrase.
            for n in reversed(range(i)):
                _, end, ids = found[n]
                if len(ids) != 1 or not re.fullmatch(LIST, text[end:found[n+1][0]]):
                    break
                key = ids[0]
                clauses.append((scope.values[key]["column"], "ne", key))
        if op:
            clauses.append((col, op, alias))
    return tuple(dict.fromkeys(clauses)), len(found) > 1 and has(DISJUNCTION, text), bool(replacements)


LAST = r"(?:last|previous|prior) (?:calendar )?year|pichh?le saal|पिछले (?:साल|वर्ष)|गत वर्ष"
THIS = r"(?:this|current) (?:calendar )?year|is saal|इस (?:साल|वर्ष)"
COMPARE = r"compar(?:e|ing|ison)|versus|vs|तुलना|mukabla"
SORT = r"sort|sorted|order|ordered|ascending|descending|क्रम|chhote se|bade se"
RANK_COUNT = (("top", r"top|highest|leading|largest|sheersh|शीर्ष|सबसे अधिक वाले"),
              ("bottom", r"bottom|lowest|smallest|neeche ke|निचले|सबसे कम वाले"))


def rank_request(text):
    for side, prefix in RANK_COUNT:
        match = re.search(phrase(prefix) + r"\s+([1-9][0-9]{0,5})(?![\w%]|\.[0-9])", text)
        if match and not re.match(r"\s*(?:%|percent|प्रतिशत)", text[match.end():]):
            return side, int(match[1])
    return None


def time_signal(scope, text):
    """Default untimed totals only when neither a period nor a date field is referenced."""
    if re.search(r"\d{4}", text) or has(COMPARE, text):
        return True
    temporal = (r"dates?|times?|trends?|periods?|range|since|until|before|after|between|recent|latest|"
                r"prior|previous|current|last|this (?:morning|afternoon)|ago|today|yesterday|tomorrow|"
                r"financial|fiscal|fy\d*|ytd|qtd|mtd|yoy|mom|q[1-4]|year(?:s|ly)?|quarter(?:s|ly)?|"
                r"month(?:s|ly)?|week(?:s|ly)?|day(?:s|wise)?|daily|hour(?:s|ly)?|annual(?:ly)?|"
                r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
                r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|running|growth|decline|change|"
                r"वर्ष|साल|तिमाही|महीन[ाेों]+|माह|दिन|सप्ताह|हफ्त[ेा]|तारीख|आज|कल|पिछल[ाीे]|अवधि|"
                r"saal|varsh|din|mahina|mahine|hafta|hafte|tarikh|kal|aaj|pichh?l[aei]")
    return has(temporal, text) or any(
        key in scope.role("date") for _, _, ids in mentions(text, scope.columns) for key in ids)


def annual(scope, text):
    """Bind only unambiguous whole calendar periods. Never treat a projected code as a date."""
    if has(r"fiscal|financial|fy|ytd|since|until|through|between|before|after|quarter|month|"
           r"week|day|तिमाही|माह|महीने|वित्तीय|से पहले|के बाद|mahina|hafte", text):
        return None
    years = list(re.finditer(phrase(r"[0-9]{4}"), text))
    compare = has(COMPARE, text)
    last, current = has(LAST, text), has(THIS, text)
    if len(years) > 1 or (last and current) or (compare and not years):
        return None
    if years:
        year, = years
        prefix, tail = text[:year.start()], text[year.end():]
        if (prefix.endswith(("-", "/")) or tail.startswith(("-", "/")) or
                not (before(r"in|for|to|during|year|over|वर्ष|साल", prefix)
                     or after(r"में|का|की|के|के लिए|ka|ki|ke|mein|me", tail))):
            return None
        if any(folded(row["label"]) == year.group() for row in scope.values.values()):
            return None
        if current or (last and not compare):
            return None
        start = int(year.group())
    elif last or current:
        start = int(scope.context["today"][:4]) - int(last)
    else:
        return None
    if not 1 <= start < 9999:
        return None
    if compare and (not last or "%" in text or has(r"percent|percentage|growth|change|प्रतिशत", text)):
        return None
    dates = scope.role("date")
    prior = scope.context["state"]
    targets = {c for _, _, ids in mentions(text, scope.columns) for c in ids if c in dates}
    if not targets and prior and has(REFERENCE, text) and prior["date"]:
        targets = {prior["date"]}
    if not targets:
        targets = {scope.metrics[k]["date"] for _, _, ids in mentions(text, scope.metrics)
                   for k in ids if scope.metrics[k]["date"]} or set(dates)
    if len(targets) != 1:
        return None
    field, = targets
    return field, f"{start:04}-01-01", f"{start+1:04}-01-01", "prior_year" if compare else "none"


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
    replacing: bool

    def describe(self):
        result = {}
        if self.follow is not None:
            result["follow_up"] = self.follow
        if self.required:
            result["required_filters"] = self.required
        if self.grouped:
            result["required_groups"] = self.grouped
        if self.count:
            result["count_target"] = self.count
        if self.keep_measure:
            result["keep_prior_measure"] = True
        if self.period:
            result["calendar_bounds"] = self.period
        if self.ranking:
            result["rank_limit"] = self.ranking
        return result

    def check(self, plan, base):
        """Constrain only executable proposals. Clarification and refusal remain possible."""
        require(not self.blocked and (self.follow is None or plan["follow_up"] == self.follow), "invalid_plan_edit")
        if self.period:
            require(tuple(plan[k] for k in ("date", "start", "end_exclusive", "comparison")) == self.period,
                    "invalid_plan_date")
        if self.untimed:
            require(not any(plan[k] for k in ("date", "start", "end_exclusive"))
                    and plan["grain"] == plan["comparison"] == "none", "invalid_plan_date")
        if self.replacing:
            require(plan["follow_up"] and plan["edit"] == "replace", "invalid_plan_edit")
        if self.ranking:
            side, limit = self.ranking
            require((plan["rank"], plan["limit"]) == self.ranking and
                    plan["order"] in {"auto", "asc" if side == "bottom" else "desc"}, "invalid_plan_edit")
        if self.period_edit:
            require(plan["edit"] == "inherit" and not plan["filters"], "invalid_plan_edit")
        seen = {(x["column"], x["op"], x["value"]) for x in plan["filters"]}
        require(set(self.required) <= seen and set(self.grouped) <= set(plan["dimensions"]), "invalid_plan_edit")
        if self.exact_filters:
            require(set(self.required) == seen, "invalid_plan_edit")
        if self.count:
            col, op = self.count
            require(plan["measures"] == [{"ref": col or base, "aggregate": op}], "invalid_plan_metric")
        # No condition can be both required and forbidden. Reject two incompatible
        # equalities on one column even when the model selected both identifiers.
        for field, op, value in seen:
            same = [(k, v) for c, k, v in seen if c == field]
            if op == "eq":
                require(all((k != "eq" or v == value) and (k != "ne" or v != value) for k, v in same),
                        "invalid_plan_edit")
            if op == "is_null":
                require(len(same) == 1, "invalid_plan_edit")


def inspect(scope):
    text = folded(scope.context["question"])
    state = scope.context["state"]
    values, ambiguous, replacing = predicates(text, scope)
    follow = None
    calculate = has(COUNT, text) or has(r"total|mean|average|maximum|minimum|sum|min|max|avg|median|"
                                       r"औसत|न्यूनतम|अधिकतम|योग|ausat|sabse kam|sabse zyada", text)
    period = annual(scope, text)
    ranking = rank_request(text)
    metrics = list(mentions(text, scope.metrics))
    ranked = ranking or has(r"rank|ranking|ranked|leading|top|bottom|highest|lowest|greatest|fewest|first|last place|"
                 r"sheersh|शीर्ष|निचले|neeche|सबसे कम वाले", text)
    if state:
        foreign = any(state["source"] not in ids for _, _, ids in mentions(text, scope.tables))
        if has(RESET, text):
            follow = False
        elif not foreign:
            modification = after(ACTION, text) or has(r"narrow|restrict|filter|instead|बदलो|हटाकर", text)
            delta = values and not calculate and not metrics and has(ACTION + r"|just|except|without|excluding", text)
            if replacing or has(REFERENCE, text) or modification or delta:
                follow = True

    grouped = []
    targets = []
    for a, b, ids in mentions(text, scope.columns):
        if len(ids) != 1:
            continue
        key, = ids
        order_only = before(r"(?:order(?:ed)?|sort(?:ed)?|rank(?:ed)?) by", text[:a])
        if (key in scope.role("group") and not order_only
                and (before(GROUP, text[:a]) or after(GROUP_AFTER, text[b:]))):
            grouped.append(key)
        else:
            targets.append(key)
    count = None
    if has(COUNT, text) and not metrics and not targets and has(r"rows?|records?|पंक्तियों|पंक्तियाँ", text):
        count = ("", "count")
    if has(COUNT, text) and len(set(targets)) == 1 and not metrics:
        field = targets[0]
        col = scope.columns[field]
        if has(DISTINCT, text) and "count_distinct" in col["aggregates"]:
            count = (field, "count_distinct")
        elif (has(r"is not null|not missing|is populated", text) and "filter" in col["roles"]
              and "nulls" in scope.grants and "filter" in scope.grants):
            values += ((field, "not_null", ""),)
            count = ("", "count")
        elif has(r"non[ -]?null|not null", text) and "count" in col["aggregates"]:
            count = (field, "count")
        elif (has(MISSING, text) and "filter" in col["roles"] and "nulls" in scope.grants
              and "filter" in scope.grants and not any(col == field for col, _, _ in values)):
            # A multiword negation such as दर्ज नहीं takes precedence over दर्ज.
            # An approved literal placeholder is a value, never a synonym for SQL NULL.
            values += ((field, "is_null", ""),)
            count = ("", "count")
        elif has(PRESENT, text) and "count" in col["aggregates"]:
            count = (field, "count")
    blocked = bool(ambiguous or len(values) > 6 or len(set(grouped)) > 4 or (replacing and not follow)
                   or (ranking and ("rank" not in scope.grants or ranking[1] > scope.budget["rows"]))
                   or (period and ("date" not in scope.grants or
                                   (period[3] != "none" and "compare" not in scope.grants))))
    for column, op, alias in values:
        if op == "eq":
            blocked |= any(c == column and ((k == op and v != alias) or (k == "ne" and v == alias))
                           for c, k, v in values)
    # A partial match cannot erase another condition. Only specialize the
    # decoder when the full projected value set mentioned here was resolved.
    names = list(mentions(text, scope.values, "label"))
    exact = bool(values and (not names or len(values) == len(names))
                 and not has(r"between|unless|except when|instead of|ki jagah|की जगह", text)
                 and not (names and has(MISSING, text)) and not has(DISJUNCTION, text))
    keep = bool(follow and not metrics and not calculate and not grouped
                and (values or period or has(r"period|year|week|month|quarter|वर्ष|साल|mahina|saal", text))
                and not has(r"metric|measure|another|different|compare|comparison|ratio|change to", text))
    period_edit = bool(keep and period and not values and not ranked and not has(
        r"remove|clear|exclude|reset|without|except|missing|only|drop|unfiltered|हटाएँ|हटाओ|बिना|hatao", text))
    simple = calculate and not ranked and state is None
    untimed = bool(state is None and period is None and (simple or metrics) and not time_signal(scope, text))
    return Evidence(follow, values, tuple(dict.fromkeys(grouped)), count, blocked, exact,
                    simple, keep, period, ranking, simple and not has(SORT, text), period_edit, untimed, replacing)
