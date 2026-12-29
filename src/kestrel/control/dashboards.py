"""Authorize the active private comparison and check its immediate copy source."""

from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from ..adapters.bi_draft import retained
from ..domain.dashboard import STEPS, TITLE, Conflict, Pending, Spec
from ..http.contract import encode
from ..http.routes import Problem
from ..store import scoped
from ..worker.revisions import Journal
from . import access
from .pages import instant


@dataclass(frozen=True, slots=True)
class Revision:
    thread: UUID
    turn: UUID
    changed: datetime
    digest: str
    spec: Spec
    log: Journal
    predecessor: Journal | None = None

    def verify(self, port, actor, series):
        # A late native edit can land just after the worker's last read of the
        # source, even if our new copy was successfully committed.
        if self.predecessor is not None:
            port.verify(actor, self.predecessor.completed, series)
        port.verify(actor, self.log.completed, series)

    def public(self):
        return dict(
            dashboard_id=str(self.spec.dashboard),
            revision=self.spec.revision,
            title=TITLE,
            updated_at=instant(self.changed),
            url_path=f"/bi/dashboard/{self.spec.dashboard}/",
        )


def load(c, key: UUID):
    rows = c.execute(
        f"""SELECT d.revision,r.revision,d.thread_id,r.created_at,r.native_version,r.spec,t.turn_id,r.chart_map,r.native_id
       FROM dashboards d JOIN dashboard_revisions r USING(tenant_id,thread_id,dashboard_id)
       JOIN operations o USING(tenant_id,thread_id,operation_id)
       JOIN turns t ON (t.tenant_id,t.thread_id,t.turn_id,t.dashboard_id)=(o.tenant_id,o.thread_id,o.turn_id,d.dashboard_id)
       WHERE d.dashboard_id=%s AND d.revision>0 AND o.status='succeeded' AND o.step_key='bi.v1.layout'
           AND r.revision IN (d.revision,d.revision-1)
           AND (r.revision<>d.revision OR (r.native_id,r.native_version)=(d.native_id,d.native_version))
           AND t.status='succeeded' AND {access.VISIBLE}
       ORDER BY r.revision DESC LIMIT 3""",
        (key,),
    ).fetchall()
    if not rows or rows[0][0] != rows[0][1] or len(rows) != min(2, rows[0][0]):
        raise Problem(404, "not_found")
    current = _version(c, key, rows[0])
    if len(rows) == 1:
        return current
    prior = _version(c, key, rows[1])
    a, b = prior.spec, current.spec
    if (
        a.revision + 1 != b.revision
        or prior.digest != b.previous
        or (prior.thread, a.binding, a.cohort, a.result)
        != (current.thread, b.binding, b.cohort, b.result)
    ):
        raise Problem(404, "not_found")
    return replace(current, predecessor=prior.log)


def _version(c, key, row):
    _, revision, thread, changed, digest, doc, turn, tiles, native = row
    spec = Spec.model_validate_json(encode(doc, 4096))
    log = Journal.read(c, turn)
    if (
        tuple(log.completed) != STEPS
        or log.pending
        or spec != log.spec
        or spec.dashboard != key
        or spec.revision != revision
        or log.completed["layout"].receipt.version != digest
        or native != f"{spec.binding.instance}:{log.completed['layout'].receipt.native}"
        or tiles
        != {
            k: log.completed["chart_" + k].receipt.model_dump()
            | {"marker": str(log.completed["chart_" + k].intent.marker)}
            for k in ("bar", "table")
        }
    ):
        raise Problem(404, "not_found")
    return Revision(thread, turn, changed, digest, spec, log)


def manifests(c, thread, cohort, result):
    pages = {}
    for key in (cohort, result):
        access.evidence(c, thread, key)
        row = access.found(
            c.execute(
                """SELECT manifest FROM results WHERE thread_id=%s AND result_id=%s
                    AND revoked_at IS NULL AND expires_at>clock_timestamp()""",
                (thread, key),
            ).fetchone()
        )
        pages[key] = row[0]
    return pages


def compare(warehouse, actor, cohort, result, pages):
    def overflow(_):
        raise PermissionError("partial_comparison")

    return retained(
        cohort, result, *(warehouse.page(actor, k, pages[k], 0, 5, overflow) for k in (cohort, result))
    )


def checked(pool, warehouse, port, call):
    key = UUID(call.args["dashboard_id"])
    actor = call.principal
    if not actor.allows("read_result") or not actor.allows("view_dashboard"):
        raise Problem(404, "not_found")
    with scoped(pool, actor, call.operation) as c:
        current = load(c, key)
        spec = current.spec
        pages = manifests(c, current.thread, spec.cohort, spec.result)
    try:
        series = compare(warehouse, actor, spec.cohort, spec.result, pages)
        if spec.binding != port.binding(actor):
            raise PermissionError
        current.verify(port, actor, series)
        series.current()
    except Conflict:
        raise Problem(
            409 if call.operation == "reviseDashboard" else 503,
            "revision_conflict",
            current_revision=spec.revision,
        ) from None
    except (ValueError, PermissionError):
        raise Problem(404, "not_found") from None
    except (Pending, OSError):
        raise Problem(503, "dependency_offline", retry_after=2) from None
    with scoped(pool, actor, call.operation) as c:
        if load(c, key) != current or manifests(c, current.thread, spec.cohort, spec.result) != pages:
            raise Problem(409 if call.operation == "reviseDashboard" else 503, "revision_conflict")
    return current
