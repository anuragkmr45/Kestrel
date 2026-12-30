"""Build a small authorized projection, never a database dump or a list of answer keys."""

import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from apps.interactive.catalogue import (
    Access,
    annotation,
    entries,
    permit,
    rank,
    relations,
    relationships,
    snapshot,
    source,
    terms,
)
from apps.interactive.wire import (
    CAPABILITIES,
    Column,
    Context,
    Limits,
    Link,
    Metric,
    Proposal,
    Table,
    Value,
    clean,
    valid,
)
from src.kestrel.http.contract import encode
from src.kestrel.store import scoped


@dataclass(frozen=True)
class Bounds:
    # Hard caps are independent of total schemas or warehouse size.
    tables: int = 4
    columns: int = 18
    links: int = 6
    metrics: int = 5
    choices: int = 12
    schema_bytes: int = 4400
    rows: int = 100
    input_tokens: int = 6144
    output_tokens: int = 2048

    def __post_init__(self):
        for n, cap in (
            (self.tables, 6),
            (self.columns, 32),
            (self.links, 8),
            (self.metrics, 8),
            (self.choices, 20),
            (self.schema_bytes, 6500),
            (self.rows, 100),
            (self.input_tokens, 6144),
            (self.output_tokens, 2048),
        ):
            valid(type(n) is int and 1 <= n <= cap)


@dataclass(frozen=True)
class Fragment:
    access: Access
    tables: dict
    columns: dict
    metrics: dict
    keys: dict
    saved: dict | None
    matches: tuple
    cohort: tuple | None = None

    def checkpoint(self, plan):
        refs = [plan.source, *plan.dimensions, *plan.links, plan.date]
        refs += [m.ref for m in plan.measures]
        refs += [key for f in plan.filters for key in (f.column, f.value)]
        return {"plan": plan.model_dump(), "bindings": {k: self.keys[k] for k in refs if k}}

    def restore(self):
        if not self.saved:
            return None
        stored = self.saved["state"]
        reverse = {tuple(value): key for key, value in self.keys.items()}

        def link(key):
            if not key:
                return ""
            pair = tuple(stored["bindings"][key])
            permit(pair in reverse)
            return reverse[pair]

        old = Proposal.model_validate(stored["plan"]).model_dump()
        for key in ("source", "date"):
            old[key] = link(old[key])
        for key in ("dimensions", "links"):
            old[key] = [link(alias) for alias in old[key]]
        for m in old["measures"]:
            m["ref"] = link(m["ref"])
        for f in old["filters"]:
            f["column"], f["value"] = link(f["column"]), link(f["value"])
        return Proposal.model_validate(old)


def memory(control, actor, claim):
    """A typed checkpoint plus bounded preceding questions. Never forward prior result rows."""
    scope = (claim["policy_revision"], claim["scope_version"], claim["catalogue_id"])
    thread, position = claim["thread_id"], claim["position"]
    with scoped(control, actor, "createTurn") as c:
        last = c.execute(
            """SELECT result,policy_revision,scope_version,catalogue_id,expires_at>clock_timestamp()
            FROM kestrel.live_requests WHERE thread_id=%s AND position<%s AND phase='answered'
            AND result ? 'state' ORDER BY position DESC LIMIT 1""",
            (thread, position),
        ).fetchone()
        if not last and claim["parent_id"]:
            last = c.execute(
                """SELECT result,policy_revision,scope_version,catalogue_id,expires_at>clock_timestamp()
                 FROM kestrel.live_requests WHERE command_id=%s AND phase='answered' AND result ? 'state'""",
                (claim["parent_id"],),
            ).fetchone()
            permit(last and last[1:] == (*scope, True))
        recent = c.execute(
            """SELECT question,phase FROM kestrel.live_requests
               WHERE thread_id=%s AND position<%s AND phase IN ('answered','clarify')
               AND policy_revision=%s AND scope_version=%s AND catalogue_id=%s AND expires_at>clock_timestamp()
               ORDER BY position DESC LIMIT 3""",
            (thread, position, *scope),
        ).fetchall()
    saved = last[0] if last and last[1:] == (*scope, True) else None
    if (
        saved
        and claim["focus"]
        and saved["state"]["bindings"][saved["state"]["plan"]["source"]][1] != claim["focus"]
    ):
        saved, recent = None, []
    notes = []
    if saved:
        notes.append(saved["summary"])
    if recent and recent[0][1] == "clarify":
        notes.append("The previous analysis needs clarification.")
    return saved, " ".join(notes)[:500], [q for q, _ in reversed(recent)]


def select_tables(db, question, focus, saved, bounds):
    ranked = rank(db, question)
    old = saved["state"]["bindings"] if saved else {}
    ids = []

    def add(oid):
        if oid and oid not in ids and len(ids) < bounds.tables:
            ids.append(oid)

    add(focus)
    if saved:
        add(old[saved["state"]["plan"]["source"]][1])
        for coord in old.values():
            if coord[0] == "j":
                add(coord[1])
                add(coord[3])
    head = ids[0] if ids else None
    if ranked and not focus:
        add(ranked[0][0])
    if ids:
        neighbours = relationships(db, ids, both=False)
        # Bring in relevant neighbors before expanding to another domain.
        related = {k for link in neighbours for k in (link[0], link[2])}
        for k, _ in ranked:
            if k in related:
                add(k)
        if not focus:
            for k, score in ranked[:3]:
                if score >= ranked[0][1] * 0.55:
                    add(k)
        if len(ids) < bounds.tables:
            for link in neighbours:
                if link[0] in ids:
                    add(link[2])
    if not ids:
        ids = [
            r[0]
            for r in db.execute(
                "SELECT relation FROM insight.document WHERE category='table' ORDER BY relation LIMIT %s",
                (bounds.tables,),
            )
        ]
    docs = relations(db, ids)
    permit(docs and (not head or docs[0]["id"] == head))
    return docs, tuple([focus] if focus else [k for k, _ in ranked])


def value_candidates(question, saved, columns, public, cap):
    found = []

    def put(key, label):
        if len(found) < cap and (key, label) not in found:
            clean(label, 80)
            found.append((key, label))

    if saved:
        for value in saved["state"]["bindings"].values():
            if value[0] == "v":
                for key, c in columns.items():
                    if [c["id"], c["att"]] == value[1:3]:
                        put(key, value[3])
    for item in public:
        if "filter" not in item.roles:
            continue
        for label in columns[item.id]["rules"].get("values", []):
            if re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", question, re.IGNORECASE):
                put(item.id, label)
    quoted = re.findall(r"""["“‘']([^"”’']{1,80})["”’']""", question)
    numbers = re.findall(r"(?<![\w-])-?[0-9]{1,18}(?:\.[0-9]{1,8})?(?![\w-])", question)
    for item in public:
        if "filter" not in item.roles:
            continue
        rule = columns[item.id]["rules"]
        if item.type == "text" and not rule.get("values"):
            for label in quoted:
                put(item.id, label)
        if item.type in ("number", "integer") and set(terms(item.name)) & set(terms(question)):
            for n in numbers:
                if item.type == "number" or "." not in n:
                    put(item.id, n)
    return [Value(id=f"v{i}", column=k, label=s) for i, (k, s) in enumerate(found, 1)]


def project(
    db, access, *, question, today, focus=None, saved=None, summary="", recent=(), bounds=Bounds()
):
    snapshot(db, access)
    clean(question)
    docs, matches = select_tables(db, question, focus, saved, bounds)
    tables = {f"t{i}": doc for i, doc in enumerate(docs, 1)}
    ids = {row["id"]: key for key, row in tables.items()}
    keys = {key: ["t", row["id"]] for key, row in tables.items()}
    edges = relationships(db, list(ids))[: bounds.links]
    old = list(saved["state"]["bindings"].values()) if saved else []
    labels = terms(question)
    projected = []
    columns = {}
    registry = {}
    for k, doc in tables.items():
        oid = doc["id"]
        preferred = {str(a[2]) for a in old if a[0] == "c" and a[1] == oid}
        for left, att, right, att2, *_ in edges:
            if left == oid:
                preferred.add(str(att))
            if right == oid:
                preferred.add(str(att2))
        metrics = entries(
            db,
            oid,
            "metric",
            cap=bounds.metrics,
            labels=labels,
            prefer=[a[2] for a in old if a[0] == "m" and a[1] == oid],
        )
        registry[k] = metrics
        required = [s.lower() for _, _, m in metrics for s in m["requires"]]
        share = max(len(preferred), bounds.columns // len(tables))
        if len(tables) <= 2:
            share = max(share, 10)
        limit = min(share, bounds.columns - len(projected))
        if limit <= 0:
            break
        for att, name, detail in entries(
            db, oid, "column", cap=limit, prefer=sorted(preferred), labels=labels + required
        ):
            c = f"c{len(projected) + 1}"
            rules = detail["rules"]
            columns[c] = dict(detail, id=oid, att=int(att), name=name, table=k)
            keys[c] = ["c", oid, int(att)]
            desc = annotation(detail["description"], 72)
            synonyms = annotation(", ".join(rules.get("aliases", [])), 36)
            if rules.get("currency"):
                desc += f" Separate by {rules['currency']}."
            projected.append(
                Column(
                    id=c,
                    table=k,
                    name=name,
                    type=detail["type"],
                    description=f"{desc} {synonyms}".strip(),
                    unit=rules.get("unit", ""),
                    roles=rules.get("roles", []),
                    aggregates=rules.get("aggregates", ["count"]),
                )
            )
    reverse = {tuple(v): k for k, v in keys.items()}
    links = []
    for a, x, b, y, kind, _ in edges:
        first, second = reverse.get(("c", a, x)), reverse.get(("c", b, y))
        if first and second:
            key = f"j{len(links) + 1}"
            links.append(Link(id=key, left=first, right=second, kind=kind))
            keys[key] = ["j", a, x, b, y]
    metrics = []
    definitions = {}
    for k, items in registry.items():
        for item, name, raw in items:
            visible = {x.name: x.id for x in projected if x.table == k}
            if not set(raw["requires"]) <= set(visible) or len(metrics) >= bounds.metrics:
                continue
            dimensions = []
            for c in projected:
                t = tables[c.table]
                qualified = f"{t['schema']}.{t['name']}.{c.name}"
                if c.table == k and c.name in raw["dimensions"] or qualified in raw["dimensions"]:
                    dimensions.append(c.id)
            key = f"m{len(metrics) + 1}"
            definition = annotation(raw["description"], 150)
            if not definition:
                continue
            metrics.append(
                Metric(
                    id=key,
                    table=k,
                    name=name,
                    definition=f"{definition} v{raw['version']}, per {raw['grain']}.",
                    unit=raw["unit"],
                    date=visible.get(raw.get("date"), ""),
                    dimensions=dimensions,
                )
            )
            definitions[key] = raw
            keys[key] = ["m", tables[k]["id"], item, raw["version"]]
    choices = value_candidates(question, saved, columns, projected, bounds.choices)
    for choice in choices:
        keys[choice.id] = ["v", *keys[choice.column][1:], choice.label]
    fragment = Fragment(access, tables, columns, definitions, keys, saved, matches)
    state = fragment.restore()
    capabilities = [k for k in CAPABILITIES if access.inspect or k != "sql"]
    metadata = {
        "tables": [
            Table(
                id=k,
                name=f"{d['schema']}.{d['name']}",
                kind=d["kind"],
                description=annotation(d["description"], 90),
            )
            for k, d in tables.items()
        ],
        "columns": projected,
        "links": links,
        "metrics": metrics,
        "values": choices,
        "capabilities": capabilities,
    }
    prior = list(recent)
    while prior and len(encode([summary, prior, question])) > 760:
        prior.pop(0)
    if len(encode([summary, question])) > 760:
        summary = ""
    result = Context(
        version=3,
        question=question,
        today=today,
        locale=access.locale,
        timezone=access.zone,
        snapshot=access.release.hex,
        summary=summary,
        recent=prior,
        state=state,
        budget=Limits(input=bounds.input_tokens, output=bounds.output_tokens, rows=bounds.rows),
        **metadata,
    )
    fields = set(metadata)
    if len(encode(result.model_dump(include=fields))) > bounds.schema_bytes:
        for c in metadata["columns"]:
            if c.description and not columns[c.id]["rules"].get("currency"):
                metadata["columns"][int(c.id[1:]) - 1] = c.model_copy(update={"description": ""})
        result = Context.model_validate({**result.model_dump(), **metadata})
    valid(len(encode(result.model_dump(include=fields))) <= bounds.schema_bytes)
    return result, fragment


def context(control, warehouse, actor, claim):
    access = source(warehouse, actor, claim)
    saved, note, recent = memory(control, actor, claim)
    today = claim["admitted_at"].astimezone(ZoneInfo(access.zone)).date().isoformat()
    with warehouse.session(actor) as db:
        return project(
            db,
            access,
            question=claim["question"],
            today=today,
            focus=claim["focus"],
            saved=saved,
            summary=note,
            recent=recent,
        )
