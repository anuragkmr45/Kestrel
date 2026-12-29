"""Versioned synthetic metadata reads. Cached handles convey no authority."""

from dataclasses import dataclass
from uuid import UUID

from .store import scoped


@dataclass(frozen=True, slots=True)
class Reference:
    release: UUID
    item: UUID
    revision: int
    alias: str | None


@dataclass(frozen=True, slots=True)
class Hit:
    ref: Reference
    key: str
    kind: str
    description: str


def hit(row):
    return Hit(Reference(*row[:4]), *row[4:])


class Catalogue:
    def __init__(self, workers):
        if workers.name != "k_worker":
            raise ValueError("worker_required")
        self.workers = workers

    def search(self, actor, term, *, domain="sales", lexical=False):
        term = term.strip().lower()
        if not 1 <= len(term) <= 128 or "\x00" in term:
            raise ValueError("invalid_term")
        with scoped(self.workers, actor, "createTurn") as c:
            active = c.execute(
                """SELECT catalogue_id FROM catalogue_releases
                   WHERE tenant_id=%s AND domain=%s AND status='active'""",
                (actor.tenant_id, domain),
            ).fetchone()
            if not active:
                return ()
            params = {
                "tenant": actor.tenant_id,
                "release": active[0],
                "term": term,
                "scope": actor.scope_ref,
            }
            rows = c.execute(LEXICAL if lexical else EXACT, params).fetchall()
            return tuple(hit(row) for row in rows)

    def resolve(self, actor, ref: Reference):
        with scoped(self.workers, actor, "createTurn") as c:
            row = c.execute(
                """
                SELECT i.catalogue_id,i.item_id,i.revision,a.alias,i.item_key,i.kind,left(i.description,256)
                FROM catalogue_items i LEFT JOIN catalogue_aliases a
                  ON (a.tenant_id,a.catalogue_id,a.item_id)=(i.tenant_id,i.catalogue_id,i.item_id)
                  AND a.alias=%s
                WHERE (i.tenant_id,i.catalogue_id,i.item_id,i.revision)=(%s,%s,%s,%s)
                  AND a.alias IS NOT DISTINCT FROM %s::text
            """,
                (ref.alias, actor.tenant_id, ref.release, ref.item, ref.revision, ref.alias),
            ).fetchone()
            return hit(row) if row else None


EXACT = """
WITH candidates AS (
    SELECT i.item_id, null::text AS alias, 0 AS priority FROM catalogue_items i
    WHERE i.tenant_id=%(tenant)s AND i.catalogue_id=%(release)s AND i.access_key=%(scope)s
      AND i.search_key=%(term)s AND i.revoked_at IS NULL
    UNION ALL
    SELECT a.item_id,a.alias,1 FROM catalogue_aliases a
    WHERE a.tenant_id=%(tenant)s AND a.catalogue_id=%(release)s AND a.alias=%(term)s
)
SELECT i.catalogue_id,i.item_id,i.revision,m.alias,i.item_key,i.kind,left(i.description,256)
FROM candidates m JOIN catalogue_items i USING(item_id)
WHERE i.tenant_id=%(tenant)s AND i.catalogue_id=%(release)s
ORDER BY m.priority,i.item_key,i.item_id LIMIT 12
"""

LEXICAL = """
SELECT i.catalogue_id,i.item_id,i.revision,null::text,i.item_key,i.kind,left(i.description,256)
FROM catalogue_items i
WHERE i.tenant_id=%(tenant)s AND i.catalogue_id=%(release)s
  AND i.access_key=%(scope)s AND i.revoked_at IS NULL
  AND i.terms @@ plainto_tsquery('simple',%(term)s)
ORDER BY ts_rank(i.terms,plainto_tsquery('simple',%(term)s)) DESC,i.item_key,i.item_id LIMIT 12
"""
