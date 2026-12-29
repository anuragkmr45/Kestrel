"""Deterministic pilot worker. All external calls are outside control transactions."""

import asyncio
from dataclasses import replace

import psycopg

from warehouse.sales import Warehouse

from ..domain.analysis import Explicit, scripted
from ..domain.plan import fixed_request
from ..http.routes import Problem
from . import questions
from .effects import Effects
from .leases import Fenced, Lease, Leases, Stopped, append
from .state import authorize, head


class PilotWorker:
    def __init__(self, jobs: Leases, warehouse: Warehouse):
        self.jobs = jobs
        self.warehouse = warehouse
        self.effects = Effects(jobs)

    def process(self, lease: Lease):
        if lease.phase == "reconciling":
            return self.recover(lease)
        jobs = self.jobs
        try:
            with jobs.locked(lease) as (c, row):
                base = head(c, row)
                reply = questions.answer(c, row)
            evidence = authorize(self.warehouse, lease, base)
            if questions.words(row["input_text"]) in questions.SALES:
                if reply is None or reply[0] != "metric" or reply[1] not in questions.NET:
                    return questions.pause(jobs, lease, "metric")
                request = Explicit(year=2025)
            else:
                request = Explicit(year=fixed_request(row["input_text"]).year)
            plan = scripted(base, evidence, request)
            if plan.dimensions or plan.products or plan.excluded:
                raise ValueError("unsupported_request")
        except PermissionError:
            jobs.stop(lease, outcome="denied", code="scope_denied")
            return "denied"
        except ValueError:
            jobs.stop(lease, outcome="denied", code="unsupported_request")
            return "denied"
        jobs.checkpoint(lease, "plan")
        try:
            source = self.warehouse.prepare(lease.actor, plan)
        except PermissionError:
            jobs.stop(lease, outcome="denied", code="scope_denied")
            return "denied"
        jobs.checkpoint(lease, "preflight")
        jobs.checkpoint(lease, "execute")
        op = self.effects.dispatch(lease, source)
        # Recheck the worker token after the dispatch commit. The warehouse fences late arrivals by key.
        with jobs.locked(lease):
            pass
        try:
            with jobs.tracer.worker(lease.correlation, "execute"):
                receipt = self.warehouse.receipt(
                    lease.actor, op, source, action="submit", deadline=lease.deadline
                )
        except (psycopg.Error, OSError, ValueError):
            self.effects.uncertain(lease, op)
            return "reconcile"
        if receipt.status == "unknown":
            self.effects.uncertain(lease, op)
            return "reconcile"
        return self.finish(lease, op, source, receipt)

    def recover(self, lease):
        record = self.effects.read(lease)
        if record is None:
            return self.jobs.recover_empty(lease)
        op, status, source = record
        if status in ("failed", "cancelled"):
            self.jobs.stop(lease)
            return "stopped"
        if status == "reserved":
            return "reconcile"
        # A dropped reply is not permission to dispatch. Ask the same adapter by the immutable key.
        with self.jobs.tracer.worker(lease.correlation, "reconcile"):
            receipt = self.warehouse.receipt(lease.actor, op, source)
        if receipt.status == "unknown":
            return "reconcile"
        return self.finish(lease, op, source, receipt)

    def finish(self, lease, op, source, receipt):
        jobs = self.jobs
        plan = source.plan
        self.effects.settle(lease, op, source, receipt)
        if receipt.status != "ready":
            jobs.stop(lease)
            return "failed"
        if lease.phase == "reconciling":
            with jobs.locked(lease, cleanup=True) as (c, row):
                if row["cancel_requested_at"] or not row["in_budget"]:
                    raise Stopped("inactive")
                c.execute(
                    "UPDATE turns SET status='running',stage='resumed' WHERE turn_id=%s",
                    (lease.turn_id,),
                )
                append(c, lease)
            lease = replace(lease, phase="running")
        jobs.checkpoint(lease, "verify", operation_id=str(op), verified_result_id=str(receipt.result_id))
        if receipt.result_id not in self.warehouse.visible(lease.actor, {receipt.result_id}):
            jobs.stop(lease, outcome="denied", code="scope_denied")
            return "denied"
        value = receipt.rows[0][0]
        if value is None:
            jobs.stop(lease, code="evidence_unavailable")
            return "failed"
        answer = f"India net revenue in {plan.year} was INR {value}."
        self.effects.complete(lease, source, receipt, answer)
        return "succeeded"

    async def once(self):
        lease = await asyncio.to_thread(self.jobs.claim)
        if not lease:
            return None
        try:
            return await self.jobs.supervise(lease, lambda: asyncio.to_thread(self.process, lease))
        except Stopped:
            try:
                await asyncio.to_thread(self.jobs.stop, lease)
                return "stopped"
            except (Fenced, Stopped, Problem):
                return "reconcile"
        except (Fenced, Problem):
            return "fenced"

    async def serve(self, halt: asyncio.Event):
        while not halt.is_set():
            try:
                state = await self.once()
            except (psycopg.Error, OSError):
                state = "unavailable"
            if state in (None, "reconcile", "unavailable", "fenced"):
                try:
                    await asyncio.wait_for(halt.wait(), timeout=0.15 if state is None else 1)
                except TimeoutError:
                    pass
