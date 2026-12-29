"""Load only the current authorized revision and its two bounded, verified series."""

from dataclasses import dataclass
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
    changed: datetime
    digest: str
    spec: Spec
    log: Journal

    def public(self):
        return dict(
            dashboard_id=str(self.spec.dashboard),
            revision=self.spec.revision,
            title=TITLE,
            updated_at=instant(self.changed),
            url_path=f"/bi/dashboard/{self.spec.dashboard}/",
        )


def load(c, key: UUID):
    row = c.execute(
        f"""SELECT d.thread_id,r.created_at,r.native_version,r.spec,t.turn_id,r.chart_map,r.native_id
       FROM dashboards d JOIN dashboard_revisions r USING(tenant_id,thread_id,dashboard_id,revision,native_id,native_version)
       JOIN operations o USING(tenant_id,thread_id,operation_id)
       JOIN turns t ON (t.tenant_id,t.thread_id,t.turn_id,t.dashboard_id)=(o.tenant_id,o.thread_id,o.turn_id,d.dashboard_id)
       WHERE d.dashboard_id=%s AND d.revision>0 AND o.status='succeeded' AND o.step_key='bi.v1.layout'
           AND t.status='succeeded' AND {access.VISIBLE}""",
        (key,),
    ).fetchone()
    thread, changed, digest, doc, turn, tiles, native = access.found(row)
    spec = Spec.model_validate_json(encode(doc, 4096))
    log = Journal.read(c, turn)
    if (
        tuple(log.completed) != STEPS
        or log.pending
        or spec != log.spec
        or spec.dashboard != key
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
    return Revision(thread, changed, digest, spec, log)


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
        port.verify(actor, current.log.completed, series)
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
