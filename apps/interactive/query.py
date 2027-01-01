"""Compile only typed, scoped aggregates. SQL strings, casts and operators originate here."""

import calendar
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from time import perf_counter_ns
from zoneinfo import ZoneInfo

import sqlglot
from sqlglot import exp

from apps.interactive.catalogue import permit, snapshot
from apps.interactive.wire import Column, Metric, Proposal, Table, ordered_links, valid
from src.kestrel.http.contract import encode
from warehouse.compiler import Query
from warehouse.execution import time_limit

NUMERIC = {"number", "integer"}
DATES = {"date", "timestamp"}
OPS = {"eq": "=", "ne": "<>", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
FUNCTIONS = {"sum": "SUM", "avg": "AVG", "min": "MIN", "max": "MAX", "stddev": "STDDEV_SAMP"}
GRAINS = {"day", "week", "month", "quarter", "year"}


class Clarify(ValueError):
    pass


def check(ok, reason="calculation"):
    if not ok:
        raise Clarify(reason)


def quoted(name):
    valid(type(name) is str and 0 < len(name.encode()) <= 63 and not re.search(r"[%\x00-\x1F]", name))
    return '"' + name.replace('"', '""') + '"'


def typed(label, col):
    check(type(label) is str and len(label) <= 80 and (label or col.type == "text"), "filter")
    if col.type == "text":
        return label
    if col.type == "boolean":
        check(label in ("true", "false"), "filter")
        return label == "true"
    if col.type == "date":
        return date.fromisoformat(label)
    if col.type == "timestamp":
        return datetime.fromisoformat(label)
    if col.type in NUMERIC:
        check(re.fullmatch(r"-?\d{1,18}(?:\.\d{1,8})?", label), "filter")
        if col.type == "integer":
            check("." not in label, "filter")
            return int(label)
        return Decimal(label)
    raise Clarify("filter")


def calendar_shift(d, delta):
    year, month = divmod(d.year * 12 + d.month - 1 + delta, 12)
    check(1 <= year <= 9999, "date")
    return date(year, month + 1, min(d.day, calendar.monthrange(year, month + 1)[1]))


def periods(start, end, comparison):
    """Use whole calendar months when aligned. Intervals are always half-open."""
    months = (end.year - start.year) * 12 + end.month - start.month
    if comparison == "prior_year":
        return calendar_shift(start, -12), calendar_shift(end, -12), "12 months"
    if months > 0 and start.day == end.day == 1:
        return calendar_shift(start, -months), start, f"{months} months"
    check(start.toordinal() > (end - start).days, "date")
    return start - (end - start), start, f"{(end - start).days} days"


@dataclass(frozen=True)
class Output:
    query: Query
    labels: list
    types: list
    units: list
    dimensions: int
    relations: list
    used: set
    definitions: list
    aggregates: list
    currency_groups: list


class Compiler:
    def __init__(self, ctx, fragment, plan):
        self.ctx = ctx
        self.fragment = fragment
        self.plan = Proposal.model_validate(plan.model_dump()).scoped(ctx, previous=True)
        self.refs = ctx.refs()
        self.args = {}
        self.used = set()
        self.tables = []
        self.fields = []
        self.labels = []
        self.types = []
        self.units = []
        self.definitions = []
        self.aggregates = []
        self.currencies = set()
        self.date_zone = ctx.timezone
        self.available = {c.name: c.id for c in ctx.columns if c.table == plan.source}

    def bind(self, value):
        name = "p" + str(len(self.args))
        self.args[name] = value
        return f"%({name})s"

    def col(self, key):
        c = self.refs[key]
        valid(isinstance(c, Column))
        raw = self.fragment.columns[key]
        valid((raw["table"], raw["name"], raw["type"]) == (c.table, c.name, c.type))
        self.used.add((c.table, c.name))
        return c.table + "." + quoted(c.name)

    def table(self, alias):
        doc = self.fragment.tables[alias]
        valid(self.refs[alias].name == doc["schema"] + "." + doc["name"])
        self.tables.append((doc["schema"], doc["name"], alias))
        return quoted(doc["schema"]) + "." + quoted(doc["name"]) + " AS " + alias

    def relation(self):
        p = self.plan
        result = self.table(p.source)
        for left, target, right in ordered_links(p.source, p.links, self.refs):
            # Keep unmatched facts. A verified unique key on the target prevents fan-out.
            result += (
                " LEFT JOIN " + self.table(target) + " ON " + self.col(left) + " = " + self.col(right)
            )
        return result

    def predicate(self, key, op, value=None):
        c = self.refs[key]
        valid("filter" in c.roles)
        field = self.col(key)
        if op in ("is_null", "not_null"):
            return field + (" IS NULL" if op == "is_null" else " IS NOT NULL")
        check(c.type not in ("boolean", "text") or op in ("eq", "ne"), "filter")
        bound = self.bind(typed(value, c))
        return field + " " + OPS[op] + " " + bound

    def date_field(self):
        p = self.plan
        if not p.date:
            check(not p.start and p.grain == "none" and p.comparison == "none", "date")
            return ""
        obj = self.refs[p.date]
        check(obj.type in DATES and obj.table == p.source, "date")
        field = self.col(p.date)
        if obj.type == "timestamp":
            if "with time zone" in self.fragment.columns[p.date]["sql_type"]:
                field = f"({field} AT TIME ZONE {self.bind(self.date_zone)})"
            field = f"({field})::date"
        return field

    def unit(self, key, unit, currency):
        if not currency:
            return unit
        attr = self.available.get(currency)
        check(attr and self.refs[attr].type == "text", "units")
        fixed = [f.value for f in self.plan.filters if f.column == attr and f.op == "eq"]
        if len(fixed) == 1:
            label = self.refs[fixed[0]].label
            check(bool(self.fragment.parameters.get(fixed[0], label).strip()), "units")
            return label
        check(attr in self.plan.dimensions, "units")
        self.currencies.add(attr)
        return "by " + self.refs[attr].name

    def prepare_metric(self, ref, definition):
        p = self.plan
        check(definition["calendar"] == "gregorian" and definition["grain"], "date")
        check(set(definition["requires"]) <= set(self.available), "metric")
        check(not p.date or p.date == ref.date, "date")
        check(definition["operation"] in (*FUNCTIONS, "count", "count_distinct", "median"), "metric")
        key = self.available[definition["field"]]
        c = self.refs[key]
        check(definition["operation"] in c.aggregates, "metric")
        value = self.col(key)
        currency = self.fragment.columns[key]["rules"].get("currency")
        check(currency == definition.get("currency") and ref.unit == c.unit, "units")
        if subtract := definition.get("subtract"):
            b = self.available[subtract]
            other = self.refs[b]
            check(
                c.type in NUMERIC
                and other.type in NUMERIC
                and c.unit == other.unit
                and self.fragment.columns[b]["rules"].get("currency") == currency
                and definition["operation"] in other.aggregates,
                "units",
            )
            value = f"({value} - {self.col(b)})"
        conditions = []
        for field, v in definition.get("where", {}).items():
            conditions.append(self.predicate(self.available[field], "eq", v))
        for field, v in definition.get("exclude", {}).items():
            conditions.append(self.predicate(self.available[field], "ne", v))
        self.definitions.append(ref.definition)
        return (
            value,
            definition["operation"],
            conditions,
            ref.name,
            c.type,
            self.unit(key, ref.unit, currency),
        )

    def prepare_measure(self, item):
        obj = self.refs[item.ref]
        op = item.aggregate
        if isinstance(obj, Metric):
            return self.prepare_metric(obj, self.fragment.metrics[obj.id])
        if isinstance(obj, Table):
            return "*", "count", [], "Rows", "integer", "rows"
        name = op.replace("_", " ").title() + " · " + obj.name
        value = self.col(obj.id)
        if self.plan.calculation == "nulls":
            check(op == "count", "metric")
            return "*", "count", [value + " IS NULL"], "Missing · " + obj.name, "integer", "rows"
        unit = (
            "rows"
            if op.startswith("count")
            else self.unit(obj.id, obj.unit, self.fragment.columns[obj.id]["rules"].get("currency"))
        )
        return value, op, [], name, obj.type, unit

    def aggregate(self, value, op, conditions, period):
        if op == "count_distinct":
            text = f"COUNT(DISTINCT {value})"
        elif op == "count":
            text = f"COUNT({value})"
        elif op == "median":
            text = f"PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY {value})"
        else:
            valid(op in FUNCTIONS)
            text = f"{FUNCTIONS[op]}({value})"
        guards = conditions + ([period] if period else [])
        return text + (" FILTER (WHERE " + " AND ".join(guards) + ")" if guards else "")

    def output(self, label, dtype, unit, field):
        self.labels.append(label)
        self.types.append(dtype)
        self.units.append(unit)
        self.fields.append(field)

    def ranking_key(self, current, prior):
        """Match the requested ordering, including the sign of a decline."""
        p = self.plan
        if p.calculation not in ("growth", "decline") and p.comparison != "percent_change":
            return current
        check(prior and len(p.measures) == 1, "calculation")
        before = f"({prior})::numeric"
        after = f"({current})::numeric"
        difference = f"({before} - {after})" if p.calculation == "decline" else f"({after} - {before})"
        if p.comparison == "percent_change":
            return f"({difference} / NULLIF(ABS({before}),0))"
        return difference

    def build(self):
        p = self.plan
        valid(p.intent == "query" and p.measures and p.source)
        zones = {
            self.fragment.metrics[m.ref]["timezone"]
            for m in p.measures
            if m.ref in self.fragment.metrics
        }
        check(len(zones) <= 1, "date")
        if zones:
            self.date_zone = next(iter(zones))
        ZoneInfo(self.date_zone)
        relation = self.relation()
        where = [
            self.predicate(
                f.column,
                f.op,
                self.fragment.parameters.get(f.value, self.refs[f.value].label) if f.value else None,
            )
            for f in p.filters
        ]
        if self.fragment.cohort:
            key, members = self.fragment.cohort
            check(1 <= len(members) <= 100 and key in self.ctx.role("filter"), "filter")
            placeholders = ", ".join(self.bind(typed(value, self.refs[key])) for value in members)
            where.append(self.col(key) + " IN (" + placeholders + ")")
        when = self.date_field()
        current = prior = ""
        bucket = when
        if p.start:
            start, end = date.fromisoformat(p.start), date.fromisoformat(p.end_exclusive)
            current = f"({when} >= {self.bind(start)}::date AND {when} < {self.bind(end)}::date)"
            if p.comparison != "none":
                a, b, shift = periods(start, end, p.comparison)
                check(b <= start, "date")
                prior = f"({when} >= {self.bind(a)}::date AND {when} < {self.bind(b)}::date)"
                where.append(f"({current} OR {prior})")
                if p.grain != "none":
                    bucket = f"(CASE WHEN {current} THEN {when} ELSE ({when} + {self.bind(shift)}::interval)::date END)"
            else:
                where.append(current)
                current = ""
        else:
            check(p.comparison == "none", "date")
        groups = []
        if p.grain != "none":
            valid(p.grain in GRAINS)
            groups.append(f"DATE_TRUNC('{p.grain}', {bucket}::timestamp)::date AS d0")
            self.output(p.grain.title(), "date", "", "d0")
        group_keys = {}
        for key in p.dimensions:
            check(key != p.date or not groups, "grouping")
            c = self.refs[key]
            check(c.type != "other", "grouping")
            field = f"d{len(groups)}"
            group_keys[key] = field
            groups.append(self.col(key) + " AS " + field)
            self.output(c.name, c.type, c.unit, field)
        count = len(groups)
        check(count or p.rank == "none", "grouping")
        if p.calculation in ("nulls", "duplicates"):
            check(not prior and len(p.measures) == 1)
            if p.calculation == "duplicates":
                check(groups and p.measures[0].ref == p.source, "grouping")
            else:
                check(isinstance(self.refs[p.measures[0].ref], Column), "metric")
        if p.calculation in ("decline", "growth"):
            check(prior and len(p.measures) == 1, "date")
        if p.calculation in ("running_total", "percent_of_total"):
            check(
                not prior and count and (p.grain != "none" or p.calculation != "running_total"),
                "grouping",
            )
        selections = groups.copy()
        first_current = first_prior = ""
        having = ""
        outer = []
        for i, m in enumerate(p.measures):
            value, op, conditions, name, dtype, unit = self.prepare_measure(m)
            self.aggregates.append(op)
            if op.startswith("count"):
                dtype = "integer"
            elif op not in ("min", "max"):
                dtype = "number"
            if op == "sum":
                value = f"({value})::numeric"
            field = f"a{i}"
            now = self.aggregate(value, op, conditions, current)
            if i == 0:
                first_current = now
            selections.append(now + " AS " + field)
            self.output(name, dtype, unit, field)
            if prior:
                check(dtype in NUMERIC, "metric")
                prev = f"b{i}"
                then = self.aggregate(value, op, conditions, prior)
                if i == 0:
                    first_prior = then
                selections.append(then + " AS " + prev)
                self.output("Prior · " + name, dtype, unit, prev)
                ratio = f"ROUND((100::numeric * ({field}::numeric - {prev}::numeric)) / NULLIF(ABS({prev}::numeric),0), 6)"
                self.output("Change % · " + name, "number", "%", ratio + f" AS r{i}")
            if p.calculation in ("running_total", "percent_of_total"):
                check(op in ("sum", "count"), "metric")
                partition = (
                    list(group_keys.values())
                    if p.calculation == "running_total"
                    else [group_keys[k] for k in p.dimensions if k in self.currencies]
                )
                part = ("PARTITION BY " + ", ".join(partition) + " ") if partition else ""
                if p.calculation == "running_total":
                    expression = f"SUM({field}) OVER ({part}ORDER BY d0 ROWS UNBOUNDED PRECEDING)"
                    self.output("Running · " + name, "number", unit, expression + f" AS r{i}")
                else:
                    expression = (
                        f"ROUND(100::numeric * {field} / NULLIF(SUM({field}) OVER ({part}),0), 6)"
                    )
                    self.output("Share % · " + name, "number", "%", expression + f" AS r{i}")
        if self.currencies:
            check(p.rank == "none" and p.order == "auto", "units")
        if p.calculation == "duplicates":
            having = " HAVING COUNT(*) > 1"
        if p.calculation in ("decline", "growth"):
            outer.append("a0 < b0" if p.calculation == "decline" else "a0 > b0")
        ordering = None
        tied = self.fragment.include_ties
        if p.rank != "none" or p.order != "auto":
            check(p.rank != "same", "grouping")
            direction = "DESC" if p.rank == "top" or (p.rank == "none" and p.order == "desc") else "ASC"
            key = self.ranking_key("a0", "b0" if prior else "")
            ordering = f"{key} {direction} NULLS LAST"
            if p.rank != "none":
                outer.append(key + " IS NOT NULL")
            if tied:
                check(p.limit and len(p.measures) == 1, "grouping")
                value = self.ranking_key(first_current, first_prior)
                if p.calculation in ("growth", "decline"):
                    value = f"CASE WHEN {value} > 0 THEN {value} END"
                selections.append(f"RANK() OVER (ORDER BY {value} {direction} NULLS LAST) AS r9")
                outer.append("r9 <= " + self.bind(p.limit))
        base = "SELECT " + ", ".join(selections) + " FROM " + relation
        if where:
            base += " WHERE " + " AND ".join(where)
        if count:
            base += " GROUP BY " + ", ".join(str(i + 1) for i in range(count))
        sql = f"WITH grouped AS ({base}{having}) SELECT " + ", ".join(self.fields) + " FROM grouped"
        if outer:
            sql += " WHERE " + " AND ".join(outer)
        order = []
        if ordering:
            order.append(ordering)
        order += [f"d{i} ASC NULLS LAST" for i in range(count)]
        if order:
            sql += " ORDER BY " + ", ".join(order)
        cap = self.ctx.budget.rows if tied or not p.limit else p.limit
        sql += " LIMIT " + self.bind(cap + 1 if tied or not p.limit else cap)
        query = Query("interactive", sql, self.args, cap)
        check_sql(query, self.tables, self.used, len(self.fields))
        return Output(
            query,
            self.labels,
            self.types,
            self.units,
            count,
            self.tables,
            self.used,
            self.definitions,
            self.aggregates,
            sorted(p.dimensions.index(k) + (p.grain != "none") for k in self.currencies),
        )


NODES = frozenset(
    [
        "select",
        "alias",
        "from",
        "table",
        "tablealias",
        "placeholder",
        "column",
        "identifier",
        "where",
        "cast",
        "datatype",
        "literal",
        "star",
        "eq",
        "neq",
        "lt",
        "lte",
        "gt",
        "gte",
        "and",
        "or",
        "not",
        "paren",
        "sum",
        "count",
        "avg",
        "min",
        "max",
        "stddevsamp",
        "distinct",
        "group",
        "order",
        "ordered",
        "limit",
        "join",
        "with",
        "cte",
        "filter",
        "nullif",
        "div",
        "round",
        "abs",
        "add",
        "sub",
        "mul",
        "is",
        "null",
        "boolean",
        "having",
        "in",
        "case",
        "if",
        "date",
        "date_trunc",
        "datetrunc",
        "timestamptrunc",
        "attimezone",
        "interval",
        "var",
        "window",
        "rank",
        "windowspec",
        "withinGroup",
        "withingroup",
        "percentilecont",
        "datatypeparam",
    ]
)


def check_sql(query, relations, fields, width):
    """A second, structural check. Only the private compiler's result is ever submitted."""
    valid(len(query.sql) <= 16384 and 1 <= query.row_cap <= 100 and query.shape == "interactive")
    try:
        parsed = sqlglot.parse(query.sql, read="postgres", error_level=sqlglot.ErrorLevel.RAISE)
    except (sqlglot.errors.SqlglotError, RecursionError):
        raise ValueError("invalid_postgres") from None
    valid(len(parsed) == 1 and isinstance(parsed[0], exp.Select))
    tree = parsed[0]
    nodes = list(tree.walk())
    valid(len(nodes) <= 1536 and all(n.key in NODES and not n.comments for n in nodes))
    valid(len(list(tree.find_all(exp.Select))) == 2 and tree.args.get("limit") is not None)
    valid(len(tree.expressions) == width)
    valid({n.name for n in nodes if isinstance(n, exp.Placeholder)} == set(query.args))
    actual = [(t.db, t.name, t.alias) for t in tree.find_all(exp.Table)]
    valid(sorted(actual) == sorted([*relations, ("", "grouped", "")]))
    for join in tree.find_all(exp.Join):
        valid(join.side == "LEFT" and isinstance(join.args.get("on"), exp.EQ))
    referenced = set()
    for c in tree.find_all(exp.Column):
        if c.table:
            referenced.add((c.table, c.name))
        else:
            valid(re.fullmatch(r"[abdr][0-9]", c.name))
    valid(referenced == fields)


def compile_query(ctx, fragment, plan):
    return Compiler(ctx, fragment, plan).build()


def inspect(db, query, warehouse, deadline):
    """Extend the existing cost, join and sort bounds to all approved PostgreSQL heaps."""
    start = perf_counter_ns()
    budget = warehouse.budget
    try:
        time_limit(db, deadline, 2000)
        plan = db.execute("EXPLAIN (VERBOSE, FORMAT JSON) " + query.sql, query.args).fetchone()[0][0][
            "Plan"
        ]
        cost = budget.check(plan, fact_bound=lambda: 0)
        nodes = [plan]
        scans = []
        while nodes:
            node = nodes.pop()
            nodes.extend(node.get("Plans", []))
            if node["Node Type"] == "Seq Scan":
                scans.append((node.get("Schema"), node.get("Relation Name")))
            check(
                node["Node Type"]
                not in ("Foreign Scan", "Function Scan", "Custom Scan", "ModifyTable", "LockRows")
            )
        if scans:
            sizes = db.execute(
                """SELECT pg_catalog.pg_relation_size(r.oid) FROM unnest(%s::text[],%s::text[]) k(ns,rel)
                   JOIN pg_catalog.pg_namespace n ON n.nspname=k.ns
                   JOIN pg_catalog.pg_class r ON r.relnamespace=n.oid AND r.relname=k.rel
                   JOIN pg_catalog.pg_am am ON r.relam=am.oid
                   WHERE am.amname='heap' AND r.relkind IN ('r','m')""",
                ([s[0] for s in scans], [s[1] for s in scans]),
            ).fetchall()
            check(len(sizes) == len(scans) and sum(n // 24 for (n,) in sizes) <= budget.max_fact_scan)
    except Exception:
        warehouse.stats.record(query, "explain", 0, 0, 0, start, "rejected")
        raise
    warehouse.stats.record(query, "explain", cost, 0, 0, start)
    return cost


def scalar(value, dtype):
    if value is None:
        return None
    if dtype in NUMERIC:
        valid(type(value) in (int, float, Decimal))
        x = Decimal(str(value))
        valid(x.is_finite() and abs(x.adjusted()) <= 36)
        if dtype == "integer":
            valid(x == x.to_integral_value())
        with localcontext() as ctx:
            ctx.prec = 64
            return format(x.normalize(), "f")
    if dtype in DATES:
        valid(isinstance(value, date))
        return value.isoformat()
    if dtype == "boolean":
        valid(type(value) is bool)
        return str(value).lower()
    valid(type(value) is str and len(value) <= 240 and "\x00" not in value)
    return value


@dataclass(frozen=True)
class Checked:
    output: Output
    rows: list
    elapsed: int
    truncated: bool


def execute(warehouse, actor, ctx, fragment, plan, *, cancel):
    output = compile_query(ctx, fragment, plan)
    q = output.query
    started = perf_counter_ns()
    deadline = min(
        actor.expires_at, fragment.access.expires_at, datetime.now(UTC) + timedelta(seconds=4)
    )
    with warehouse.session(actor, cancel=cancel) as db:
        snapshot(db, fragment.access)
        db.execute("SET LOCAL search_path=pg_catalog; SET LOCAL work_mem='4MB'; SET LOCAL jit=off")
        permit(
            db.execute("SELECT current_user,current_setting('transaction_read_only')").fetchone()
            == ("k_executor", "on")
        )
        cost = inspect(db, q, warehouse, deadline)
        time_limit(db, deadline, 2000)
        rows = []
        size = 0
        truncated = False
        # A server cursor limits inflight rows, even on very wide grouping keys.
        with db.cursor(name="interactive_result") as cursor:
            cursor.itersize = 4
            cursor.execute(q.sql, q.args)
            for row in cursor:
                if cancel.cancelled:
                    raise InterruptedError("cancelled")
                if len(rows) == q.row_cap:
                    truncated = True
                    break
                values = [scalar(v, t) for v, t in zip(row, output.types, strict=True)]
                # A single blank bucket can contain amounts with unrelated units.
                check(all(values[i] and values[i].strip() for i in output.currency_groups), "units")
                size += len(encode(values, 4096)) + 1
                check(size <= 19000, "grouping")
                rows.append(values)
        if not output.dimensions:
            valid(len(rows) <= 1)
        else:
            valid(len({tuple(row[: output.dimensions]) for row in rows}) == len(rows))
        permit(datetime.now(UTC) < deadline)
        warehouse.stats.record(q, "execute", cost, len(rows), size, started)
    with warehouse.session(actor) as db:
        snapshot(db, fragment.access)
    return Checked(output, rows, (perf_counter_ns() - started) // 1_000_000, truncated)
