"""Build a small authorized projection, never a database dump or a list of answer keys."""

import re
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo

from apps.interactive.catalogue import (
    Access,
    annotation,
    entries,
    identifiers,
    permit,
    query_keys,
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
        branch = claim["parent_id"]
        if not last and not branch and position > 1:
            parent = c.execute(
                """SELECT parent_id FROM kestrel.live_requests
                    WHERE thread_id=%s AND position=1 AND policy_revision=%s AND scope_version=%s
                    AND catalogue_id=%s AND expires_at>clock_timestamp()""",
                (thread, *scope),
            ).fetchone()
            branch = parent[0] if parent else None
        if not last and branch:
            last = c.execute(
                """SELECT result,policy_revision,scope_version,catalogue_id,expires_at>clock_timestamp()
                 FROM kestrel.live_requests WHERE command_id=%s AND phase='answered' AND result ? 'state'""",
                (branch,),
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
    """Hydrate a short path only when there is evidence for both ends."""
    ranked = rank(db, question, count=min(12, 2 * bounds.tables))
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
    # Expand at most two hops. Use an undirected search for candidates only.
    # The plan validator separately requires a directed, non-duplicating join.
    if ids and len(ids) < bounds.tables:
        paths = {oid: (oid,) for oid in ids}
        direction = {oid: 0 for oid in ids}
        frontier = list(ids)
        for _ in range(min(2, bounds.tables - 1)):
            found = []
            for a, _, b, _, kind, _ in relationships(db, frontier, both=False):
                for src, dst, way in ((a, b, 1), (b, a, -1)):
                    if src in frontier and dst not in paths:
                        # A shared parent is not an authorized path between two facts.
                        if kind != "one_one" and direction[src] not in (0, way):
                            continue
                        direction[dst] = direction[src] if kind == "one_one" else way
                        paths[dst] = (*paths[src], dst)
                        found.append(dst)
            if not found:
                break
            frontier = found[:12]
        for oid, score in ranked:
            path = paths.get(oid)
            if not path or score < min(11, ranked[0][1] * 0.40):
                continue
            if len(set(ids).union(path)) <= bounds.tables:
                for k in path:
                    add(k)
        if not focus:
            for k, score in ranked[:3]:
                if score >= ranked[0][1] * 0.70:
                    add(k)
        if set(terms(question)) & {
            "relationships",
            "relationship",
            "links",
            "joins",
            "related",
            "connected",
        }:
            for path in paths.values():
                if len(path) == 2:
                    add(path[-1])
    if not head and len(ids) > 1:
        # Tie-break equally relevant entities in the permitted direction. The
        # planner must still choose its source and supply the necessary edges.
        links = relationships(db, ids)
        parents = {right for _, _, right, _, kind, _ in links if kind == "many_one"}
        facts = {left for left, _, _, _, kind, _ in links if kind == "many_one"} - parents
        if len(facts) == 1 and ids[0] in parents:
            anchor = next(iter(facts))
            if dict(ranked).get(anchor, 0) >= ranked[0][1] * 0.9:
                ids.remove(anchor)
                ids.insert(0, anchor)
    if not ids:
        # No evidence. Give the planner only a small catalogue starting point,
        # and refuse numerical guessing in resolve() unless a source matches.
        ids = [
            r[0]
            for r in db.execute(
                "SELECT relation FROM insight.document WHERE category='table' ORDER BY relation LIMIT %s",
                (min(2, bounds.tables),),
            )
        ]
    docs = relations(db, ids)
    permit(docs and (not head or docs[0]["id"] == head))
    return docs, tuple([focus] if focus else [k for k, _ in ranked if k in ids])


def relevant_metrics(question, metrics, old, oid):
    """Keep certified choices that can help this turn, plus any referenced by the active state."""
    words = set(query_keys(question))
    keys = set(identifiers(question))
    if not words or keys & {
        "measure",
        "measures",
        "metric",
        "metrics",
        "definition",
        "definitions",
        "calculate",
    }:
        return metrics
    required = {v[2] for v in old if v[0] == "m" and v[1] == oid}
    selected = []
    for item, name, body in metrics:
        identifiers_for_metric = [name, *body.get("aliases", [])]
        labels = set(terms(" ".join(identifiers_for_metric)))
        meaningful = labels | set(query_keys(body["description"]))
        if item in required or keys & labels or words & meaningful:
            selected.append((item, name, body))
    return selected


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
    calendar_numbers = set(
        re.findall(r"(?i)\b(?:in|during|year|until|since|through|from|fy)\s+(\d{4})\b", question)
    )
    numbers = [
        n
        for n in re.findall(r"(?<![\w-])-?[0-9]{1,18}(?:\.[0-9]{1,8})?(?![\w-])", question)
        if n not in calendar_numbers
    ]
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
    labels = identifiers(question)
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
        metrics = relevant_metrics(question, metrics, old, oid)
        registry[k] = metrics
        required = [s.lower() for _, _, m in metrics for s in m["requires"]]
        share = max(len(preferred), bounds.columns // len(tables))
        if len(tables) <= 2:
            share = max(share, 10)
        limit = min(share, bounds.columns - len(projected))
        if limit <= 0:
            break
        allocated = entries(
            db, oid, "column", cap=limit, prefer=sorted(preferred), labels=labels + required
        )
        # Use stable physical order within each projection. A follow-up should not
        # renumber every measure just because the question contains a different noun.
        for att, name, detail in sorted(allocated, key=lambda row: int(row[0])):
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
    if len(encode(result.model_dump(include=fields))) > bounds.schema_bytes:
        # Only trim optional fields. A saved reference must still rebind in
        # Fragment.restore, otherwise the request stops before dispatch.
        if bounds.columns <= 8:
            raise ValueError("projection_too_large")
        smaller = replace(bounds, columns=max(8, bounds.columns // 2))
        return project(
            db,
            access,
            question=question,
            today=today,
            focus=focus,
            saved=saved,
            summary=summary,
            recent=prior,
            bounds=smaller,
        )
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
