"""One invocation's private, short-lived node inputs. No raw data enters graph state."""

from dataclasses import replace
from uuid import UUID

import psycopg

from warehouse.execution import Cancellation
from warehouse.sales import Receipt, Source, Warehouse

from ..adapters.inference.private import Unavailable
from ..domain.analysis import Base, Evidence, Explicit, candidate, reduce
from ..domain.plan import SalesPlan
from ..http.contract import decode
from . import deterministic, questions, review
from .attempts import recover_model
from .catalogue import require_sales
from .effects import Effects
from .leases import Lease, Leases, Stopped, append, bound
from .model import AwaitingTermination, ModelRoute, Proposed
from .state import authorize, head, products


class Analysis:
    """Each instance belongs to one lease. Recover only from authoritative records."""

    base: Base
    request: Explicit
    question: str
    evidence: Evidence
    proposal: dict
    plan: SalesPlan
    source: Source
    op: UUID
    receipt: Receipt
    answer: str

    def __init__(
        self,
        jobs: Leases,
        effects: Effects,
        warehouse: Warehouse,
        lease: Lease,
        cancel: Cancellation | None,
        model: ModelRoute | None = None,
    ):
        self.jobs = jobs
        self.effects = effects
        self.warehouse = warehouse
        self.lease = lease
        self.cancel = cancel
        self.model = model
        self.model_reply: Proposed | None = None

    def entry(self) -> str:
        # The ledger takes precedence over a cursor even if a process died
        # between the external commit and local receipt persistence.
        with self.jobs.locked(self.lease, cleanup=True) as (c, row):
            if self.lease.phase == "reconciling":
                return "reconcile"
            state = row["checkpoint"]
            if (
                not bound(row, self.lease)
                or state.get("next_node") != "resolve"
                or {"plan_ref", "operation_id", "verified_result_id"} & state.keys()
            ):
                raise Stopped("stale_cursor")
            if c.execute(
                "SELECT 1 FROM operations WHERE turn_id=%s LIMIT 1", (self.lease.turn_id,)
            ).fetchone():
                raise Stopped("issued_operation")
            return "resolve"

    def visit(self, stage: str) -> str:
        try:
            # Stage names come only from the static graph, never a model.
            with self.jobs.tracer.component("graph").worker(self.lease.correlation, stage):
                return getattr(self, "_" + stage)()
        except AwaitingTermination:
            return "deferred"
        except Unavailable:
            self.jobs.stop(self.lease, code="dependency_offline")
            return "failed"
        except PermissionError:
            self.jobs.stop(self.lease, outcome="denied", code="scope_denied")
            return "denied"
        except ValueError:
            if stage not in {"resolve", "retrieve", "plan", "validate"}:
                raise
            self.jobs.stop(self.lease, outcome="denied", code="unsupported_request")
            return "denied"

    def _resolve(self):
        lease = self.lease
        with self.jobs.locked(lease) as (c, row):
            self.base = head(c, row)
            reply = questions.answer(c, row)
            if row["dashboard_id"] is not None or row["referenced_result_id"] not in (
                None,
                self.base.result,
                self.base.cohort,
            ):
                raise ValueError("reference_mismatch")
        if questions.words(row["input_text"]) == "now compare germany":
            if not self.base.plan or not self.warehouse.permits_market(
                lease.actor, self.base.plan, "Germany"
            ):
                raise PermissionError("scope_denied")
            authorize(self.warehouse, lease, self.base)
            if reply is not None:
                raise ValueError("unapproved_market_plan")
            self.question = "market"
            return "clarify"
        request = deterministic.request(self.base, row["input_text"], reply)
        if isinstance(request, str):
            authorize(self.warehouse, lease, self.base)
            self.question = request
            return "clarify"
        self.request = request
        return "retrieve"

    def _clarify(self):
        return questions.pause(self.jobs, self.lease, self.question)

    def _retrieve(self):
        with self.jobs.tracer.component("checkpoint").worker(self.lease.correlation, "retrieve"):
            with self.jobs.locked(self.lease) as (c, row):
                release = require_sales(c, row, pin=True)
                self.jobs.record(
                    c, row, self.lease, "retrieve", catalogue_id=str(release), evidence_revision=5
                )
                append(c, self.lease)
        evidence = authorize(self.warehouse, self.lease, self.base)
        self.evidence = products(self.warehouse, self.lease, evidence, self.request)
        return "plan"

    def _plan(self):
        self.jobs.checkpoint(self.lease, "plan")
        if self.model and self.model.eligible(self.base, self.request):
            self.model_reply = self.model.propose(self.jobs, self.warehouse, self.lease, self.cancel)
            self.proposal = decode(self.model_reply.content, 8192)
        else:
            self.proposal = candidate(self.base, self.evidence, self.request)
        return "validate"

    def _validate(self):
        self.jobs.checkpoint(self.lease, "validate")
        self.plan = reduce(self.base, self.evidence, self.proposal, self.request)
        if self.model_reply and self.model_reply.check() != self.plan:
            raise PermissionError("changed_intent")
        self.plan.analysis()
        return "preflight"

    def _preflight(self):
        lease = self.lease
        self.jobs.checkpoint(lease, "preflight")
        try:
            self.source = self.warehouse.prepare(lease.actor, self.plan)
            try:
                approved = review.query(
                    lease.actor, self.base, self.evidence, self.request, self.plan, self.source
                )
            except PermissionError:
                raise
            except OSError:
                raise Unavailable("review_offline") from None
            if approved is not True:
                raise PermissionError("unapproved_source")
            self.warehouse.preflight(lease.actor, self.source, lease.deadline, self.cancel)
        except (ValueError, TimeoutError, InterruptedError, psycopg.errors.QueryCanceled):
            self.jobs.stop(lease, code="budget_exhausted")
            return "stopped"
        return "execute"

    def _execute(self):
        lease = self.lease
        if self.model_reply and (
            self.model_reply.prompt.binding.scope_version != self.source.scope_version
            or self.model_reply.check() != self.source.plan
        ):
            raise PermissionError("stale_binding")
        self.op = self.effects.dispatch(lease, self.source)
        try:
            with self.jobs.locked(lease) as (c, row):
                require_sales(c, row)
            with self.jobs.tracer.component("warehouse").worker(lease.correlation, "execute"):
                self.receipt = self.warehouse.receipt(
                    lease.actor,
                    self.op,
                    self.source,
                    action="submit",
                    deadline=lease.deadline,
                    cancel=self.cancel,
                )
        except (
            Stopped,
            ValueError,
            TimeoutError,
            InterruptedError,
            PermissionError,
            psycopg.errors.QueryCanceled,
        ):
            try:
                self.receipt = self.warehouse.receipt(
                    lease.actor, self.op, self.source, action="stop_if_absent"
                )
            except (psycopg.Error, OSError, ValueError):
                self.effects.uncertain(lease, self.op)
                return "deferred"
        except (psycopg.Error, OSError):
            self.effects.uncertain(lease, self.op)
            return "deferred"
        if self.receipt.status == "unknown":
            self.effects.uncertain(lease, self.op)
            return "deferred"
        return "verify"

    def _reconcile(self):
        lease = self.lease
        try:
            record = self.effects.read(lease)
        except ValueError:
            self.effects.defer(lease)
            return "deferred"
        if record is None:
            inference = recover_model(self.jobs, lease)
            if inference is not None:
                return inference
            result = self.jobs.recover_empty(lease)
            return "deferred" if result == "reconcile" else result
        self.op, status, self.source = record
        if status in ("failed", "cancelled"):
            self.jobs.stop(lease)
            return "stopped"
        if status == "reserved":
            self.effects.abandon_reservation(lease, self.op)
            self.jobs.stop(lease, code="recovery_exhausted")
            return "stopped"
        try:
            with self.jobs.tracer.component("warehouse").worker(lease.correlation, "reconcile"):
                self.receipt = self.warehouse.receipt(lease.actor, self.op, self.source)
                if self.receipt.status == "unknown" and status in ("dispatching", "unknown"):
                    # A missing receipt is never permission to submit the job again.
                    self.receipt = self.warehouse.receipt(
                        lease.actor, self.op, self.source, action="stop_if_absent"
                    )
        except (psycopg.Error, OSError, ValueError):
            self.effects.defer(lease)
            return "deferred"
        if self.receipt.status == "unknown" or status == "succeeded" and self.receipt.status != "ready":
            self.effects.defer(lease)
            return "deferred"
        return "verify"

    def _verify(self):
        lease = self.lease
        self.effects.settle(lease, self.op, self.source, self.receipt)
        if self.receipt.status != "ready":
            self.jobs.stop(lease)
            return "failed"
        result = self.receipt.result_id
        with self.jobs.locked(lease, cleanup=True) as (c, row):
            state = row["checkpoint"]
            if row["cancel_requested_at"] or not row["in_budget"]:
                raise Stopped("inactive")
            if (
                not bound(row, lease)
                or state.get("operation_id", str(self.op)) != str(self.op)
                or state.get("plan_ref", str(self.op)) != str(self.op)
                or state.get("verified_result_id", str(result)) != str(result)
            ):
                raise Stopped("stale_cursor")
            if lease.phase == "reconciling":
                c.execute(
                    "UPDATE turns SET status='running',stage='resumed',reason_code=NULL WHERE turn_id=%s",
                    (lease.turn_id,),
                )
                append(c, lease)
                lease = replace(lease, phase="running")
            if "verified_result_id" not in state:
                self.jobs.record(
                    c,
                    row,
                    lease,
                    "verify",
                    operation_id=str(self.op),
                    plan_ref=str(self.op),
                    verified_result_id=str(result),
                )
                append(c, lease)
        self.lease = lease
        if result not in self.warehouse.visible(lease.actor, {result}):
            raise PermissionError("result_withdrawn")
        self.plan = self.source.plan
        return "compose"

    def _compose(self):
        self.jobs.checkpoint(self.lease, "compose")
        self.answer = deterministic.describe(self.plan, self.receipt)
        return "complete"

    def _complete(self):
        self.effects.complete(
            self.lease,
            self.source,
            self.receipt,
            self.answer,
            cohort=self.plan.cohort,
            input_units=self.model_reply.prompt.input_tokens if self.model_reply else 0,
        )
        return "succeeded"
