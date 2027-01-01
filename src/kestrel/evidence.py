"""K22. Two reviewed retrieval shapes, one bounded repair, no SQL from a model."""

from dataclasses import dataclass
from uuid import UUID

from .catalogue import Catalogue
from .store import scoped

PATH = """
SELECT s.item_key,s.revision,b.item_key,b.revision,t.item_key,t.revision,
       x.relation,y.relation,x.rule,y.rule
FROM catalogue_links x
JOIN catalogue_links y ON (x.tenant_id,x.catalogue_id,x.target_id)=(y.tenant_id,y.catalogue_id,y.source_id)
JOIN catalogue_items s ON (x.tenant_id,x.catalogue_id,x.source_id)=(s.tenant_id,s.catalogue_id,s.item_id)
JOIN catalogue_items b ON (x.tenant_id,x.catalogue_id,x.target_id)=(b.tenant_id,b.catalogue_id,b.item_id)
JOIN catalogue_items t ON (y.tenant_id,y.catalogue_id,y.target_id)=(t.tenant_id,t.catalogue_id,t.item_id)
JOIN catalogue_releases r ON (r.tenant_id,r.catalogue_id)=(x.tenant_id,x.catalogue_id)
WHERE x.tenant_id=%(tenant)s AND x.catalogue_id=%(release)s AND r.domain=%(domain)s
  AND x.source_id=%(source)s AND y.target_id=%(target)s AND b.kind='dataset'
  AND s.kind=%(s_kind)s AND t.kind=%(t_kind)s
  AND x.relation=%(x)s AND y.relation=%(y)s
  AND s.revision=%(s_rev)s AND t.revision=%(t_rev)s
  AND (%(s_alias)s::text IS NULL OR EXISTS (
    SELECT 1 FROM catalogue_aliases a WHERE a.tenant_id=x.tenant_id AND a.catalogue_id=x.catalogue_id
      AND a.alias=%(s_alias)s AND a.item_id=x.source_id))
  AND (%(t_alias)s::text IS NULL OR EXISTS (
    SELECT 1 FROM catalogue_aliases a WHERE a.tenant_id=x.tenant_id AND a.catalogue_id=x.catalogue_id
      AND a.alias=%(t_alias)s AND a.item_id=y.target_id))
  AND octet_length(x.rule::text)<=256 AND octet_length(y.rule::text)<=256
LIMIT 2
"""
SHAPES = {
    "sales": ("metric", "column", "requires", "contains"),
    "r07": ("dataset", "dataset", "approved_join", "approved_join"),
}


@dataclass(frozen=True, slots=True)
class Bundle:
    release: UUID | None
    path: tuple
    repairs: int
    tokens: int

    @property
    def clarify(self):
        return not self.path


def retrieve(
    index: Catalogue, actor, terms, *, domain="sales", lexical=False, count_tokens, budget=2048
):
    if (
        domain not in SHAPES
        or not isinstance(terms, (list, tuple))
        or len(terms) != 2
        or not all(isinstance(t, str) for t in terms)
        or type(lexical) is not bool
        or type(budget) is not int
        or not 1 <= budget <= 2048
    ):
        raise ValueError("invalid_request")
    sk, tk, x, y = SHAPES[domain]
    pinned = [None, None]
    for repair in (0, 1):
        # Repair only unresolved terms. Recheck existing matches using their
        # original method so a valid exact alias survives a lexical search.
        groups = [
            index.search(
                actor,
                term,
                domain=domain,
                lexical=not lexical if repair and pinned[position] is None else lexical,
            )
            for position, term in enumerate(terms)
        ]
        if any(len(g) > 1 for g in groups):
            break
        for position, g in enumerate(groups):
            if pinned[position] and (not g or pinned[position] != g[0].ref):
                return Bundle(None, (), repair, 0)
            if g:
                pinned[position] = g[0].ref
        if not all(groups):
            continue
        first, last = (g[0].ref for g in groups)
        if first.release != last.release or first.item == last.item:
            break
        with scoped(index.workers, actor, "createTurn") as c:
            rows = c.execute(
                PATH,
                {
                    "tenant": actor.tenant_id,
                    "release": first.release,
                    "domain": domain,
                    "source": first.item,
                    "target": last.item,
                    "s_kind": sk,
                    "t_kind": tk,
                    "x": x,
                    "y": y,
                    "s_alias": first.alias,
                    "t_alias": last.alias,
                    "s_rev": first.revision,
                    "t_rev": last.revision,
                },
            ).fetchall()
        if not rows:
            continue
        if len(rows) != 1:
            break
        path = rows[0]
        if domain == "r07" and any(rule != {"left": "col_1", "right": "col_2"} for rule in path[-2:]):
            break
        tokens = count_tokens(path)
        if type(tokens) is not int or not 0 < tokens <= budget:
            break
        return Bundle(first.release, path, repair, tokens)
    return Bundle(None, (), repair, 0)
