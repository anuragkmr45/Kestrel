"""Offline synthetic publisher. Call only inside a reviewed warehouse-owner transaction.

The family allocation and reviewer refer to independently maintained review records.
There is no HTTP authoring route or grant to either application role.
"""

from dataclasses import dataclass
from datetime import datetime

from apps.interactive.catalogue import annotation
from apps.interactive.wire import valid


@dataclass(frozen=True)
class Source:
    relation: int
    columns: tuple[str, ...] = ()
    metrics: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class Review:
    family: str
    version: int
    kind: str
    title: str
    provenance: str
    owner: str
    author: str
    applies: str
    body: str
    expires_at: datetime
    sources: tuple[Source, ...]
    links: tuple[tuple[int, int, int, int], ...] = ()
    exceptions: str = ""
    fiscal_calendar: str = ""
    fresh_at: datetime | None = None

    def validate(self):
        valid(self.kind in {"example", "pattern", "rule", "calculation", "lineage"})
        valid(type(self.version) is int and 0 < self.version < 2**31)
        for value, cap in (
            (self.title, 100),
            (self.provenance, 120),
            (self.owner, 80),
            (self.applies, 180),
            (self.body, 500),
            (self.exceptions, 240),
            (self.fiscal_calendar, 80),
        ):
            valid(type(value) is str and annotation(value, cap) == value and value == value.strip())
        valid(all((self.title, self.provenance, self.owner, self.applies, self.body)))
        valid(
            self.expires_at.tzinfo is not None
            and (self.fresh_at is None or self.fresh_at.tzinfo is not None)
        )
        valid(1 <= len(self.sources) <= 6 and len(self.links) <= 8)
        ids = set()
        for s in self.sources:
            valid(type(s.relation) is int and 0 < s.relation < 2**32 and s.relation not in ids)
            ids.add(s.relation)
            valid(len(s.columns) <= 32 and len(s.metrics) <= 8)
            valid(len(set(s.columns)) == len(s.columns) and len(dict(s.metrics)) == len(s.metrics))
            valid(all(type(v) is int and v > 0 for _, v in s.metrics))
        valid(
            sum(len(s.metrics) for s in self.sources) <= 8
            and sum(len(s.columns) for s in self.sources) <= 32
        )
        valid(self.kind != "calculation" or any(s.metrics for s in self.sources))
        for a, b, c, d in self.links:
            valid(a in ids and c in ids and type(b) is int and type(d) is int and b > 0 and d > 0)
        if len(ids) > 1 and self.kind != "lineage":
            linked = {self.sources[0].relation}
            for _ in range(len(ids) - 1):
                for a, _, b, _ in self.links:
                    if a in linked or b in linked:
                        linked.update((a, b))
            valid(linked == ids)


def lock(db):
    valid(
        db.execute(
            "SELECT current_user='k_warehouse_owner' AND NOT dirty FROM insight.epoch FOR UPDATE"
        ).fetchone()
        == (True,)
    )


def reserve(db, family, *, evaluation):
    """Store only the family key and purpose. Allocation cannot be reversed or reused."""
    valid(type(evaluation) is bool)
    lock(db)
    db.execute(
        "INSERT INTO insight.guide_family(family,purpose) VALUES (%s,%s)",
        (family, "evaluation" if evaluation else "reference"),
    )


def bind(db, key, source):
    # Pin only visible metadata. Also pin the columns implied by each certified metric.
    columns = set(source.columns)
    metrics = dict(source.metrics)
    rows = db.execute(
        """SELECT item,detail FROM insight.document WHERE relation=%s AND category='metric'
                    AND item=ANY(%s::text[]) LIMIT 8""",
        (source.relation, list(metrics)),
    ).fetchall()
    valid(len(rows) == len(metrics))
    for name, body in rows:
        valid(body["version"] == metrics[name])
        columns.update(body["requires"])
    valid(len(columns) <= 32)
    size = db.execute(
        """INSERT INTO insight.guide_binding(guide,relation,category,item,stamp)
        SELECT %s,relation,category,item,changed_at FROM insight.document
        WHERE relation=%s AND (category='table'
          OR (category='column' AND label=ANY(%s::text[]))
          OR (category='metric' AND item=ANY(%s::text[])))""",
        (key, source.relation, list(columns), list(metrics)),
    ).rowcount
    valid(size == 1 + len(columns) + len(metrics))


def propose(db, entry: Review):
    entry.validate()
    with db.transaction():
        lock(db)
        next_version = db.execute(
            "SELECT coalesce(max(version),0)+1 FROM insight.guide WHERE family=%s", (entry.family,)
        ).fetchone()[0]
        valid(entry.version == next_version)
        row = db.execute(
            """INSERT INTO insight.guide
          (family,version,tenant,principal,scope,scope_version,relation,kind,title,provenance,business_owner,
           author,applies,body,exceptions,fiscal_calendar,fresh_at,expires_at)
          SELECT %s,%s,s.tenant,s.principal,s.scope,s.version,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
          FROM insight.subject s WHERE s.expires_at>clock_timestamp() AND s.expires_at>=%s RETURNING id""",
            (
                entry.family,
                entry.version,
                entry.sources[0].relation,
                entry.kind,
                entry.title,
                entry.provenance,
                entry.owner,
                entry.author,
                entry.applies,
                entry.body,
                entry.exceptions,
                entry.fiscal_calendar,
                entry.fresh_at,
                entry.expires_at,
                entry.expires_at,
            ),
        ).fetchone()
        valid(row)
        key = row[0]
        for source in entry.sources:
            bind(db, key, source)
        for a, b, c, d in entry.links:
            size = db.execute(
                """INSERT INTO insight.guide_link
                 SELECT %s,lhs,lhs_att,rhs,rhs_att,kind,origin FROM insight.edge
                 WHERE (lhs,lhs_att,rhs,rhs_att)=(%s,%s,%s,%s)""",
                (key, a, b, c, d),
            ).rowcount
            valid(size == 1)
        return key


def decide(db, key, *, reviewer, withdraw=False):
    """Record a separate review. Withdrawal cannot reveal an earlier superseded note."""
    valid(type(withdraw) is bool)
    with db.transaction():
        lock(db)
        db.execute(
            "INSERT INTO insight.guide_decision(guide,state,reviewer) VALUES (%s,%s,%s)",
            (key, "withdrawn" if withdraw else "approved", reviewer),
        )
        if not withdraw:
            valid(
                db.execute(
                    """SELECT 1 FROM insight.current_reference g
                WHERE g.id=%s AND NOT EXISTS(SELECT FROM insight.guide newer
                  WHERE newer.family=g.family AND newer.version>g.version)""",
                    (key,),
                ).fetchone()
            )
