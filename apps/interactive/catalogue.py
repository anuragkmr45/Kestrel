"""Scoped PostgreSQL schema search. Only small ranked fragments cross the database boundary."""

import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from apps.interactive.language import (
    WORD_CHAR,
    folded,
    noun_forms,
    operator_term,
    quoted_strings,
    word_tokens,
)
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
    lower = text.lower()
    return list(dict.fromkeys(word_tokens(lower) + word_tokens(lower.replace("_", " "))))[:32]


# Suppress low-information operation words in free text only. Exact authorized
# identifiers (including these words) always use the independent B-tree path.
_GLUE = frozenset(
    {
        "show",
        "give",
        "tell",
        "list",
        "where",
        "which",
        "this",
        "that",
        "those",
        "with",
        "from",
        "do",
        "you",
        "what",
        "when",
        "who",
        "have",
        "been",
        "per",
        "each",
        "all",
        "and",
        "the",
        "into",
        "for",
        "are",
        "some",
        "please",
        "after",
        "over",
        "last",
        "year",
        "prior",
        "only",
        "without",
        "many",
        "how",
        "sum",
        "total",
        "totals",
        "mean",
        "average",
        "count",
        "minimum",
        "maximum",
        "breakdown",
        "group",
        "grouped",
        "distinct",
        "day",
        "month",
        "previous",
        "compare",
        "comparison",
        "chart",
        "graph",
        "table",
        "column",
        "columns",
        "data",
        "tables",
        "across",
        "every",
        "same",
        "remaining",
        "next",
        "through",
        "would",
        "can",
        "could",
        "like",
        "our",
    }
)


def identifiers(text):
    """Keep literal identifiers, then look up short multi-word names such as order_date."""
    raw = terms(text)
    words = word_tokens(text.casefold().replace("_", " "))[:48]
    phrases = ["_".join(words[i : i + n]) for n in (2, 3) for i in range(len(words) - n + 1)]
    return list(dict.fromkeys(raw + phrases))[:96]


def requested_names(text):
    """Bounded hints for fields and aliases. Exact spellings stay first."""
    words = word_tokens(folded(text))[:48]
    base = identifiers(text)
    phrases = [" ".join(words[i : i + n]) for n in (1, 2, 3, 4) for i in range(len(words) - n + 1)]
    variants = [form for term in phrases for form in noun_forms(term) if form != term]
    return list(dict.fromkeys(base + phrases + variants + [v.replace(" ", "_") for v in variants]))[:256]


def query_keys(text):
    # Only tokens from WORD_CHAR can reach to_tsquery. Drop standalone
    # combining marks and identifier separators, keeping intact words.
    return [
        k
        for k in terms(text)
        if (len(k) > 1 or k.isdecimal()) and k[0].isalnum() and "_" not in k and k not in _GLUE
    ][:24]


# A schema-qualified identifier limits binding to the named relation. Treat ambiguous
# case-foldings as suggestions until the user selects a result in the catalogue.
_IDENTIFIER = rf"[^\W\d]{WORD_CHAR}{{0,62}}"
_QUALIFIED = re.compile(
    rf"(?<!{WORD_CHAR})(?<!\.)(?P<scope>{_IDENTIFIER})\.(?P<relation>{_IDENTIFIER})"
    rf"(?:\.(?P<field>{_IDENTIFIER}))?(?!{WORD_CHAR})"
)


def references(text):
    pairs = dict.fromkeys(
        (m["scope"] + "." + m["relation"], m["field"]) for m in _QUALIFIED.finditer(text)
    )
    valid(len(pairs) <= 12)
    return pairs


def qualified(text):
    return list(dict.fromkeys(table for table, _ in references(text)))


def exact_objects(db, names, domain, *, start=0, limit=12):
    valid(0 < len(names) <= 12 and 1 <= limit <= 13)
    return db.execute(
        """SELECT p.relation, bool_or((d.detail->>'schema')||'.'||d.label=ANY(%s)) AS literal
           FROM unnest(%s::text[]) k
           CROSS JOIN LATERAL (
              SELECT relation FROM insight.posting
              WHERE term='q:'||lower(k) AND relation>%s::oid AND category='table'
              ORDER BY relation LIMIT 13
           ) p
           JOIN insight.document d ON d.category='table' AND d.relation=p.relation
           WHERE (%s='' OR EXISTS (SELECT FROM insight.membership zone WHERE zone.relation=p.relation AND zone.domain=%s))
           GROUP BY p.relation ORDER BY p.relation LIMIT %s""",
        (names, names, start, domain, domain, limit),
    ).fetchall()


def rank(db, text, count=6, domain="", *, suggest=False):
    """Lookup with leakproof equality under RLS, then score the visible fragments."""
    exact = identifiers(text)
    if not exact:
        return []
    valid(1 <= count <= 12 and len(domain) <= 80)
    names = qualified(text)
    if names:
        hits = exact_objects(db, names, domain, limit=count)
        return [
            (oid, 90.0 if literal else 75.0) for oid, literal in sorted(hits, key=lambda x: not x[1])
        ]
    keys = query_keys(text)
    search = "|".join(keys)
    intersect = "&".join(keys) if len(keys) > 1 else ""
    rows = db.execute(
        """WITH needles AS (
              SELECT 'i:'||s AS needle FROM unnest(%s::text[]) s
              UNION ALL
              SELECT 'w:'||s FROM unnest(tsvector_to_array(to_tsvector('english',%s))) s
           ), ids AS MATERIALIZED (
              SELECT DISTINCT p.relation,p.category,p.item
              FROM needles CROSS JOIN LATERAL (
                SELECT relation,category,item FROM insight.posting WHERE term=needle
                ORDER BY relation,category,item LIMIT 96
              ) p
           ), query AS (
              SELECT to_tsquery('english',%s) AS ts,to_tsquery('english',%s) AS whole
           ), best AS (
             SELECT d.relation,
               CASE WHEN lower(label)=ANY(%s) THEN
                   CASE d.category WHEN 'metric' THEN 25 WHEN 'table' THEN 33 ELSE 12 END
               WHEN terms @@ whole THEN CASE d.category WHEN 'table' THEN 22 ELSE 12 END
               ELSE (CASE WHEN lower(domain)=ANY(%s) THEN 3 ELSE 0 END
               + CASE d.category WHEN 'metric' THEN 3 WHEN 'table' THEN 2 ELSE 1 END
               + least(ts_rank_cd(terms,ts)*8,8)) END AS relevance
             FROM ids, query, LATERAL (
                SELECT relation,category,label,terms,domain FROM insight.document d
                WHERE (d.relation,d.category,d.item)=(ids.relation,ids.category,ids.item)
                  AND (%s='' OR EXISTS(SELECT FROM insight.membership z
                      WHERE z.relation=d.relation AND z.domain=%s)) LIMIT 1
             ) d
           ) SELECT relation, (max(relevance)+least(14,sum(relevance)-max(relevance))) AS total
             FROM best GROUP BY relation ORDER BY total DESC,relation LIMIT %s""",
        (exact, " ".join(keys), search, intersect, exact, keys, domain, domain, count),
    ).fetchall()
    if rows:
        return [(oid, float(score)) for oid, score in rows]
    hints = sorted((k for k in terms(text) if len(k) >= 4 and k not in _GLUE), key=len, reverse=True)[:5]
    if not hints:
        return []
    # A catalogue suggestion needs explicit selection. Do not auto-bind an
    # analysis merely because two words shared a prefix or suffix.
    db.execute(
        "SET LOCAL pg_trgm.similarity_threshold=0.30"
        if suggest
        else "SET LOCAL pg_trgm.similarity_threshold=0.48"
    )
    return db.execute(
        """WITH seeds AS (
          SELECT k,unnest(array['p:'||left(k,3),'s:'||right(k,3)]) AS needle FROM unnest(%s::text[]) k
        ), hits AS MATERIALIZED (
          SELECT DISTINCT k,p.* FROM seeds CROSS JOIN LATERAL (
              SELECT relation,category,item FROM insight.posting WHERE term=needle
              ORDER BY relation,category,item LIMIT 96
          ) p
        ) SELECT h.relation,max(insight.similarity(lower(d.label),h.k)) AS score
          FROM hits h CROSS JOIN LATERAL (
              SELECT label FROM insight.document d
              WHERE (d.relation,d.category,d.item)=(h.relation,h.category,h.item)
                  AND (%s='' OR EXISTS(SELECT FROM insight.membership z
                    WHERE z.relation=d.relation AND z.domain=%s)) AND lower(d.label) OPERATOR(insight.%%) h.k LIMIT 1
          ) d GROUP BY h.relation ORDER BY score DESC,h.relation LIMIT %s""",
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


def member_hints(text):
    """Exact normalized phrases only. Inflection and fuzzy guesses cannot add a join."""
    normalized = folded(text)
    quoted = set(quoted_strings(normalized))
    words = re.findall(rf"{WORD_CHAR}+(?:[-'’]{WORD_CHAR}+)*", normalized)[:48]
    hints = dict.fromkeys(
        phrase
        for width in range(1, 6)
        for i in range(len(words) - width + 1)
        if 1 < len(phrase := " ".join(words[i : i + width])) <= 80
        and phrase in normalized
        and (phrase in quoted or (phrase not in _GLUE and not operator_term(phrase)))
        and any(c.isalpha() for c in phrase)
        and annotation(phrase, 80)
    )
    return list(hints)[:192]


def member_fields(db, paths, question):
    """Probe only registered labels on reachable sources, never fact values.

    The overflow row forces a hold instead of choosing one of several possible
    fields by index order. Each posting is scoped by the existing RLS policy.
    """
    valid(len(paths) <= 70)
    hints = member_hints(question)
    if not hints or not paths:
        return {}, False
    rows = db.execute(
        """SELECT s, p.relation, p.item FROM unnest(%s::text[]) s
            CROSS JOIN LATERAL (
                SELECT relation,item FROM insight.posting
                 WHERE term='v:'||s AND relation=ANY(%s::oid[]) AND category='column'
                 ORDER BY relation,item LIMIT 65
            ) p LIMIT 65""",
        (hints, list(paths)),
    ).fetchall()
    hits = {}
    for word, oid, att in rows[:64]:
        hits.setdefault(word, set()).add((oid, att))
    return hits, len(rows) > 64


def related_mentions(db, candidates, text):
    """Rescue a named dimension on a low-scoring, already reachable source.

    Point lookups use the existing RLS postings. A description match alone
    must not add a relation. Direction and cardinality are checked at planning.
    """
    valid(len(candidates) <= 32)
    if not candidates:
        return set()
    names = requested_names(text)
    keys = query_keys(text)
    if not keys:
        return set()
    rows = db.execute(
        """WITH needles AS (
               SELECT 'i:'||s AS needle FROM unnest(%s::text[]) s
               UNION SELECT 'w:'||s FROM unnest(tsvector_to_array(to_tsvector('english',%s))) s
           ), hits AS MATERIALIZED (
               SELECT DISTINCT p.relation,p.item FROM needles
               CROSS JOIN LATERAL (
                   SELECT relation,item FROM insight.posting
                   WHERE term=needle AND relation=ANY(%s::oid[]) AND category='column'
                   ORDER BY relation,item LIMIT 32
               ) p ORDER BY p.relation,p.item LIMIT 256
           )
           SELECT DISTINCT h.relation FROM hits h
           CROSS JOIN LATERAL (
                SELECT label,detail FROM insight.document d
                WHERE (d.relation,d.category,d.item)=(h.relation,'column',h.item) LIMIT 1
           ) d
           WHERE lower(d.label)=ANY(%s::text[]) OR EXISTS (
               SELECT FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof(d.detail->'rules'->'aliases')='array'
                    THEN d.detail->'rules'->'aliases' ELSE '[]'::jsonb END) a
               WHERE lower(a.value)=ANY(%s::text[])
           ) ORDER BY h.relation LIMIT 32""",
        (
            [k for k in names if " " not in k and k not in _GLUE][:96],
            " ".join(keys),
            candidates,
            names,
            names,
        ),
    ).fetchall()
    return {oid for (oid,) in rows}


def entries(db, relation, category, *, cap=16, after="", prefer=None, labels=None):
    valid(category in ("column", "metric") and 1 <= cap <= 64)
    return db.execute(
        """SELECT item,label,detail FROM insight.document
        WHERE relation=%s AND category=%s AND item>%s
        ORDER BY (item=ANY(%s::text[])) DESC,(lower(label)=ANY(%s::text[])) DESC,
            (EXISTS(SELECT FROM jsonb_array_elements_text(
                CASE WHEN jsonb_typeof(detail->'rules'->'aliases')='array' THEN detail->'rules'->'aliases'
                     WHEN jsonb_typeof(detail->'aliases')='array' THEN detail->'aliases' ELSE '[]'::jsonb END) a
                WHERE lower(a.value)=ANY(%s::text[]))) DESC,
            CASE WHEN category='column' THEN item::int END,item LIMIT %s""",
        (relation, category, after, prefer or [], labels or [], labels or [], cap),
    ).fetchall()


def domains(db):
    return [
        row[0]
        for row in db.execute("SELECT DISTINCT domain FROM insight.membership ORDER BY domain LIMIT 32")
    ]


def metric_entry(name, detail):
    """Only a publisher-certified, in-scope document can enter this projection."""
    return {
        "name": name,
        "version": detail["version"],
        "definition": annotation(detail["description"], 240),
        "grain": annotation(detail["grain"], 80),
        "unit": annotation(detail["unit"], 48),
        "aggregation": detail["operation"],
        "timezone": annotation(detail["timezone"], 64),
        "calendar": annotation(detail["calendar"], 40),
        "date": annotation(detail.get("date"), 64),
        "currency": annotation(detail.get("currency"), 64),
        # The publisher rechecks every required field. Dimensions can name external
        # sources that the caller cannot see, so never project that unfiltered list.
        "inputs": [annotation(k, 64) for k in detail["requires"][:8]],
        "additional_inputs": max(0, len(detail["requires"]) - 8),
    }


def directory(db, query, domain, after):
    """Independent keyset traversal. No inference context or model cap applies here."""
    oid, item = 0, ""
    if after:
        prefix, sep, item = after.partition(":")
        valid(
            sep
            and prefix.isascii()
            and prefix.isdecimal()
            and 0 < int(prefix) < 2**32
            and 0 < len(item) <= 128
        )
        oid = int(prefix)
    text = clean(query, 100) if query else ""
    rows = db.execute(
        """SELECT m.relation,m.item,m.domain,d.detail->>'schema',d.label,m.detail
           FROM insight.document m JOIN insight.document d
             ON d.relation=m.relation AND d.category='table'
           WHERE m.category='metric' AND (m.relation,m.item)>(%s::oid,%s)
             AND (%s='' OR EXISTS(SELECT FROM insight.membership z
                WHERE z.relation=m.relation AND z.domain=%s))
             AND (%s='' OR lower(m.label)=lower(%s) OR lower(m.label)=ANY(%s)
               OR m.terms @@ plainto_tsquery('english',%s)
               OR lower(d.label)=lower(%s))
           ORDER BY m.relation, m.item LIMIT 13""",
        (oid, item, domain, domain, text, text, identifiers(text), text, text),
    ).fetchall()
    items = [
        dict(metric_entry(name, detail), source=ns + "." + label, id=rel, domain=scope)
        for rel, name, scope, ns, label, detail in rows[:12]
    ]
    cursor = f"{rows[11][0]}:{rows[11][1]}" if len(rows) > 12 else ""
    result = {"items": items, "after": cursor}
    encode(result, 48000)
    return result


def guidance(db, relation, query, after):
    """Source-specific references for people only. Never append these to model context."""
    cursor = UUID(after) if after else UUID(int=0)
    valid(not after or (cursor.version == 4 and str(cursor) == after))
    words = clean(query, 100) if query else ""
    rows = db.execute(
        """SELECT id,kind,version,title,provenance,business_owner,applies,body,
                 exceptions,fiscal_calendar,fresh_at,expires_at,sources,metrics
          FROM insight.reviewed_guide
          WHERE relation=%s AND id>%s
            AND (%s='' OR terms @@ plainto_tsquery('english',%s))
          ORDER BY id LIMIT 5""",
        (relation, cursor, words, words),
    ).fetchall()
    entries = []
    for (
        _,
        kind,
        version,
        title,
        origin,
        owner,
        applies,
        body,
        exceptions,
        fiscal,
        fresh,
        expires,
        sources,
        metrics,
    ) in rows[:4]:
        entries.append(
            {
                "kind": kind,
                "version": version,
                "title": annotation(title, 100),
                "source": annotation(origin, 120),
                "owner": annotation(owner, 80),
                "applies": annotation(applies, 180),
                "detail": annotation(body, 500),
                "exceptions": annotation(exceptions, 240),
                "fiscal_calendar": annotation(fiscal, 80),
                "fresh_at": fresh.isoformat() if fresh else "",
                "expires_at": expires.isoformat(),
                "tables": sources,
                "metrics": metrics,
            }
        )
    result = {"items": entries, "after": str(rows[3][0]) if len(rows) > 4 else ""}
    encode(result, 48000)
    return result


def browse(db, *, query, domain, after, table, category):
    """Keyset table and column pages. Physical OIDs are selectors, never grants."""
    valid(
        type(query) is str
        and len(query) <= 100
        and type(domain) is str
        and len(domain) <= 80
        and type(after) is str
        and len(after) <= (139 if category == "metric" and not table else 128)
        and type(table) is int
        and 0 <= table < 2**32
        and category in ("table", "column", "metric", "guidance")
    )
    snapshot(db)
    if category == "metric" and not table:
        return directory(db, query, domain, after)
    if category == "table":
        valid(not table and (not after or after.isdecimal() and int(after) < 2**32))
        start = int(after or 0)
        if query and (names := qualified(clean(query, 100))):
            ids = [oid for oid, _ in exact_objects(db, names, domain, start=start, limit=13)]
        elif query:
            # Stable bounded keyword pages for exploration, independent of model reranking.
            keys = identifiers(clean(query, 100))
            words = " ".join(query_keys(query))
            ids = [
                item[0]
                for item in db.execute(
                    """WITH needles AS (
                       SELECT 'i:'||s AS needle FROM unnest(%s::text[]) s
                       UNION ALL
                       SELECT 'w:'||s FROM unnest(tsvector_to_array(to_tsvector('english',%s))) s
                    )
                    SELECT DISTINCT matched.relation FROM needles
                    CROSS JOIN LATERAL (
                       SELECT DISTINCT p.relation FROM insight.posting p
                       WHERE term=needle AND p.relation>%s::oid AND
                         (%s='' OR EXISTS(SELECT 1 FROM insight.membership d
                          WHERE d.relation=p.relation AND domain=%s))
                       ORDER BY p.relation LIMIT 13
                    ) matched ORDER BY matched.relation LIMIT 13""",
                    (keys, words, start, domain, domain),
                )
            ]
            if not ids and not start:
                ids = [i for i, _ in rank(db, query, 12, domain, suggest=True)]

        else:
            ids = [
                r[0]
                for r in db.execute(
                    """SELECT d.relation FROM insight.document d WHERE category='table'
             AND (%s='' OR EXISTS(SELECT FROM insight.membership z WHERE z.relation=d.relation AND z.domain=%s))
             AND d.relation>%s::oid ORDER BY d.relation LIMIT 13""",
                    (domain, domain, start),
                )
            ]
        data = relations(db, ids[:12])
        items = [
            {
                "id": r["id"],
                "name": r["schema"] + "." + r["name"],
                "domain": r["domain"],
                "topics": r.get("topics", []),
                "kind": r["kind"],
                "description": annotation(r["description"], 200),
                "classification": r["classification"],
            }
            for r in data
        ]
        return {"items": items, "after": str(ids[11]) if len(ids) > 12 else ""}
    rows = relations(db, [table])
    permit(rows and (not domain or domain in [rows[0]["domain"], *rows[0].get("topics", [])]))
    if category == "guidance":
        return guidance(db, table, query, after)
    info = rows[0]
    data = db.execute(
        """SELECT item,label,detail FROM insight.document
                      WHERE category=%s AND relation=%s AND item>%s ORDER BY item LIMIT 21""",
        (category, table, after),
    ).fetchall()
    items = []
    for key, name, d in data[:20]:
        if category == "metric":
            items.append(metric_entry(name, d))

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
        """SELECT (l.detail->>'schema')||'.'||l.label,lc.label,
                     (r.detail->>'schema')||'.'||r.label,rc.label,e.kind,e.origin FROM insight.edge e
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
