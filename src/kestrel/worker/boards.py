"""One bounded private dashboard workflow. Only the explicit revision route can authorize an edit."""

from typing import Protocol
from uuid import uuid4

import psycopg

from ..adapters.bi_draft import Comparison
from ..adapters.layout import Completed, History, Request, request
from ..control.dashboards import compare, load, manifests
from ..domain.dashboard import STEPS, Binding, Conflict, Intent, Pending, Receipt, Spec
from ..domain.identity import Principal
from ..domain.plan import SalesPlan
from ..http.routes import Problem
from . import review
from .catalogue import require_sales
from .leases import Lease, Leases, Stopped, bound
from .questions import statement
from .revisions import Journal, Revisions
from .state import authorize, head

CREATES = {"make that a dashboard", "create a private dashboard"}
EDITS = {
    "change the product chart to a horizontal bar chart": "horizontal",
    "change the product chart to a vertical bar chart": "vertical",
}


class PrivateBI(Protocol):
    def binding(self, actor: Principal) -> Binding: ...
    def issue(
        self, actor: Principal, intent: Intent, wire: Request, series: Comparison, *, lease
    ) -> None: ...
    def observe(self, actor: Principal, intent: Intent, wire: Request, history: History) -> Receipt: ...
    def verify(self, actor: Principal, history: History, series: Comparison) -> None: ...


def selected(jobs: Leases, lease: Lease):
    with jobs.locked(lease, cleanup=True) as (c, row):
        action = statement(row["input_text"])
        if row["base_revision"] is not None or action in CREATES or action in EDITS:
            return True
        return lease.phase == "reconciling" and bool(
            c.execute(
                "SELECT FROM operations WHERE turn_id=%s AND step_key LIKE 'bi.v1.%%' LIMIT 1",
                (lease.turn_id,),
            ).fetchone()
            is not None
        )


class Boards:
    def __init__(self, jobs: Leases, warehouse, lease: Lease, port: PrivateBI | None):
        self.jobs = jobs
        self.warehouse = warehouse
        self.lease = lease
        self.actor = lease.actor
        self.port = port
        self.store = Revisions(jobs, lease)
        self.previous = None
        self.pending = False

    def entry(self):
        return "reconcile" if self.lease.phase == "reconciling" else "resolve"

    def visit(self, stage):
        try:
            with self.jobs.tracer.component("bi").worker(self.lease.correlation, stage):
                return getattr(self, "_" + stage)()
        except Conflict:
            if stage in ("verify", "complete"):
                return self.store.defer()
            return self._stop("revision_conflict")
        except (PermissionError, Problem):
            return self._stop("scope_denied", denied=True)
        except (Pending, OSError):
            if self.pending or stage in ("verify", "compose", "complete"):
                return self.store.defer()
            return self._stop("dependency_offline")
        except ValueError:
            return self._stop("invalid_plan", denied=True)
        except Stopped:
            return self._stop("recovery_exhausted")
        except psycopg.Error as exc:
            if exc.diag.constraint_name in ("one_private_chart", "one_private_draft"):
                return self.store.defer()
            if exc.sqlstate == "K0029":
                return self._stop("revision_conflict")
            raise

    def _stop(self, code, *, denied=False):
        if self.pending:
            return self.store.defer()
        outcome = "denied" if denied else "failed"
        self.jobs.stop(self.lease, outcome=outcome, code=code)
        return outcome

    def _reconcile(self):
        self.pending = True
        with self.jobs.locked(self.lease, cleanup=True) as (c, _):
            journal = Journal.read(c, self.lease.turn_id)
        if intent := journal.pending:
            if self.port is None or self.port.binding(self.actor) != intent.spec.binding:
                return self.store.defer()
            wire = request(intent.spec, intent.step, intent.marker, journal.completed)
            # A missing lookup, even after a process death before send, is never permission to retry.
            receipt = self.port.observe(self.actor, intent, wire, journal.completed)
            self.store.settle(intent, receipt)
        self.pending = False
        return self.store.resume()

    def _resolve(self):
        p = self.actor
        lease = self.lease
        with self.jobs.locked(lease) as (c, row):
            action = statement(row["input_text"])
            if action in EDITS and row["base_revision"] is None:
                missing = True
            else:
                missing = False
                if not all(
                    p.allows(k) for k in ("read_result", "view_dashboard", "edit_dashboard")
                ) or not bound(row, lease):
                    raise PermissionError
                require_sales(c, row, pin=True)
                self.thread = row["thread_id"]
                base = self.base = head(c, row)
                if (
                    not base.result
                    or not base.cohort
                    or base.plan != SalesPlan(year=2024, population="fixed", cohort=base.cohort)
                    or row["referenced_result_id"] not in (None, base.result)
                ):
                    raise PermissionError
                pages = manifests(c, self.thread, base.cohort, base.result)
                self.log = Journal.read(c, lease.turn_id)
                if self.log.pending:
                    self.pending = True
                    raise Pending
                if row["base_revision"] is not None:
                    if action not in EDITS:
                        raise PermissionError
                    prior = self.previous = load(c, row["dashboard_id"])
                    if (
                        prior.thread != self.thread
                        or prior.spec.revision != row["base_revision"]
                        or (prior.spec.result, prior.spec.cohort) != (base.result, base.cohort)
                    ):
                        raise Conflict
                    if prior.spec.orientation == EDITS[action]:
                        raise ValueError("unchanged_orientation")
                elif action not in CREATES or row["dashboard_id"] is not None:
                    raise PermissionError
        if missing:
            return self._stop("revision_required")
        if self.port is None:
            return self._stop("dependency_offline")
        authorize(self.warehouse, lease, self.base)
        self.series = compare(self.warehouse, p, base.cohort, base.result, pages)
        approved = self.port.binding(p)
        if self.previous:
            if self.previous.spec.binding != approved:
                raise PermissionError
            self.previous.verify(self.port, p, self.series)
        prior = self.previous
        self.spec = Spec(
            dashboard=prior.spec.dashboard
            if prior
            else self.log.spec.dashboard
            if self.log.spec
            else uuid4(),
            revision=prior.spec.revision + 1 if prior else 1,
            previous=prior.digest if prior else None,
            cohort=base.cohort,
            result=base.result,
            binding=approved,
            orientation=EDITS[action] if prior else "vertical",
        )
        if self.log.spec and self.log.spec != self.spec:
            raise Conflict
        return "render"

    def _render(self):
        done = self.log.completed
        if len(done) == len(STEPS):
            return "verify"
        p = self.actor
        step = STEPS[len(done)]
        self.series.current()
        authorize(self.warehouse, self.lease, self.base)
        if self.port.binding(p) != self.spec.binding:
            raise PermissionError
        key = uuid4()
        wire = request(self.spec, step, key, done)
        intent = Intent(spec=self.spec, step=step, marker=key, wire=wire.digest)
        if review.draft(p, intent, wire, done) is not True:
            raise PermissionError("unapproved_draft")
        self.store.dispatch(self.log, intent, self.base)
        self.pending = True
        self.port.issue(p, intent, wire, self.series, lease=self.lease.token)
        receipt = self.port.observe(p, intent, wire, done)
        self.store.settle(intent, receipt)
        self.pending = False
        self.log = Journal({**done, step: Completed(intent, receipt)})
        return "render" if len(self.log.completed) < len(STEPS) else "verify"

    def _verify(self):
        self.jobs.checkpoint(self.lease, "verify")
        self.series.current()
        self.port.verify(self.actor, self.log.completed, self.series)
        return "compose"

    def _compose(self):
        self.jobs.checkpoint(self.lease, "compose")
        return "complete"

    def _complete(self):
        self.series.current()
        authorize(self.warehouse, self.lease, self.base)
        if self.port.binding(self.actor) != self.spec.binding:
            raise PermissionError
        if self.previous:
            self.previous.verify(self.port, self.actor, self.series)
        self.store.complete(self.thread, self.base, self.spec, self.log)
        return "succeeded"
