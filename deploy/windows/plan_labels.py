"""Projected names, units of meaning and typed operations, with no database or state access."""
import re
from unicodedata import normalize

# Keep Devanagari letters and vowel marks in a word. Danda and double
# danda are punctuation, not part of a projected identifier.
BOUNDARY = r"[\w\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962\u0963]"
NEGATIVE = (r"except(?: for)?|excluding|exclude|without|omit(?:ting)?|skip|ignor(?:e|ing)|other than|leave out|"
            r"(?:all|everything|everyone|anything) but|does not equal|is not|not equal to|not including|not|bina|बिना")
SUFFIX_NEGATIVE = (r"(?:(?:ko|को|भी|bhi|दोनों|dono)\s+)*(?:chhod(?:kar| kar| ke)|chod kar|"
                   r"hata(?:o| kar| do)|nikal do|छोड़कर|छोड़ के|हटा(?:एँ|ओ| कर| दें)|के अलावा)")
INCLUDE = (r"for|only|within|in|from|include|including|with|equals?|equal to|is|of|using|restricted to|"
           r"limited to|sirf|keval|सिर्फ|केवल")
SUFFIX_INCLUDE = r"ke liye|ka|ki|mein|me|wale|wali|में|के लिए|का|की|वाले|वाली"
GROUP = r"by|per|each|every|across|according to|group(?:ed)? on|har|हर|प्रति|प्रत्येक"
GROUP_AFTER = (r"(?:(?:donon?|sabhi) )?ke (?:(?:hisab|hisaab|mutabik) se|anusar)|"
               r"(?:(?:दोनों|सभी) )?के (?:हिसाब से|अनुसार)")
LIST = r"\s*(?:(?:,|and|&|aur|और)\s*)+"
OPERATOR = (("ge", r"at least|not under|not below|(?:not|no) (?:less|lower|fewer) than|कम से कम|kam se kam", (">=", "≥")),
            ("le", r"at most|not above|not over|(?:not|no) (?:greater|more|higher) than|ज्यादा से ज्यादा", ("<=", "≤")),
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
    yield from named_hits(text, names)


def named_hits(text, names):
    if names:
        literal = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
        for hit in re.finditer(phrase(literal), text):
            yield hit.start(), hit.end(), names[hit.group()]


def label_forms(label):
    """Conservative name variations. Literal metadata takes precedence. Never inflect parameter values."""
    head, sep, word = label.rpartition(" ")
    if not re.fullmatch(r"[a-z]{2,58}", word):
        return
    if len(word) > 3 and word.endswith("ies"):
        yield head + sep + word[:-3] + "y"
    elif re.search(r"[^aeiou]y$", word):
        yield label[:-1] + "ies"
    elif word.endswith(("ss", "x", "sh", "ch", "us")):
        yield label + "es"
    elif word.endswith(("sses", "xes", "shes", "ches", "uses")):
        yield label[:-2]
        yield label[:-1]
    elif word.endswith("s"):
        if len(word) > 3 and not word.endswith("is"):
            yield label[:-1]
    else:
        yield label + "s"


def table_terms(table):
    label = folded(table["name"].rsplit(".", 1)[-1])
    yield label
    yield from label_forms(label)


def source_clause(scope):
    """Bind a qualified relation before folding underscores into spaces.

    The original question and catalogue still go to the tokenizer. Only the
    lexical pass masks an identifier so its words cannot become instructions.
    """
    raw = " ".join(normalize("NFKC", scope.context["question"]).casefold().split())
    tables = {}
    for key, row in scope.tables.items():
        name = normalize("NFKC", row["name"]).casefold()
        tables.setdefault(name, set()).add(key)
    short = [name.rsplit(".", 1)[-1] for name in tables]
    source = None
    for match in re.finditer(phrase("in|from") + r" (?:the )?([^\s,]+)", raw):
        term = match[1]
        if match.end() == len(raw) and term[-1] in ".?!।॥":
            term = term[:-1]
        if "." not in term:
            # Do not match just the prefix of a longer, unprojected name.
            if short.count(term) > 1 or (term not in short and any(term.startswith(s + "_") for s in short)):
                return folded(raw), None, True
            continue
        keys = tables.get(term, set())
        member = any(folded(v["label"]) == folded(term) for v in scope.values.values())
        if not keys and (member or re.fullmatch(r"[+-]?\d+\.\d+", term)):
            continue  # the ordinary predicate checks still apply
        if len(keys) != 1 or term.count(".") != 1 or source or member:
            return folded(raw), None, True
        # Do not accept a free suffix or path continuation as a new clause.
        rest = folded(raw[match.end():]).lstrip(", ")
        if rest and not after(
                rf"{GROUP}|{NEGATIVE}|{COUNT}|where|with|for|from|in|group|grouped|split|"
                r"only|filter|during|over|since|between|before|after|last|this|"
                r"show|find|calculate|report|give|display|what|which|how|list|"
                r"sort|order|rank|top|bottom|" + "|".join(AGGREGATION.values()), rest):
            return folded(raw), None, True
        source, = keys
        start, end = match.start(1), match.start(1) + len(term)
    if source:
        raw = raw[:start] + "\0" + raw[end:]
    return folded(raw), source, False


def fields(text, scope):
    names, variants, short = {}, {}, {}
    for key, col in scope.columns.items():
        label = folded(col["name"])
        if not label:
            continue
        names.setdefault(label, []).append(key)
        for word in label_forms(label):
            variants.setdefault(word, []).append(key)
        for prefix in table_terms(scope.tables[col["table"]]):
            for separator in (" ", "."):
                names.setdefault(prefix + separator + label, []).append(key)
    for term, keys in variants.items():
        names.setdefault(term, keys)
    # A named relation can identify its single groupable attribute.
    for base, table in scope.tables.items():
        choices = [c for c in scope.role("group") if scope.columns[c]["table"] == base]
        if len(choices) == 1:
            for term in table_terms(table):
                if term and term not in names:
                    short.setdefault(term, []).extend(choices)
    return [(a, b, list(dict.fromkeys(keys)), text[a:b] in short)
            for a, b, keys in named_hits(text, names | short)]


def group_fields(text, scope, hits, qualifiers):
    active = set()
    ranked = [end for _, _, end in rank_matches(text)]
    for i, (a, b, _, _) in enumerate(hits):
        prefix, suffix = text[:a], text[b:]
        if before(r"(?:order(?:ed)?|sort(?:ed)?|rank(?:ed)?) by", prefix):
            continue
        if any(end <= a and not text[end:a].strip() for end in ranked):
            active.add(i)
        if (before(rf"(?:{GROUP})(?: the)?|(?:{WHICH})(?: (?:{RANK_SIZE}))?", prefix)
                or re.match(r"^[- ]wise\b", suffix)):
            active.add(i)
        if i and i - 1 in active and a not in qualifiers and re.fullmatch(LIST, text[hits[i-1][1]:a]):
            active.add(i)
        if after(GROUP_AFTER, suffix):
            active.add(i)
            while i and re.fullmatch(LIST, text[hits[i-1][1]:hits[i][0]]):
                i -= 1
                active.add(i)
    grouped, targets, ambiguous = [], [], False
    for i, (_, _, ids, shorthand) in enumerate(hits):
        valid = [key for key in ids if key in scope.role("group")]
        if i in active and valid:
            if len(valid) > 1:
                ambiguous = True
            else:
                grouped.append(valid[0])
        elif not shorthand and len(ids) == 1:
            targets.append(ids[0])
    return tuple(dict.fromkeys(grouped)), targets, ambiguous


AGGREGATION = {
    "min": r"minimum|min|lowest value|nyuntam|न्यूनतम",
    "max": r"maximum|max|highest value|adhiktam|अधिकतम",
    "avg": r"avg|average|mean|ausat|औसत",
    "sum": r"sum|summed|total|योग|कुल|kul",
    "median": r"median|माध्यिका",
    "stddev": r"standard deviation|stddev",
}


COUNT = r"count|number of|how many|kitni|kitne|gino|sankhya|गिनती|कितने|कितनी|संख्या|गिनें"
DISTINCT = r"distinct|unique|different|alag(?:[ -]alag)?|भिन्न|अलग(?:-अलग)?"
MEASURE_LIST = r"\s*(?:,\s*)?(?:and|&|plus|as well as|aur|और)\s+(?:the\s+)?"


def measure_hits(text, scope, hits, metrics):
    """Merge literal table names and fields. Prefer fully qualified labels over their parts."""
    exact = {(a, b): list(keys) for a, b, keys, short in hits if not short}
    names = {}
    for key, table in scope.tables.items():
        for term in {folded(table["name"]), *table_terms(table)}:
            if term:
                names.setdefault(term, []).append(key)
    for a, b, keys in named_hits(text, names):
        if any(i <= a and b <= j for i, j, _ in metrics):
            continue
        if any(i <= a and b <= j and (a, b) != (i, j) for i, j in exact):
            continue
        exact.setdefault((a, b), []).extend(keys)
    for (a, b), keys in sorted(exact.items()):
        yield a, b, keys


def operator_hits(prefix):
    basic = [(m.start(), m.end(), op) for op, pattern in AGGREGATION.items()
             for m in re.finditer(phrase(pattern), prefix)]
    for m in re.finditer(phrase(COUNT), prefix):
        # In "maximum number of …" the noun is part of the direct arithmetic.
        if m.group() == "number of" and any(not prefix[j:m.start()].strip()
                                             for _, j, _ in basic if j <= m.start()):
            continue
        distinct = re.match(rf"\s*(?:\(\s*)?(?:of )?(?:the )?" + phrase(DISTINCT), prefix[m.end():])
        first = re.search(phrase(DISTINCT) + r"\s*$", prefix[:m.start()])
        basic.append((first.start() if first else m.start(), m.end() + (distinct.end() if distinct else 0),
                      "count_distinct" if first or distinct else "count"))
    return sorted(basic)


def operations(prefix, suffix):
    """Bind adjacent, explicit operations. Do not expand a metric definition into arithmetic."""
    found = operator_hits(prefix)
    if found:
        start, end, op = found[-1]
        if op == "sum" and before(r"(?:share|percent|percentage) of(?: the)?", prefix[:start]):
            return ()
        quantifier = r"(?:all )?" if op == "count" else ""
        if re.fullmatch(r"(?:\(\s*)?(?:of )?" + quantifier + r"(?:the )?(?:number of )?",
                        prefix[end:].lstrip()):
            selected = [op]
            for left, right, more in reversed(found[:-1]):
                between = prefix[right:start]
                if not (re.fullmatch(LIST, between) or re.fullmatch(MEASURE_LIST, between)):
                    break
                selected.append(more)
                start = left
            return tuple(reversed(selected))
    for op, pattern in AGGREGATION.items():
        if re.match(rf"^(?:\s*,\s*|\s+)(?:(?:ka|ki|ke|का|की|के) )?(?:{pattern})"
                    r"(?=\s*(?:$|[,?!.।॥]|(?:by|per|each|from|in|for|and|chahiye|dikhao|batao)\b|दिखाओ|बताओ))",
                    suffix):
            return (op,)
    return ()


def selection(scope, text, hits, metrics, grouped):
    """Explicit measure pairs only. Leave unresolved wording to the model and independent verifier."""
    selected, previous_ops, previous_end = [], (), 0
    allowed = scope.measures()
    operands = list(measure_hits(text, scope, hits, metrics))
    bound = [operations(text[:a], text[b:]) for a, b, _ in operands]
    # An aggregate after a list governs each adjacent unbound operand.
    # A preceding calculation, qualifier or grouping starts a different clause.
    for i in range(len(operands)-1, 0, -1):
        a, _, _ = operands[i]
        _, end, keys = operands[i-1]
        between = text[end:a]
        if (bound[i] and not bound[i-1] and not set(keys).intersection(grouped)
                and (re.fullmatch(LIST, between) or re.fullmatch(MEASURE_LIST, between))):
            bound[i-1] = bound[i]
    for (a, b, keys), ops in zip(operands, bound, strict=True):
        between = text[previous_end:a]
        if (not ops and previous_ops and (re.fullmatch(LIST, between) or re.fullmatch(MEASURE_LIST, between))
                and not re.match(r"\s*(?:[<>!=]|(?:is|equals?|below|under|above|over|between|from|in|with)\b)",
                                 text[b:])):
            ops = previous_ops
        previous_end, previous_ops = b, ()
        if not ops or any(start <= a and b <= end and (start, end) != (a, b) for start, end, _ in metrics):
            continue
        if len(keys) != 1:
            return (), True
        ref, = keys
        if any((a, b) == (start, end) for start, end, _ in metrics):
            return (), True  # Same wording names both a metric and an operand.
        if ref in grouped and not all(op in ("count", "count_distinct") for op in ops):
            continue
        if (ops == ("sum",) and before("total number of", text[:a])
                and "sum" not in allowed.get(ref, ())):
            ops = ("count",)
        if any(op not in allowed.get(ref, ()) for op in ops):
            # A description cannot turn an unauthorized column into an additive measure.
            return (), True
        selected.extend((a, ref, op) for op in ops)
        previous_ops = ops
    for a, _, keys in metrics:
        if len(keys) != 1:
            return (), True
        if not any(at == a for at, _, _ in selected):
            selected.append((a, keys[0], "metric"))
    sources = {k if k in scope.tables else (scope.metrics.get(k) or scope.columns[k])["table"]
               for _, k, _ in selected}
    if len(sources) > 1:
        return (), True
    if sources:
        # A row count beside a named measure belongs to the same fact grain.
        row = rf"(?:{COUNT}) (?:(?:of|all|the) )*(?:rows?|records?)"
        for m in re.finditer(phrase(row) + r"|\bcount\s*\(\s*\*\s*\)", text):
            if not any((i <= m.start() and m.end() <= j) for i, j, _ in metrics):
                selected.append((m.start(), next(iter(sources)), "count"))
    selected.sort(key=lambda entry: entry[0])
    pairs = tuple(dict.fromkeys((key, op) for _, key, op in selected))
    return pairs, len(pairs) > 3 or (len(pairs) > 1 and has(r"or|either|ya|या|अथवा", text))


MEASURE_EDIT = frozenset((
    "now then the a an of from to as it this that instead only please show make use change switch "
    "replace what how about give me same apply set and add also too"
    " अब दिखाओ बदलो करो ab dikhao badlo karo"
).split())


def measure_delta(scope, text, metrics, measures):
    """An edit may name a metric or change the operation on one descriptive column.

    Return None for other questions and an empty tuple for an unresolved edit.
    Never infer a formula, ranking membership or the meaning of a bare noun.
    """
    if metrics:
        if len(metrics) != 1:
            return None
        start, end, _ = metrics[0]
        remaining = text[:start] + " " + text[end:]
        if not has(r"instead|change|replace|switch|what about|how about|only", remaining):
            return None
    else:
        verbs = operator_hits(text)
        if not verbs or measures:
            return None
        remaining = text
        for start, end, _ in reversed(verbs):
            remaining = remaining[:start] + " " + remaining[end:]
    words = set(remaining.strip(" .?।!,").split())
    if words - MEASURE_EDIT:
        return None
    prior = scope.context["state"]
    if not prior and metrics and not words & {"instead", "replace", "change"}:
        return None
    if (not prior or words & {"and", "add", "also", "too"}
            or prior["rank"] != "none" or prior["calculation"] != "none"):
        return ()
    if metrics:
        if len(measures) != 1 or measures[0][0] not in scope.metrics:
            return ()
        metric = scope.metrics[measures[0][0]]
        if (metric["table"] != prior["source"] or not set(prior["dimensions"]) <= set(metric["dimensions"])
                or (prior["date"] and metric["date"] != prior["date"])):
            return ()
        return measures
    if len(verbs) != 1 or len(prior["measures"]) != 1:
        return ()
    key, op = prior["measures"][0]["ref"], verbs[0][2]
    if key not in scope.columns or op not in scope.columns[key]["aggregates"]:
        return ()
    return ((key, op),)


POSTFIX = ((r"se (?:zyada|jyada|adhik)|से (?:अधिक|ज्यादा)", "gt", "le"),
           (r"se kam|से कम", "lt", "ge"))


def suffix_bound(text, *, entire=False):
    """Read the entire ordered comparison before choosing strict or inclusive."""
    for direction, strict, inclusive in POSTFIX:
        pattern = rf"(?:{direction})(?: (nahi[n]?|नहीं|नही))?"
        matched = re.match(phrase(pattern) + ("$" if entire else ""), text.strip())
        if matched:
            return inclusive if matched[1] else strict
    return None


def comparison(prefix, suffix):
    left, right = prefix.rstrip(), suffix.lstrip()
    if after(SUFFIX_NEGATIVE + r"|(?:ko |को )?(?:nahi[n]?|नहीं)|excluded|omitted|removed|not included", right):
        return "ne"
    if bound := suffix_bound(right):
        return bound
    if left.endswith(("!=", "<>", "≠")) or before(rf"(?:{NEGATIVE}) (?:both|all)", left):
        return "ne"
    for op, clause, signs in OPERATOR:
        if before(clause, left) or left.endswith(signs):
            return op
    if after(SUFFIX_INCLUDE, right):
        return "eq"
    return None


DECIMAL = r"[+-]?[0-9]{1,20}(?:\.[0-9]{1,15})?"
INTERVAL = re.compile(phrase(rf"(between|from) ({DECIMAL}) (and|to|through) ({DECIMAL})"))


RANK_COUNT = (
    ("top", r"top|highest|greatest|largest|biggest|longest|best|most|leading|sheersh|शीर्ष|सबसे अधिक(?: वाले)?"),
    ("bottom", r"bottom|lowest|smallest|least|fewest|shortest|worst|trailing|neeche ke|निचले|सबसे कम(?: वाले)?"),
)
NUMERALS = {word: i for terms in (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty",
    "एक दो तीन चार पांच छह सात आठ नौ दस",
    "ek do teen chaar paanch chhe saat aath nau das",
) for i, word in enumerate(terms.split(), 1)}
NUMERALS.update({"पाँच": 5, "छः": 6, "char": 4, "panch": 5, "chhah": 6})
RANK_SIZE = r"[1-9][0-9]{0,5}|" + "|".join(NUMERALS)
WHICH = r"which|who|कौन|किस|kaun|kis|konsa"
GROWTH = r"growth|grew|gain(?:s|ed)?|rose|increas(?:e|ed|es)|वृद्धि|बढ़ोतरी|vriddhi"
DECLINE = r"declin(?:e|ed|es)|decreas(?:e|ed|es)|fell|drop(?:ped)?|shrank|गिरावट|कमी|giravat"


def quantity(raw):
    return int(raw) if raw.isdigit() else NUMERALS[raw]


def rank_text(text):
    # Preserve offsets. Thresholds have no ranking direction or requested size.
    pattern = phrase(rf"at (?:least|most)(?: (?:{DECIMAL}|{RANK_SIZE}))?")
    return re.sub(pattern, lambda hit: "|" + " " * (len(hit.group())-1), text)


def rank_matches(text):
    text = rank_text(text)
    for side, prefix in RANK_COUNT:
        for pattern in (rf"(?:{prefix})\s+({RANK_SIZE})", rf"({RANK_SIZE})\s+(?:{prefix})"):
            for match in re.finditer(phrase(pattern), text):
                if not re.match(r"\s*(?:%|percent|प्रतिशत|\.[0-9])", text[match.end():]):
                    yield side, quantity(match.group(1)), match.end()


ORDINAL = (r"(?:[1-9][0-9]{0,4}(?:st|nd|rd|th)|second|third|fourth|fifth|sixth|seventh|eighth|ninth|"
           r"tenth|eleventh|twelfth|(?:thir|four|fif|six|seven|eigh|nine)teenth|twentieth|"
           r"दूसर[ाेी]|तीसर[ाेी]|चौथ[ाेी]|पाँचव[ाेी]|doosr[aei]|dusr[aei]|teesr[aei])")


def ranking(text, state, retain):
    ranks = {(side, size) for side, size, _ in rank_matches(text)}
    invalid = len(ranks) > 1 or has(r"(?:top|bottom) (?:0[0-9]*|[0-9]+\.[0-9]+)", text)
    cleaned = rank_text(text)
    order_words = "|".join(expr for _, expr in RANK_COUNT)
    # A rank and limit cannot encode offsets or the tie policy for an ordinal.
    if has(rf"{ORDINAL}[- ](?:{order_words}|place|rank)|rank(?:ed)? (?:at )?{ORDINAL}", cleaned):
        return None, False, True
    directions = [side for side, terms in RANK_COUNT if has(terms, cleaned)]
    exclude = has(r"(?:(?:exclude|omit|remove|without|drop) (?:the )?)(?:highest|lowest|leading|top|bottom|first)",
                  text)
    if directions:
        for match in re.finditer(phrase(rf"(?:{WHICH}) ({RANK_SIZE})"), cleaned):
            ranks.add((directions[0], quantity(match.group(1))))
        invalid |= len(ranks) > 1
    if exclude:
        valid = (state and state["rank"] in ("top", "bottom") and not retain
                 and (not directions or directions == [state["rank"]])
                 and all(n == 1 for _, n in ranks))
        return None, True, invalid or not valid
    if retain:
        return None, False, invalid or bool(directions and state and directions != [state["rank"]])
    if (not invalid and not ranks and directions and has(WHICH + "|top|bottom", text)
            and not has(r"percentile|percentiles", text)):
        if re.search(r"\d\s*(?:%|percent|प्रतिशत)", text):
            return None, False, True
        ranks.add((directions[0], 1))
    if ranks and len(directions) > 1:
        invalid = True
    return next(iter(sorted(ranks)), None), False, invalid


def ranked_change(text):
    upward, downward = has(GROWTH, text), has(DECLINE, text)
    return ("growth" if upward else "decline" if downward else None), upward and downward


def cohort(text, state):
    """A reference to retained membership never implies a new ranking."""
    match = re.search(phrase(rf"(?:same|those|these) (?:(?:top|bottom) )?({RANK_SIZE})"), text)
    named = has(r"same (?:cohort|members|groups|entities)|retain (?:their|the) membership", text)
    if match and after(r"years?|months?|quarters?|weeks?|days?|filters?|metrics?|measures?", text[match.end():]):
        match = None
    if not match and not named:
        return False, False
    valid = state and state["rank"] in ("top", "bottom") and len(state["dimensions"]) == 1
    if valid and match:
        valid = state["limit"] == quantity(match.group(1))
    return True, not valid or state["grain"] != "none"
