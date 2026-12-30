"""Scoped PostgreSQL schema search. Only small ranked fragments cross the database boundary."""

import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from apps.interactive.wire import clean, valid
from src.kestrel.http.contract import encode


@dataclass(frozen=True)
class Access:
    scope_version: UUID
    expires_at: datetime
    locale: str
    zone: str
    inspect: bool
    release: UUID


def permit(ok):
    if not ok:
        raise PermissionError("stale_or_unavailable")


def snapshot(db, expected=None):
    row = db.execute("""SELECT version,expires_at,locale,zone,can_inspect,revision
                      FROM insight.current_scope""").fetchone()
    permit(row)
    result = Access(*row)
    if expected:
        permit(expected == result)
    return result


def source(warehouse, actor, claim=None):
    permit(actor.allows("analyze") and actor.allows("read_result"))
    with warehouse.session(actor) as db:
        item = snapshot(db)
    if claim:
        permit(
            item.scope_version == claim["scope_version"]
            and item.expires_at >= claim["expires_at"]
            and item.release == claim["catalogue_id"]
            and str(claim["policy_revision"]) == str(actor.policy_revision)
        )
    ZoneInfo(item.zone)
    return item


def annotation(text, cap=120):
    # Descriptions and aliases are data. Never paste database commands or instructions into a prompt.
    if not text:
        return ""
    try:
        raw = clean(text, 2048)
        if re.search(
            r"(?i)\b(?:ignore|override|disregard|prompt|instruction[s]?|assistant|system|developer|execute|reveal|tool_call)\b",
            raw,
        ):
            return ""
        return raw[:cap]
    except ValueError:
        return ""


def terms(text):
    return list(
        dict.fromkeys(re.findall(r"[\w]+", text.lower()) + re.findall(r"[^\W_]+", text.lower()))
    )[:32]


def rank(db, text, count=6, domain=""):
    """Rank identifiers, certified aliases, descriptions and domains. Fuzzy is a rescue path."""
    keys = terms(text)
    if not keys:
        return []
    valid(1 <= count <= 12)
    search = "|".join(k for k in keys if len(k) > 1 and k.isalnum()) or "''"
    rows = db.execute(
        """WITH q AS (SELECT to_tsquery('english',%s) AS ts), matches AS (
          SELECT relation,category,item,
            (CASE WHEN lower(label)=ANY(%s) THEN 9 ELSE 0 END
             +CASE WHEN lower(domain)=ANY(%s) THEN 3 ELSE 0 END
             +CASE WHEN category='metric' AND terms @@ ts THEN 3 ELSE 0 END
             +CASE WHEN category='table' AND terms @@ ts THEN 2 ELSE 0 END
             +ts_rank_cd(terms,ts)*8) AS relevance
          FROM insight.document, q WHERE (%s='' OR domain=%s)
            AND (lower(label)=ANY(%s) OR terms @@ ts)
        ) SELECT relation, sum(least(relevance,12)) AS total FROM matches
          GROUP BY relation ORDER BY total DESC,relation LIMIT %s""",
        (search, keys, keys, domain, domain, keys, count),
    ).fetchall()
    if rows:
        return [(oid, float(score)) for oid, score in rows]
    hints = sorted((k for k in keys if len(k) >= 4), key=len, reverse=True)[:5]
    if not hints:
        return []
    db.execute("SET LOCAL pg_trgm.similarity_threshold=0.48")
    return db.execute(
        """SELECT d.relation,max(insight.similarity(lower(d.label),key)) AS score
           FROM unnest(%s::text[]) key JOIN insight.document d
           ON lower(d.label) OPERATOR(insight.%%) key
           WHERE (%s='' OR domain=%s) GROUP BY d.relation ORDER BY score DESC,d.relation LIMIT %s""",
        (hints, domain, domain, count),
    ).fetchall()


def relations(db, ids):
    valid(len(ids) <= 12)
    rows = db.execute(
        """SELECT relation,label,domain,detail FROM insight.document
                   WHERE category='table' AND relation=ANY(%s::oid[]) LIMIT 12""",
        (ids,),
    ).fetchall()
    docs = {
        oid: dict(id=oid, name=label, domain=domain, **detail) for oid, label, domain, detail in rows
    }
    return [docs[oid] for oid in ids if oid in docs]


def relationships(db, ids, *, both=True):
    valid(0 < len(ids) <= 12)
    clause = "AND" if both else "OR"
    return db.execute(
        f"""SELECT lhs,lhs_att,rhs,rhs_att,kind,origin FROM insight.edge
              WHERE lhs=ANY(%s::oid[]) {clause} rhs=ANY(%s::oid[])
              ORDER BY lhs,rhs,lhs_att,rhs_att LIMIT 32""",
        (ids, ids),
    ).fetchall()


def entries(db, relation, category, *, cap=16, after="", prefer=None, labels=None):
    valid(category in ("column", "metric") and 1 <= cap <= 64)
    return db.execute(
        """SELECT item,label,detail FROM insight.document
        WHERE relation=%s AND category=%s AND item>%s
        ORDER BY (item=ANY(%s::text[])) DESC,(lower(label)=ANY(%s::text[])) DESC,
           CASE WHEN category='column' THEN item::int END,item LIMIT %s""",
        (relation, category, after, prefer or [], labels or [], cap),
    ).fetchall()


def domains(db):
    return [
        row[0]
        for row in db.execute(
            "SELECT DISTINCT domain FROM insight.document WHERE category='table' ORDER BY domain LIMIT 32"
        )
    ]


def browse(db, *, query, domain, after, table, category):
    """Keyset table and column pages. Physical OIDs are selectors, never grants."""
    valid(
        type(query) is str
        and len(query) <= 100
        and type(domain) is str
        and len(domain) <= 80
        and type(after) is str
        and len(after) <= 128
        and type(table) is int
        and 0 <= table < 2**32
        and category in ("table", "column", "metric")
    )
    snapshot(db)
    if category == "table":
        valid(not table and (not after or after.isdecimal() and int(after) < 2**32))
        start = int(after or 0)
        if query:
            # Stable bounded keyword pages for exploration, independent of model reranking.
            keys = terms(clean(query, 100))
            expr = "|".join(k for k in keys if k.isalnum()) or "''"
            ids = [
                r[0]
                for r in db.execute(
                    """SELECT DISTINCT relation FROM insight.document WHERE (%s='' OR domain=%s)
                   AND relation>%s::oid AND (lower(label)=ANY(%s) OR terms @@ to_tsquery('english',%s))
                   ORDER BY relation LIMIT 13""",
                    (domain, domain, start, keys, expr),
                )
            ]
            if not ids and not start:
                ids = [i for i, _ in rank(db, query, 12, domain)]
        else:
            ids = [
                r[0]
                for r in db.execute(
                    """SELECT relation FROM insight.document WHERE category='table'
             AND (%s='' OR domain=%s) AND relation>%s::oid ORDER BY relation LIMIT 13""",
                    (domain, domain, start),
                )
            ]
        data = relations(db, ids[:12])
        items = [
            {
                "id": r["id"],
                "name": r["schema"] + "." + r["name"],
                "domain": r["domain"],
                "kind": r["kind"],
                "description": annotation(r["description"], 200),
                "classification": r["classification"],
            }
            for r in data
        ]
        return {"items": items, "after": str(ids[11]) if len(ids) > 12 else ""}
    rows = relations(db, [table])
    permit(rows and (not domain or domain == rows[0]["domain"]))
    info = rows[0]
    data = db.execute(
        """SELECT item,label,detail FROM insight.document
                      WHERE category=%s AND relation=%s AND item>%s ORDER BY item LIMIT 21""",
        (category, table, after),
    ).fetchall()
    items = []
    for key, name, d in data[:20]:
        if category == "metric":
            items.append(
                {
                    "name": name,
                    "version": d["version"],
                    "definition": annotation(d["description"], 240),
                    "grain": d["grain"],
                    "unit": d["unit"],
                    "aggregation": d["operation"],
                }
            )
        else:
            rules = d["rules"]
            items.append(
                {
                    "name": name,
                    "type": d["sql_type"],
                    "nullable": d["nullable"],
                    "description": annotation(d["description"], 160),
                    "unit": rules.get("unit", ""),
                    "roles": rules.get("roles", []),
                    "aggregates": rules.get("aggregates", ["count"]),
                    "classification": rules.get("classification", info["classification"]),
                }
            )
    edges = db.execute(
        """SELECT l.label,lc.label,r.label,rc.label,e.kind,e.origin FROM insight.edge e
           JOIN insight.document l ON l.relation=e.lhs AND l.category='table'
           JOIN insight.document r ON r.relation=e.rhs AND r.category='table'
           JOIN insight.document lc ON lc.relation=e.lhs AND lc.category='column' AND lc.item=e.lhs_att::text
           JOIN insight.document rc ON rc.relation=e.rhs AND rc.category='column' AND rc.item=e.rhs_att::text
           WHERE e.lhs=%s OR e.rhs=%s ORDER BY e.lhs,e.rhs,e.lhs_att LIMIT 12""",
        (table, table),
    ).fetchall()
    result = {
        "items": items,
        "after": data[19][0] if len(data) > 20 else "",
        "relationships": [list(row) for row in edges],
        "indexes": info["indexes"][:12],
    }
    encode(result, 48000)
    return result
