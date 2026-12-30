"""Resolve a small approved dimension vocabulary. No scans of fact values."""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from apps.interactive.language import cues, folded, literal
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


def value_candidates(question, saved, columns, public, cap):
    result = Choices(cap)
    text = folded(question)
    normalized = cues(question)
    tokens = list(dict.fromkeys(re.findall(r"[^\W\d_]{5,40}", text)))[:36]
    quoted = re.findall(r"""["“‘']([^"”’']{1,80})["”’']""", question)
    calendar_numbers = set(
        re.findall(r"\b(?:in|during|year|until|since|through|from|fy)\s+(\d{4})\b", normalized)
    )
    numbers = [
        n
        for n in re.findall(r"(?<![\w-])-?[0-9]{1,18}(?:\.[0-9]{1,8})?(?![\w-])", normalized)
        if n not in calendar_numbers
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
                    if [c["id"], c["att"]] == value[1:3]:
                        param = by_key[key].get(value[3], value[3])
                        valid(param is not None)
                        result.put(key, value[3], param)
    occupied = []
    for word in sorted(aliases, key=len, reverse=True):
        for hit in re.finditer(literal(word), text):
            if any(start < hit.end() and end > hit.start() for start, end in occupied):
                continue
            occupied.append(hit.span())
            for key, label, param in aliases[word]:
                result.put(key, label, param, (word,))
    # Never turn a misspelled operation or metadata label into a filter. Fuzzy matching
    # is limited to explicitly referenced fields, quotes and strongly marked operands.
    reserved = {folded(n) for labels in names.values() for n in labels}
    for token in tokens:
        if token in aliases or token in reserved or not token.isalpha():
            continue
        explicit = token in {folded(q) for q in quoted} or re.search(
            r"\b(?:in|from|except|without|exclude|excluding|only|for|omit|is|equals)\s+"
            + literal(token),
            text,
        )
        if not explicit:
            continue
        matches = {
            entry for alias, entries in aliases.items() if near(token, alias) for entry in entries
        }
        if matches:
            for key, label, param in sorted(matches):
                result.put(key, label, param, (token,))
    for item in public:
        if item.id not in names:
            continue
        if item.type == "text" and not by_key[item.id]:
            for label in quoted:
                result.put(item.id, label, label)
        if item.type in ("number", "integer") and any(
            re.search(literal(n), text) for n in names[item.id]
        ):
            for n in numbers:
                if item.type == "number" or "." not in n:
                    result.put(item.id, n, n)
    return result
