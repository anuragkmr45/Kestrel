"""Build a small authorized projection, never a database dump or a list of answer keys."""

from dataclasses import dataclass, field, replace
from zoneinfo import ZoneInfo

from apps.interactive.catalogue import (
    Access,
    annotation,
    entries,
    identifiers,
    member_fields,
    permit,
    query_keys,
    rank,
    related_mentions,
    relations,
    relationships,
    requested_names,
    snapshot,
    source,
    terms,
)
from apps.interactive.catalogue import qualified as named_sources
from apps.interactive.entities import value_candidates
from apps.interactive.wire import (
    CAPABILITIES,
    Column,
    Context,
    Limits,
    Link,
    Metric,
    Proposal,
    Table,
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
    mentions: dict = field(default_factory=dict)
    parameters: dict = field(default_factory=dict)
    ambiguous: bool = False
    truncated_links: bool = False
    include_ties: bool = False
    interrupted: bool = False
    member_targets: dict = field(default_factory=dict)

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
            """SELECT result,policy_revision,scope_version,catalogue_id,expires_at>clock_timestamp(),
            phase FROM kestrel.live_requests WHERE thread_id=%s AND position<%s
            AND (phase<>'answered' OR result ? 'state') ORDER BY position DESC LIMIT 1""",
            (thread, position),
        ).fetchone()
        # An unresolved edit is a boundary even when the thread originated at a
        # branch. An older checkpoint must not appear current after that boundary.
        if last:
            if last[-1] != "answered" or last[1:-1] != (*scope, True):
                return None, "", [], True
            last = last[:-1]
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
               WHERE thread_id=%s AND position<%s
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
    # Do not reintroduce unanswered edits through the short text window after
    # a new self-contained query has established a verified checkpoint.
    history = []
    for question, phase in recent:
        if phase != "answered":
            break
        history.append(question)
    return saved, saved["summary"][:500] if saved else "", history[::-1], False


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
    members = {}
    overflow = False
    # Expand at most two hops. Use an undirected search for candidates only.
    # The plan validator separately requires a directed, non-duplicating join.
    if ids:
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
        # A high-scoring measure must not hide a directly requested field on
        # another authorized relation. Also works with a qualified or selected root.
        threshold = min(11, ranked[0][1] * 0.40) if ranked else 0.0
        strong = {oid for oid, score in ranked if score >= threshold}
        possible = [k for k in paths if k not in ids and k not in strong][:32]
        # Only approved public labels can draw in an otherwise unnamed
        # dimension. Do not follow a child edge to reach a second fact.
        members, overflow = member_fields(db, [oid for oid in paths if direction[oid] >= 0], question)
        valued = {oid for pairs in members.values() for oid, _ in pairs}
        direct = related_mentions(db, possible, question) | valued
        for oid in dict.fromkeys([oid for oid, _ in ranked] + sorted(direct)):
            path = paths.get(oid)
            if not path or oid not in strong | direct:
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
    return docs, tuple([focus] if focus else [k for k, _ in ranked if k in ids]), members, overflow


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


def metric_description(raw, definition):
    """Represent the approved operation and aliases inside the existing v3 budget."""
    kind = raw["operation"]
    field = annotation(raw["field"], 48)
    grain = annotation(raw["grain"], 48)
    suffix = f" v{raw['version']}, per {grain}."
    if field:
        suffix += f" {kind}({field})." if not raw.get("subtract") else f" {kind} of difference."
    aliases = annotation(", ".join(raw.get("aliases", [])), 48)
    if aliases:
        suffix += f" Also called {aliases}."
    return definition[: 240 - len(suffix)].rstrip() + suffix


def project(
    db, access, *, question, today, focus=None, saved=None, summary="", recent=(), bounds=Bounds()
):
    snapshot(db, access)
    clean(question)
    names = named_sources(question)
    if names and saved:
        old = saved["state"]
        anchor = old["bindings"][old["plan"]["source"]][1]
        previous = relations(db, [anchor])
        if not previous or (previous[0]["schema"] + "." + previous[0]["name"]).casefold() not in {
            x.casefold() for x in names
        }:
            # A different explicitly named source begins a fresh domain. Neither
            # old schema choices nor private summary text should reach that planner.
            saved, summary, recent = None, "", ()
    docs, matches, members, overflow = select_tables(db, question, focus, saved, bounds)
    tables = {f"t{i}": doc for i, doc in enumerate(docs, 1)}
    ids = {row["id"]: key for key, row in tables.items()}
    keys = {key: ["t", row["id"]] for key, row in tables.items()}
    available_edges = relationships(db, list(ids))
    edges = available_edges[: bounds.links]
    old = list(saved["state"]["bindings"].values()) if saved else []
    labels = requested_names(question)
    projected = []
    columns = {}
    registry = {}
    for k, doc in tables.items():
        oid = doc["id"]
        preferred = {str(a[2]) for a in old if a[0] == "c" and a[1] == oid}
        preferred.update(att for pairs in members.values() for rel, att in pairs if rel == oid)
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
            description = metric_description(raw, definition)
            metrics.append(
                Metric(
                    id=key,
                    table=k,
                    name=name,
                    definition=description,
                    unit=raw["unit"],
                    date=visible.get(raw.get("date"), ""),
                    dimensions=dimensions,
                )
            )
            definitions[key] = raw
            keys[key] = ["m", tables[k]["id"], item, raw["version"]]
    choices = value_candidates(question, saved, columns, projected, bounds.choices)
    targets = {}
    for word, pairs in members.items():
        bound = {reverse.get(("c", oid, int(att))) for oid, att in pairs}
        # A projection budget must not silently break a tie or drop a
        # condition. Only annotate phrases actually matched by this request.
        overflow |= None in bound
        if any(word in names for names in choices.mentions.values()):
            targets[word] = bound
    for choice in choices.values:
        keys[choice.id] = ["v", *keys[choice.column][1:], choice.label]
    fragment = Fragment(
        access,
        tables,
        columns,
        definitions,
        keys,
        saved,
        matches,
        mentions=choices.mentions,
        parameters=choices.parameters,
        ambiguous=choices.ambiguous or overflow,
        member_targets=targets,
        truncated_links=len(links) != len(available_edges),
    )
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
        "values": choices.values,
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
    saved, note, recent, interrupted = memory(control, actor, claim)
    today = claim["admitted_at"].astimezone(ZoneInfo(access.zone)).date().isoformat()
    with warehouse.session(actor) as db:
        request, fragment = project(
            db,
            access,
            question=claim["question"],
            today=today,
            focus=claim["focus"],
            saved=saved,
            summary=note,
            recent=recent,
        )
    return request, replace(fragment, interrupted=interrupted)
