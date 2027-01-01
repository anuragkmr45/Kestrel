"""Resolve a small approved dimension vocabulary. No scans of fact values."""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from apps.interactive.catalogue import annotation
from apps.interactive.language import EMPTY_WORDS, cues, folded, literal, operator_term, quoted_strings
from apps.interactive.period_check import calendar_numbers
from apps.interactive.wire import Value, clean, valid


def near(a, b):
    """At most one insertion, deletion, substitution or adjacent transposition."""
    if min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 1 or a == b:
        return False
    if len(a) < len(b):
        a, b = b, a
    for i, (x, y) in enumerate(zip(a, b, strict=False)):
        if x != y:
            if len(a) > len(b):
                return a[i + 1 :] == b[i:]
            return a[i + 1 :] == b[i + 1 :] or (
                a[i : i + 2] == b[i : i + 2][::-1] and a[i + 2 :] == b[i + 2 :]
            )
    return len(a) != len(b)


@dataclass
class Choices:
    cap: int
    values: list = field(default_factory=list)
    mentions: dict = field(default_factory=dict)
    parameters: dict = field(default_factory=dict)
    ambiguous: bool = False

    def put(self, column, label, param, words=()):
        clean(label, 80)
        if param != "":
            clean(param, 80)
        prior = next((x for x in self.values if x.column == column and x.label == label), None)
        if prior:
            key = prior.id
            if self.parameters[key] != param:
                self.ambiguous = True
        elif len(self.values) < self.cap:
            key = f"v{len(self.values) + 1}"
            self.values.append(Value(id=key, column=column, label=label))
            self.parameters[key] = param
        else:
            # A truncated list can hide a necessary exclusion.
            self.ambiguous = True
            return
        self.mentions[key] = tuple(dict.fromkeys((*self.mentions.get(key, ()), *words)))


def vocabulary(rule):
    for name in rule.get("values", []):
        yield name, name, [name]
    for member in rule.get("members", []):
        valid(set(member) <= {"name", "value", "aliases"} and {"value", "name"} <= set(member))
        name = clean(member["name"], 80)
        value = member["value"]
        # An explicit empty string is a text value. It must never be bound as SQL NULL.
        if value != "":
            clean(value, 80)
        yield name, value, [name, *(clean(s, 80) for s in member.get("aliases", []))]


_OPERAND = re.compile(
    r"(?<![\w\u0900-\u097f])(?:in|from|except|without|exclude|excluding|only|for|omit|is|equals|"
    r"including|से|के लिए|का|की|के|सिर्फ|केवल|ke liye|sirf)\s+"
)


def phrases(text, quoted, labels):
    """At most 36 bounded operands. Never enumerate a fact column."""
    widths = {len(x.split()) for x in labels if len(x) >= 5}
    candidates = dict.fromkeys(folded(x) for x in quoted)
    for match in _OPERAND.finditer(text):
        tail = re.split(r"[,;?!\n\"“‘]", text[match.end() : match.end() + 82], maxsplit=1)[0]
        chunks = tail.split()[:5]
        for n in sorted(widths, reverse=True):
            if 1 <= n <= len(chunks):
                operand = " ".join(chunks[:n]).rstrip(".")
                if 5 <= len(operand) <= 80 and all(
                    ch.isalpha() or ch in " -’'" or "\u0900" <= ch <= "\u097f" for ch in operand
                ):
                    candidates[operand] = None
        if len(candidates) >= 36:
            break
    return list(candidates)[:36]


def prior_operands(text, saved, columns, public, closed, quoted):
    """Rebind only named, displayed text dimensions in the current permission scope.

    A previous result is never a replacement dictionary for a restricted field. Do
    not add its measures, dates, hidden identifiers or unmentioned rows to a prompt.
    """
    if not saved or saved.get("kind") != "query" or saved.get("truncated"):
        return
    rows = saved.get("rows", [])
    if not 0 < len(rows) <= 100:
        return
    state = saved["state"]
    plan = state["plan"]
    shift = int(plan["grain"] != "none")
    if len(plan["dimensions"]) + shift != saved.get("dimensions"):
        return
    reserved = {folded(n) for c in public for n in [c.name, *columns[c.id]["rules"].get("aliases", [])]}
    quoted = {folded(s) for s in quoted}
    authorized = {
        (columns[c.id]["id"], columns[c.id]["att"]): c.id
        for c in public
        if c.type == "text" and {"group", "filter"} <= set(c.roles) and not closed.get(c.id)
    }
    for pos, name in enumerate(plan["dimensions"], shift):
        kind, oid, att = state["bindings"][name]
        key = authorized.get((oid, att))
        if kind != "c" or not key or saved["types"][pos] != "text":
            continue
        for label in dict.fromkeys(row[pos] for row in rows):
            if not isinstance(label, str) or not label.strip() or len(label) > 80:
                continue
            word = folded(label)
            if not word or not any(c.isalpha() for c in word) or word not in text:
                continue
            if not re.search(literal(word), text) or annotation(label, 80) != label:
                continue
            # A displayed word such as "Total" must not capture the operation
            # in a later request. Require quotes for an overlapping name.
            if word not in quoted and (
                word in reserved or operator_term(word) or cues(word) in {"missing", "empty", "null"}
            ):
                continue
            yield word, (key, label, label)


def operator_role(text, hit, labels, rule):
    """True for a literal, False for grammar, None for a missing or unclear operand."""
    before, after = text[: hit.start()], text[hit.end() :]
    if (before[-1:], after[:1]) in {('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’")}:
        return True
    prefix, tail = cues(before), cues(after).strip(" .?!।")
    word = cues(hit.group())
    boundary = not tail or re.match(
        r"(?:,|(?:and|or|by|per|in|from|where|excluding|with|except)\b)", tail
    )
    if boundary and re.search(r"(?:=|<>|!=|≠)$", prefix):
        return True
    if word in {"and", "or", "nor", "unless", "either", "not"}:
        return False if tail else None
    if re.match(r"(?:ko |को )?(?:except|remove)\b", tail):
        return True
    for name in labels:
        field = literal(cues(name))
        if boundary and re.search(field + r"\s+(?:is(?: not)?|equals|named|called|equal to)$", prefix):
            return True
        if re.search(
            r"\b(?:in|for|where|with|from|of|include|omit|exclude|excluding)\s+(?:the\s+)?"
            + field
            + r"$",
            prefix,
        ):
            return True if boundary else None
        if boundary and re.search(
            r"\b(?:except|excluding|without|exclude|omit) " + field + r" [^,;]{1,80} (?:and|nor)$",
            prefix,
        ):
            return True
    # A preceding, exact member in this same public vocabulary can
    # identify an exclusion list even if its field was not repeated.
    preceding = re.search(
        r"\b(?:except|excluding|without|exclude|omit) ([^,;]{1,80}) (?:and|nor)$", prefix
    )
    if (
        boundary
        and preceding
        and any(preceding[1] == cues(label) for _, _, words in vocabulary(rule) for label in words)
    ):
        return True
    if boundary and re.search(r"\b(?:except|excluding|without|exclude|omit)$", prefix):
        return True
    if tail or hit.group() in {"में", "mein", "please", "only"}:
        return False
    if word in {"year", "quarter", "month", "week", "day"} and re.search(
        r"\b(?:this|last|previous|current|next|by|each|per)$", prefix
    ):
        return False
    return None


def projected_matches(text, word, ctx, fragment, column):
    """Revalidate a selected or saved name at the same grammatical boundary."""
    term = cues(word)
    labels = (ctx.refs()[column].name, *fragment.columns[column]["rules"].get("aliases", []))
    for hit in re.finditer(literal(term), text):
        if not operator_term(term) or operator_role(
            text, hit, labels, fragment.columns[column]["rules"]
        ):
            yield hit


def mask_literal_operators(text, ctx, fragment, filters):
    """Keep positions stable. Only matched operator names lose their syntactic role."""
    chars = list(text)
    bound = {f.value for f in filters if f.value}
    for value in ctx.values:
        if value.id not in bound:
            continue
        for label in (value.label, *fragment.mentions.get(value.id, ())):
            if not operator_term(label):
                continue
            for m in projected_matches(text, label, ctx, fragment, value.column):
                chars[m.start() : m.end()] = "~" * (m.end() - m.start())
    return "".join(chars)


def value_candidates(question, saved, columns, public, cap):
    result = Choices(cap)
    text = folded(question)
    normalized = cues(question)
    quoted = quoted_strings(question)

    # Disambiguate occurrences, not values. A threshold may have the same
    # digits as the report year. Keep decimals and explicit numeric predicates.
    calendar_spans = calendar_numbers(normalized)

    numbers = [
        m.group()
        for m in re.finditer(r"(?<![\w-])-?[0-9]{1,18}(?:\.[0-9]{1,8})?(?![\w-])", normalized)
        if m.span() not in calendar_spans
    ]
    aliases = defaultdict(list)
    names = {}
    by_key = defaultdict(dict)
    for item in public:
        if "filter" not in item.roles:
            continue
        rule = columns[item.id]["rules"]
        names[item.id] = [item.name, *rule.get("aliases", [])]
        for label, param, words in vocabulary(rule):
            valid(param != "" or item.type == "text")
            if param == "":
                # Translate only the empty-string operator, and only if the
                # publisher actually provided a text binding for that value.
                registered = {folded(w) for w in words}
                words = [*words, *(w for w in EMPTY_WORDS if w not in registered)]
            for word in words:
                slug = folded(clean(word, 80))
                aliases[slug].append((item.id, label, param))
            if label in by_key[item.id] and by_key[item.id][label] != param:
                by_key[item.id][label] = None
            else:
                by_key[item.id][label] = param
    if saved:
        for value in saved["state"]["bindings"].values():
            if value[0] == "v":
                for key, c in columns.items():
                    if key in names and [c["id"], c["att"]] == value[1:3]:
                        # Do not resurrect an unlisted member after a vocabulary
                        # change. A missing binding stops Fragment.restore.
                        if by_key[key] and value[3] not in by_key[key]:
                            continue
                        param = by_key[key].get(value[3], value[3])
                        valid(param is not None)
                        result.put(key, value[3], param)
    # Only exact references to previously displayed groups. Keep them out of the
    # fuzzy vocabulary. A case-folded collision must not choose either spelling.
    displayed = defaultdict(set)
    for word, entry in prior_operands(text, saved, columns, public, by_key, quoted):
        displayed[word].add(entry)
    for word, items in displayed.items():
        choices = set(aliases[word]) | items
        if len(choices) != 1:
            result.ambiguous = True
        else:
            aliases[word] = list(choices)

    occupied = []
    for word in sorted(aliases, key=len, reverse=True):
        for hit in re.finditer(literal(word), text):
            if any(start < hit.end() and end > hit.start() for start, end in occupied):
                continue
            matches = aliases[word]
            if operator_term(word):
                classified = [
                    (entry, operator_role(text, hit, names[entry[0]], columns[entry[0]]["rules"]))
                    for entry in matches
                ]
                matches = [entry for entry, role in classified if role]
                if not matches:
                    result.ambiguous |= any(role is None for _, role in classified)
                    continue
            occupied.append(hit.span())
            for key, label, param in matches:
                result.put(key, label, param, (word,))
    # Never turn a misspelled operation or metadata label into a filter. Fuzzy matching
    # is limited to explicitly referenced fields, quotes and strongly marked operands.
    reserved = {folded(n) for labels in names.values() for n in labels}
    for token in phrases(text, quoted, aliases):
        if token in aliases or token in reserved or operator_term(token):
            continue
        hits = [
            hit
            for hit in re.finditer(literal(token), text)
            if not any(start < hit.end() and end > hit.start() for start, end in occupied)
        ]
        if not hits:
            continue
        matches = {
            entry
            for alias, entries in aliases.items()
            if alias not in displayed and near(token, alias) and not operator_term(alias)
            for entry in entries
        }
        if len(matches) > 1 and len({entry[0] for entry in matches}) == 1:
            # One misspelled phrase cannot select several distinct approved
            # entities in the same field. Keep all candidates out of the
            # prompt. Cross-field candidates stay available for independently
            # validated, explicit field qualifiers below the model boundary.
            result.ambiguous = True
            continue
        if matches:
            occupied.extend(hit.span() for hit in hits)
            for key, label, param in sorted(matches):
                result.put(key, label, param, (token,))
    # A quoted operand on a closed vocabulary must never disappear from the plan.
    # Catalogue names can also be quoted. Open text fields still bind exact parameters.
    for label in quoted:
        word = folded(label)
        if (
            word not in reserved
            and not any(word in names for names in result.mentions.values())
            and all(by_key[k] for k in names if columns[k]["type"] == "text")
        ):
            result.ambiguous = True

    for item in public:
        if item.id not in names:
            continue
        if item.type == "text" and not by_key[item.id]:
            for label in quoted:
                # A uniquely rebound display label already has a canonical
                # spelling and physical column. Do not invent new candidates.
                if folded(label) in displayed:
                    continue
                result.put(item.id, label, label)
        if item.type in ("number", "integer") and any(
            re.search(literal(n), text) for n in names[item.id]
        ):
            for n in numbers:
                if item.type == "number" or "." not in n:
                    result.put(item.id, n, n)
    return result
