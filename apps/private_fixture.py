"""K18 only. Ephemeral two-tile preview. No network, BI credentials or persistent dashboard writes."""

from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from src.kestrel.control.pages import instant
from src.kestrel.control.service import Control
from src.kestrel.http.contract import validate
from src.kestrel.http.routes import Call, Problem
from src.kestrel.store import scoped
from src.kestrel.worker.catalogue import require_sales
from src.kestrel.worker.pilot import PilotWorker
from src.kestrel.worker.questions import words
from src.kestrel.worker.state import authorize, document, head


@dataclass(frozen=True, slots=True)
class Draft:
    turn: UUID
    key: UUID
    tenant: UUID
    owner: UUID
    policy: str
    revision: int
    result: UUID
    cohort: UUID
    created: datetime
    parent: UUID | None = None

    def visible(self, p):
        return p.allows("view_dashboard") and (p.tenant_id, p.principal_id, p.policy_revision) == (
            self.tenant,
            self.owner,
            self.policy,
        )

    @property
    def tiles(self):
        return ("bar" if self.revision == 1 else "horizontal_bar", "table")

    def info(self):
        return dict(
            dashboard_id=str(self.key),
            revision=self.revision,
            title="Synthetic product comparison",
            updated_at=instant(self.created),
            url_path=f"/bi/dashboard/{self.key}/",
        )


class Drafts:
    """Bounded local fixture book. A reference is valid only with its successful control turn."""

    def __init__(self):
        self.lock = RLock()
        self.turns: dict[UUID, Draft] = {}

    def by_id(self, key, p):
        with self.lock:
            for entry in self.turns.values():
                if entry.key == key and entry.visible(p):
                    return entry
        raise Problem(404, "not_found")


class FixtureControl(Control):
    def __init__(self, pool, warehouse, drafts):
        super().__init__(pool, warehouse=warehouse)
        self.drafts = drafts

    def handlers(self):
        return super().handlers() | {"getDashboard": self.handle}

    def run(self, call: Call):
        if call.operation == "getDashboard":
            draft = self.drafts.by_id(UUID(call.args["dashboard_id"]), call.principal)
            origin = Call("getTurn", dict(turn_id=str(draft.turn)), call.principal, call.request_id)
            source = super().run(origin)
            if (
                source["status"] != "succeeded"
                or source.get("result_id") != str(draft.result)
                or source.get("analysis", {}).get("cohort", {}).get("result_id") != str(draft.cohort)
            ):
                raise Problem(404, "not_found")
            with scoped(self.pool, call.principal, call.operation):
                doc = draft.info()
                validate("Dashboard", doc)
                return doc
        doc = super().run(call)
        if call.operation in {"getTurn", "listTurns"}:
            with self.drafts.lock:
                for turn in doc["items"] if call.operation == "listTurns" else [doc]:
                    if turn["status"] != "succeeded":
                        continue
                    draft = self.drafts.turns.get(UUID(turn["turn_id"]))
                    if (
                        draft
                        and draft.visible(call.principal)
                        and str(draft.result) == turn.get("result_id")
                    ):
                        turn.update(dashboard_id=str(draft.key), dashboard_revision=draft.revision)
        return doc


class FixtureWorker(PilotWorker):
    def __init__(self, jobs, warehouse, drafts):
        super().__init__(jobs, warehouse)
        self.drafts = drafts

    def process(self, lease, cancel=None):
        if lease.phase != "running":
            return super().process(lease, cancel)
        with self.jobs.locked(lease) as (_, row):
            action = words(row["input_text"])
        if action not in {"make that a dashboard", "change the product chart to a horizontal bar chart"}:
            return super().process(lease, cancel)
        try:
            return self.preview(lease, action.startswith("change"))
        except (ValueError, PermissionError):
            self.jobs.stop(lease, outcome="denied", code="action_denied")
            return "denied"

    def preview(self, lease, edit):
        p = lease.actor
        if not p.allows("edit_dashboard") or not p.allows("view_dashboard"):
            raise PermissionError
        with self.jobs.locked(lease) as (c, row):
            release = require_sales(c, row, pin=True)
            base = head(c, row)
            if (
                not base.result
                or not base.plan.cohort
                or row["referenced_result_id"] not in (None, base.result)
            ):
                raise PermissionError
            previous = c.execute(
                """SELECT s.turn_id FROM branches b JOIN analysis_states s
                ON s.tenant_id=b.tenant_id AND s.state_id=b.head_state_id WHERE branch_id=%s""",
                (base.branch,),
            ).fetchone()[0]
        # Never hold a control lock across a warehouse call.
        authorize(self.warehouse, lease, base)
        self.jobs.checkpoint(lease, "render", catalogue_id=str(release), evidence_revision=5)
        with self.jobs.locked(lease) as (c, row), self.drafts.lock:
            require_sales(c, row)
            if head(c, row) != base or len(self.drafts.turns) >= 64:
                raise PermissionError
            prior = self.drafts.turns.get(previous)
            if edit and (
                not prior
                or not prior.visible(p)
                or prior.revision != 1
                or (prior.result, prior.cohort) != (base.result, base.cohort)
            ):
                raise PermissionError
            if not edit and prior:
                raise PermissionError
            draft = Draft(
                lease.turn_id,
                uuid4(),
                p.tenant_id,
                p.principal_id,
                p.policy_revision,
                2 if edit else 1,
                base.result,
                base.cohort,
                datetime.now(UTC),
                prior.key if prior else None,
            )
            text = (
                "Private test copy with a horizontal product chart and comparison table."
                if edit
                else "Private test dashboard with a product chart and comparison table."
            )
            c.execute(
                """SELECT commit_success(%s,%s,%s,%s,%s,%s,%s,%s,2)""",
                (
                    p.tenant_id,
                    lease.turn_id,
                    lease.token,
                    uuid4(),
                    Jsonb(document(base.plan, base.result)),
                    text,
                    base.result,
                    base.cohort,
                ),
            )
            self.drafts.turns[lease.turn_id] = draft
        return "succeeded"
