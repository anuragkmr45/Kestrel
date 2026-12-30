"""Dynamic interactive v3. No fixed prompts, answer keys or SQL on the model channel."""

import re
from datetime import date
from typing import Literal
from unicodedata import category, normalize

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.kestrel.adapters.inference.projection import MODEL, ModelReply
from src.kestrel.http.contract import decode, encode

# Planner candidate bd78aaa. The pin covers the two reviewed planner sources, never a question.
MASK = "9e7ad0f392a420116fd02d18c201e07ba4594dca5ba4b740a673685bd74eda67"
ISO = r"^([0-9]{4}-[0-9]{2}-[0-9]{2})?$"
# No credentials, pasted queries, connection strings or model control tags.
PRIVATE = re.compile(
    r"(?i)://|-----BEGIN|[{}]|<\||</?(?:think|tool_call)>|[\u2028\u2029]"
    r"|\b(?:password|passwd|api[_ -]?key|authorization|secret|token|postgres(?:ql)?|jdbc|dsn|private[_ -]?key|user(?:name)?|tenant_id|principal_id|host)\s*[:=]"
    r"|\bbearer\s+\S+|\b(?:information_schema|pg_dump)\b|[a-z0-9+/_-]{48,}"
    r"|\bselect\b.{0,500}\bfrom\b|\b(?:drop|alter|create|truncate)\s+(?:table|schema|role|database)\b"
    r"|\b(?:insert\s+into|delete\s+from|update\s+\S+\s+set|grant\s+.+\s+to|copy .+ from stdin)\b"
    r"|[\w.+-]+@[\w.-]+\.[a-z]{2,}|\b(?:\d{1,3}\.){3}\d{1,3}\b"
)


def valid(value):
    if not value:
        raise ValueError("dynamic_shape")


def clean(value, cap=500, *, empty=False):
    valid(type(value) is str and len(value) <= cap and (empty or value.strip()))
    data = normalize("NFKC", value)
    valid(not PRIVATE.search(data) and not any(category(k).startswith("C") for k in data))
    return value


CAPABILITIES = [
    "query",
    "schema",
    "explain",
    "sql",
    "visualize",
    "dashboard",
    "filter",
    "group",
    "rank",
    "date",
    "join",
    "compare",
    "running_total",
    "percent_of_total",
    "nulls",
    "duplicates",
    "decline",
    "growth",
    "drill",
]
AGGREGATES = ["count", "count_distinct", "sum", "avg", "min", "max", "stddev", "median"]
Chart = Literal["auto", "table", "kpi", "bar", "line", "stacked", "histogram"]


def unique(values):
    valid(len(values) == len(set(values)))
    return set(values)


class Exact(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, revalidate_instances="always")


class Table(Exact):
    id: str
    name: str
    description: str
    kind: Literal["table", "view", "materialized"]


class Column(Exact):
    id: str
    table: str
    name: str
    type: Literal["number", "integer", "text", "date", "timestamp", "boolean", "other"]
    description: str
    unit: str
    roles: list[Literal["group", "filter", "date"]]
    aggregates: list[str]


class Link(Exact):
    id: str
    left: str
    right: str
    kind: Literal["many_one", "one_one"]


class Metric(Exact):
    id: str
    table: str
    name: str
    definition: str
    unit: str
    date: str
    dimensions: list[str] = Field(max_length=32)


class Value(Exact):
    id: str
    column: str
    label: str


class Measure(Exact):
    ref: str = Field(pattern=r"^[mct][1-9][0-9]?$")
    aggregate: Literal[
        "metric", "count", "count_distinct", "sum", "avg", "min", "max", "stddev", "median"
    ]


class Filter(Exact):
    column: str = Field(pattern=r"^c[1-9][0-9]?$")
    op: Literal["eq", "ne", "gt", "ge", "lt", "le", "is_null", "not_null"]
    value: str = Field(pattern=r"^(v[1-9][0-9]?)?$")


class Proposal(Exact):
    intent: Literal[
        "query", "schema", "explain", "sql", "visualize", "dashboard", "clarify", "unsupported"
    ]
    source: str = Field(pattern=r"^(t[1-6])?$")
    measures: list[Measure] = Field(max_length=3)
    dimensions: list[str] = Field(max_length=4)
    links: list[str] = Field(max_length=5)
    date: str
    grain: Literal["none", "day", "week", "month", "quarter", "year"]
    start: str = Field(pattern=ISO)
    end_exclusive: str = Field(pattern=ISO)
    edit: Literal["inherit", "add", "replace", "clear", "exclude_first"]
    filters: list[Filter] = Field(max_length=6)
    rank: Literal["none", "top", "bottom", "same"]
    limit: int = Field(ge=0, le=100)
    order: Literal["auto", "asc", "desc"]
    comparison: Literal["none", "prior_period", "prior_year", "percent_change"]
    calculation: Literal[
        "none", "running_total", "percent_of_total", "nulls", "duplicates", "decline", "growth", "drill"
    ]
    chart: Chart
    follow_up: bool
    reason: Literal[
        "none",
        "metric",
        "date",
        "grouping",
        "filter",
        "scope",
        "unavailable",
        "ambiguous",
        "tables",
        "columns",
        "relationships",
        "calculation",
        "units",
    ]

    @model_validator(mode="after")
    def consistent(self):
        if self.start or self.end_exclusive:
            valid(date.fromisoformat(self.start) < date.fromisoformat(self.end_exclusive))
        valid(bool(self.limit) == (self.rank in ("top", "bottom")))
        unique(self.measures)
        unique(self.filters)
        unique(self.dimensions)
        unique(self.links)
        return self

    def scoped(self, ctx, *, previous=False):
        grants = set(ctx.capabilities)
        valid(self.intent in grants | {"clarify", "unsupported"})
        valid(self.calculation == "none" or self.calculation in grants)
        valid(self.limit <= ctx.budget.rows)
        for used, name in (
            (self.rank != "none", "rank"),
            (self.grain != "none" or self.start or self.date, "date"),
            (self.filters or self.edit != "inherit", "filter"),
            (self.comparison != "none", "compare"),
            (self.links, "join"),
            (self.dimensions, "group"),
        ):
            valid(not used or name in grants)
        refs = ctx.refs()
        valid(not self.source or isinstance(refs.get(self.source), Table))
        valid(not self.date or self.date in ctx.role("date"))
        valid(set(self.dimensions) <= ctx.role("group"))
        valid(set(self.links) <= {link.id for link in ctx.links})
        for f in self.filters:
            valid(f.column in ctx.role("filter"))
            if f.op in ("is_null", "not_null"):
                valid(not f.value)
            else:
                val = refs.get(f.value)
                valid(isinstance(val, Value) and val.column == f.column)
        for item in self.measures:
            obj = refs.get(item.ref)
            valid(
                isinstance(obj, Table)
                and item.aggregate == "count"
                or isinstance(obj, Metric)
                and item.aggregate == "metric"
                or isinstance(obj, Column)
                and item.aggregate in obj.aggregates
            )
        valid(previous or not self.follow_up or ctx.state)
        if self.intent != "query":
            valid(
                not previous
                and not (
                    self.measures
                    or self.dimensions
                    or self.links
                    or self.filters
                    or self.date
                    or self.start
                    or self.limit
                )
                and self.grain == "none"
                and self.edit == "inherit"
                and self.rank == "none"
                and self.order == "auto"
                and self.comparison == "none"
                and self.calculation == "none"
            )
            valid(self.intent not in ("dashboard", "visualize") or ctx.state is not None)
            return self
        valid(self.reason == "none")
        prior = ctx.state if self.follow_up and not previous else None
        base = self.source or (prior.source if prior else "")
        measures = self.measures or (prior.measures if prior else [])
        links = self.links or (prior.links if prior else [])
        valid(base and measures and (not prior or base == prior.source))
        valid(previous or bool(self.filters) == (self.edit in ("add", "replace")))
        valid(previous or prior or self.rank != "same" and self.edit not in ("exclude_first", "clear"))
        connected = {base}
        for _, target, _ in ordered_links(base, links, refs):
            connected.add(target)
        for key in (
            self.dimensions + [f.column for f in self.filters] + ([self.date] if self.date else [])
        ):
            valid(refs[key].table in connected)
        for item in measures:
            obj = refs[item.ref]
            valid((obj.id if isinstance(obj, Table) else obj.table) == base)
            if isinstance(obj, Metric):
                valid(set(self.dimensions) <= set(obj.dimensions))
        return self


def ordered_links(base, selected, refs):
    """Admit each target once. Reverse only proven one-to-one edges."""
    connected = {base}
    remaining = list(selected)
    while remaining:
        for key in remaining:
            edge = refs[key]
            left, right = edge.left, edge.right
            a, b = refs[left].table, refs[right].table
            if b in connected and edge.kind == "one_one":
                a, b, left, right = b, a, right, left
            if a in connected:
                valid(b not in connected)
                connected.add(b)
                remaining.remove(key)
                yield left, b, right
                break
        else:
            raise ValueError("unreachable_link")


class Limits(Exact):
    input: int = Field(ge=1, le=6144)
    output: int = Field(ge=1, le=2048)
    rows: int = Field(ge=1, le=100)


class Context(Exact):
    version: int
    question: str
    today: str = Field(pattern=ISO)
    locale: str = Field(max_length=64, pattern=r"^[a-zA-Z]{2,8}(-[A-Za-z0-9]{1,8}){0,3}$")
    timezone: str = Field(max_length=64, pattern=r"^[a-zA-Z][a-zA-Z0-9_+-]*(/[a-zA-Z0-9_+-]+){0,3}$")
    snapshot: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")
    summary: str
    recent: list[str] = Field(max_length=3)
    state: Proposal | None
    budget: Limits
    capabilities: list[str]
    tables: list[Table] = Field(max_length=6)
    columns: list[Column] = Field(max_length=32)
    links: list[Link] = Field(max_length=8)
    metrics: list[Metric] = Field(max_length=8)
    values: list[Value] = Field(max_length=20)

    def role(self, role):
        return {c.id for c in self.columns if role in c.roles}

    def refs(self):
        return {
            x.id: x
            for xs in (self.tables, self.columns, self.links, self.metrics, self.values)
            for x in xs
        }

    @model_validator(mode="after")
    def bounded(self):
        valid(self.version == 3 and date.fromisoformat(self.today).isoformat() == self.today)
        clean(self.question)
        clean(self.summary, empty=True)
        for old in self.recent:
            clean(old)
        valid(unique(self.capabilities) <= set(CAPABILITIES))
        for prefix, items in zip(
            "tcjmv", (self.tables, self.columns, self.links, self.metrics, self.values), strict=True
        ):
            valid(all(row.id == f"{prefix}{i}" for i, row in enumerate(items, 1)))
        refs = self.refs()
        for obj in [*self.tables, *self.columns, *self.metrics]:
            clean(obj.name, 128)
            if not isinstance(obj, Metric):
                clean(obj.description, 160 if isinstance(obj, Column) else 200, empty=True)
            if not isinstance(obj, Table):
                valid(isinstance(refs.get(obj.table), Table))
                clean(obj.unit, 32, empty=True)
        for c in self.columns:
            unique(c.roles)
            valid("date" not in c.roles or c.type in ("date", "timestamp"))
            valid(unique(c.aggregates) <= set(AGGREGATES))
            valid(
                c.type in ("integer", "number")
                or not set(c.aggregates) & {"avg", "sum", "stddev", "median"}
            )
        for m in self.metrics:
            clean(m.definition, 240)
            valid(not m.date or m.date in self.role("date") and refs[m.date].table == m.table)
            valid(unique(m.dimensions) <= self.role("group"))
        for link in self.links:
            valid(all(isinstance(refs.get(key), Column) for key in (link.left, link.right)))
            valid(
                refs[link.left].table != refs[link.right].table
                and refs[link.left].type == refs[link.right].type
            )
        for v in self.values:
            valid(v.column in self.role("filter"))
            clean(v.label, 80)
        if self.state:
            self.state.scoped(self, previous=True)
        return self

    def payload(self):
        content = encode(self.model_dump(), 24000).decode()
        return encode(
            {
                "model": MODEL,
                "messages": [{"role": "user", "content": content}],
                "temperature": 0,
                "stream": False,
                "max_tokens": self.budget.output,
            },
            32768,
        )

    @classmethod
    def read(cls, raw):
        doc = decode(raw, 32768)
        try:
            content = doc["messages"][0]["content"]
            context = cls.model_validate(decode(content.encode(), 24000))
            valid(context.payload() == raw)
            return context
        except (AttributeError, KeyError, TypeError, IndexError) as exc:
            raise ValueError("dynamic_shape") from exc


class Usage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    prompt_tokens: int = Field(ge=1, le=6144)
    completion_tokens: int = Field(ge=1, le=2048)
    total_tokens: int = Field(ge=2, le=8192)

    @model_validator(mode="after")
    def consistent(self):
        valid(self.total_tokens == self.prompt_tokens + self.completion_tokens)
        return self


class SettledRejection(Exact):
    """GPU-CONTINUOUS-010. This receipt can never be interpreted as a plan."""

    status: Literal["rejected"]
    reason: Literal["invalid_plan"]
    usage: Usage

    @classmethod
    def read(cls, document, context):
        rejection = cls.model_validate(document)
        valid(rejection.usage.prompt_tokens <= context.budget.input)
        valid(rejection.usage.completion_tokens <= context.budget.output)
        return rejection


def receipt_bytes(correlation, *, rejected=False):
    """Committed personal pairs are ordered. Valid and rejected outcomes cannot collide."""
    from uuid import UUID

    valid(type(correlation) is str and str(UUID(correlation, version=4)) == correlation)
    valid(type(rejected) is bool)
    return (("rejected:" if rejected else "") + correlation + "\n").encode("ascii")


class Completion(ModelReply):
    usage: Usage

    @classmethod
    def read(cls, raw, context):
        envelope = cls.model_validate(decode(raw, 24000))
        valid(re.fullmatch("chatcmpl-[0-9a-f]{32}", envelope.id))
        value = decode(envelope.choices[0].message.content.encode(), 8192)
        plan = Proposal.model_validate(value).scoped(context)
        valid(envelope.usage.prompt_tokens <= context.budget.input)
        valid(envelope.usage.completion_tokens <= context.budget.output)
        return plan, envelope.usage
