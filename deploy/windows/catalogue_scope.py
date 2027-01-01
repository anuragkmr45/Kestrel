"""Authorized, bounded metadata projection for catalogue-driven planning.

Identifiers are per-request labels. The application owns permissions, stable object identity,
certification, version binding, aliases, filter values and SQL. Never map these labels to SQL here.
"""
from datetime import date
import re
import unicodedata

from . import fixture, proposal, token_budget
from .fixture import Rejected
from .proposal import require

CAPABILITIES = ("query schema explain sql visualize dashboard filter group rank date join compare "
                "running_total percent_of_total nulls duplicates decline growth drill").split()
AGGREGATES = "count count_distinct sum avg min max stddev median".split()
ROLES = ("group", "filter", "date")
TYPES = ("number", "integer", "text", "date", "timestamp", "boolean", "other")
KINDS = ("table", "view", "materialized")
# Bounded *selected* fragments. These are independent of the size of the warehouse.
OBJECTS = {
    "tables": ("t", 6, "id name description kind"),
    "columns": ("c", 32, "id table name type description unit roles aggregates"),
    "links": ("j", 8, "id left right kind"),
    "metrics": ("m", 8, "id table name definition unit date dimensions"),
    "values": ("v", 20, "id column label"),
}
FIELDS = set("version question today locale timezone snapshot summary recent state budget capabilities".split()) | set(OBJECTS)
DATE = r"^([0-9]{4}-[0-9]{2}-[0-9]{2})?$"
RESTRICTED = re.compile(
    r"(?i)(?:\bselect\b.{0,500}\bfrom\b|\b(?:drop|alter|create|truncate)\s+(?:table|schema|role|database)\b"
    r"|\b(?:insert\s+into|delete\s+from|update\s+\S+\s+set|grant\s+.+\s+to)\b"
    r"|\b(?:postgres(?:ql)?|jdbc|dsn|private[_ -]?key|user(?:name)?|tenant_id|principal_id|host)\s*[:=]"
    r"|[\w.+-]+@[\w.-]+\.[a-z]{2,}|\b(?:\d{1,3}\.){3}\d{1,3}\b"
    r"|(?:[a-z0-9+/_-]{48,})|-----BEGIN|[{}]|[\u2028\u2029])")


def iso(value):
    require(type(value) is str and len(value) == 10 and re.fullmatch(DATE, value))
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise Rejected("invalid_fields") from None


def text(value, minimum, maximum):
    proposal.text(value, minimum, maximum)
    require(not RESTRICTED.search(unicodedata.normalize("NFKC", value)), "invalid_text")


def record(value, keys):
    require(type(value) is dict and set(value) == set(keys.split()))


def member(value, options):
    require(type(value) is str and value in options)
    return value


def items(value, limit):
    require(type(value) is list and len(value) <= limit)
    return value


def counts(budget):
    record(budget, "input output rows")
    token_budget.enforce_count(budget["input"], budget["output"])
    require(type(budget["rows"]) is int and 1 <= budget["rows"] <= 100)


class Scope:
    """Fail closed on broken references even for fields the question did not use."""
    def __init__(self, context):
        require(type(context) is dict and set(context) == FIELDS)
        self.context = context
        self.grants = proposal.subset(context["capabilities"], CAPABILITIES, len(CAPABILITIES))
        self.budget = context["budget"]
        counts(self.budget)
        index = {}
        for kind, (prefix, cap, fields) in OBJECTS.items():
            group = index[kind] = {}
            for n, row in enumerate(items(context[kind], cap), 1):
                record(row, fields)
                require(row["id"] == prefix + str(n))
                group[row["id"]] = row
        self.tables, self.columns, self.links, self.metrics, self.values = (index[k] for k in OBJECTS)
        for row in self.tables.values():
            text(row["name"], 1, 128)
            text(row["description"], 0, 200)
            member(row["kind"], KINDS)
        for row in self.columns.values():
            member(row["table"], self.tables)
            text(row["name"], 1, 128)
            member(row["type"], TYPES)
            text(row["description"], 0, 160)
            text(row["unit"], 0, 32)
            roles = proposal.subset(row["roles"], ROLES, len(ROLES))
            aggregates = proposal.subset(row["aggregates"], AGGREGATES, len(AGGREGATES))
            require("date" not in roles or row["type"] in ("date", "timestamp"))
            require(row["type"] in ("number", "integer") or
                    not aggregates.intersection({"sum", "avg", "median", "stddev"}))
        for row in self.links.values():
            left, right = [self.columns[member(row[k], self.columns)] for k in ("left", "right")]
            member(row["kind"], ("many_one", "one_one"))
            require(left["table"] != right["table"] and left["type"] == right["type"])
        for row in self.metrics.values():
            member(row["table"], self.tables)
            text(row["name"], 1, 128)
            text(row["definition"], 1, 240)
            text(row["unit"], 0, 32)
            if row["date"] != "":
                member(row["date"], self.role("date"))
                require(self.columns[row["date"]]["table"] == row["table"])
            proposal.subset(row["dimensions"], self.role("group"), len(self.columns))
        for row in self.values.values():
            member(row["column"], self.role("filter"))
            text(row["label"], 1, 80)

    def role(self, role):
        return [code for code, row in self.columns.items() if role in row["roles"]]

    def measures(self):
        # Table row counts need an explicit table selection. No implicit additive numeric fields.
        return {**{k: ["count"] for k in self.tables}, **{k: ["metric"] for k in self.metrics},
                **{k: row["aggregates"] for k, row in self.columns.items() if row["aggregates"]}}

    def graph(self, base, links):
        """Only an explicitly projected, non-cyclic path in the approved direction can add a table."""
        connected = {base}
        remaining = list(links)
        while remaining:
            for code in remaining:
                link = self.links[code]
                left, right = [self.columns[link[k]]["table"] for k in ("left", "right")]
                if left in connected or (link["kind"] == "one_one" and right in connected):
                    require(not (left in connected and right in connected))
                    connected.update((left, right))
                    remaining.remove(code)
                    break
            else:
                raise Rejected("invalid_fields")
        return connected


def parse(payload):
    record(payload, "model messages temperature stream max_tokens")
    require(payload["model"] == proposal.MODEL and payload["stream"] is False
            and type(payload["temperature"]) is int and payload["temperature"] == 0)
    token_budget.enforce_count(1, payload["max_tokens"])
    messages = items(payload["messages"], 1)
    require(len(messages) == 1)
    message = messages[0]
    record(message, "role content")
    content = message["content"]
    require(message["role"] == "user" and type(content) is str)
    require(len(content) <= 24000, "input_budget")
    try:
        context = fixture.decode(content.encode(), 24000)
        require(len(fixture.encode(payload)) <= fixture.MAX_BODY, "input_budget")
    except UnicodeError:
        raise Rejected("invalid_text") from None
    scope = Scope(context)
    require(context["budget"]["output"] == payload["max_tokens"], "output_budget")
    require(type(context["version"]) is int and context["version"] == 3)
    iso(context["today"])
    for name, pattern in (("locale", r"[a-zA-Z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,3}"),
                          ("timezone", r"[A-Za-z][a-zA-Z0-9_+-]*(?:/[a-zA-Z0-9_+-]+){0,3}"),
                          ("snapshot", r"[A-Za-z0-9_.-]{1,64}")):
        value = context[name]
        require(type(value) is str and len(value) <= 64 and re.fullmatch(pattern, value))
    text(context["question"], 1, 500)
    text(context["summary"], 0, 500)
    for previous in items(context["recent"], 3):
        text(previous, 1, 500)
    return scope
