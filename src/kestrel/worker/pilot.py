"""Deterministic pilot worker. All external calls are outside control transactions."""

import asyncio
from contextlib import suppress
from dataclasses import replace

import psycopg

from warehouse.execution import Cancellation
from warehouse.sales import Warehouse

from ..domain.analysis import scripted
from ..http.routes import Problem
from . import deterministic, questions
from .effects import Effects
from .leases import Fenced, Lease, Leases, Stopped, append
from .state import authorize, head, products


class PilotWorker:
    def __init__(self, jobs: Leases, warehouse: Warehouse):
        self.jobs = jobs
        self.warehouse = warehouse
        self.effects = Effects(jobs)

    def process(self, lease: Lease, cancel: Cancellation | None = None):
        if lease.phase == "reconciling":
            return self.recover(lease)
        jobs = self.jobs
        try:
            with jobs.locked(lease) as (c, row):
                base = head(c, row)
                reply = questions.answer(c, row)
            evidence = authorize(self.warehouse, lease, base)
            if questions.words(row["input_text"]) == "now compare germany":
                if not base.plan or not self.warehouse.permits_market(lease.actor, base.plan, "Germany"):
                    raise PermissionError("scope_denied")
                if reply is None:
                    return questions.pause(jobs, lease, "market")
                raise ValueError("unapproved_market_plan")
            if row["referenced_result_id"] is not None and row["referenced_result_id"] not in (
                base.result,
                base.cohort,
            ):
                raise ValueError("reference_mismatch")
            request = deterministic.request(base, row["input_text"], reply)
            if isinstance(request, str):
                return questions.pause(jobs, lease, request)
            evidence = products(self.warehouse, lease, evidence, request)
            plan = scripted(base, evidence, request)
        except PermissionError:
            jobs.stop(lease, outcome="denied", code="scope_denied")
            return "denied"
        except ValueError:
            jobs.stop(lease, outcome="denied", code="unsupported_request")
            return "denied"
        jobs.checkpoint(lease, "plan")
        try:
            source = self.warehouse.prepare(lease.actor, plan)
            jobs.checkpoint(lease, "preflight")
            self.warehouse.preflight(lease.actor, source, lease.deadline, cancel)
        except PermissionError:
            jobs.stop(lease, outcome="denied", code="scope_denied")
            return "denied"
        except (ValueError, TimeoutError, InterruptedError, psycopg.errors.QueryCanceled):
            jobs.stop(lease, code="budget_exhausted")
            return "stopped"
        jobs.checkpoint(lease, "execute")
        try:
            op = self.effects.dispatch(lease, source)
        except PermissionError:
            jobs.stop(lease, outcome="denied", code="scope_denied")
            return "denied"
        # Recheck the worker token after the dispatch commit. The warehouse fences late arrivals by key.
        try:
            with jobs.locked(lease):
                pass
            with jobs.tracer.worker(lease.correlation, "execute"):
                receipt = self.warehouse.receipt(
                    lease.actor, op, source, action="submit", deadline=lease.deadline, cancel=cancel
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
                receipt = self.warehouse.receipt(lease.actor, op, source, action="stop_if_absent")
            except (psycopg.Error, OSError, ValueError):
                self.effects.uncertain(lease, op)
                return "reconcile"
        except (psycopg.Error, OSError):
            self.effects.uncertain(lease, op)
            return "reconcile"
        if receipt.status == "unknown":
            self.effects.uncertain(lease, op)
            return "reconcile"
        return self.finish(lease, op, source, receipt)

    def recover(self, lease):
        try:
            record = self.effects.read(lease)
        except ValueError:
            return self.effects.defer(lease)
        if record is None:
            return self.jobs.recover_empty(lease)
        op, status, source = record
        if status in ("failed", "cancelled"):
            self.jobs.stop(lease)
            return "stopped"
        if status == "reserved":
            self.effects.abandon_reservation(lease, op)
            self.jobs.stop(lease, code="recovery_exhausted")
            return "stopped"
        try:
            with self.jobs.tracer.worker(lease.correlation, "reconcile"):
                receipt = self.warehouse.receipt(lease.actor, op, source)
                if receipt.status == "unknown" and status in ("dispatching", "unknown"):
                    # A successful empty lookup is not proof of failure. Race late arrivals
                    # on the same key. Never invoke submit from this path.
                    receipt = self.warehouse.receipt(lease.actor, op, source, action="stop_if_absent")
        except (psycopg.Error, OSError, ValueError):
            return self.effects.defer(lease)
        if receipt.status == "unknown" or status == "succeeded" and receipt.status != "ready":
            return self.effects.defer(lease)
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
                    "UPDATE turns SET status='running',stage='resumed',reason_code=NULL WHERE turn_id=%s",
                    (lease.turn_id,),
                )
                append(c, lease)
            lease = replace(lease, phase="running")
        jobs.checkpoint(lease, "verify", operation_id=str(op), verified_result_id=str(receipt.result_id))
        if receipt.result_id not in self.warehouse.visible(lease.actor, {receipt.result_id}):
            jobs.stop(lease, outcome="denied", code="scope_denied")
            return "denied"
        try:
            answer = deterministic.describe(plan, receipt)
            self.effects.complete(lease, source, receipt, answer, cohort=plan.cohort)
        except PermissionError:
            jobs.stop(lease, outcome="denied", code="scope_denied")
            return "denied"
        return "succeeded"

    def check_active(self, lease):
        with self.jobs.locked(lease):
            pass

    async def monitored(self, lease):
        if lease.phase == "reconciling":
            return await asyncio.to_thread(self.process, lease)
        cancel = Cancellation()
        work = asyncio.create_task(asyncio.to_thread(self.process, lease, cancel))
        try:
            while not work.done():
                if (await asyncio.wait({work}, timeout=0.15))[0]:
                    break
                try:
                    await asyncio.to_thread(self.check_active, lease)
                except (Stopped, Fenced, Problem, psycopg.Error):
                    await asyncio.to_thread(cancel.cancel)
            return work.result()
        finally:
            if not work.done():
                await asyncio.to_thread(cancel.cancel)
                with suppress(Exception):
                    await asyncio.shield(work)

    async def once(self):
        lease = await asyncio.to_thread(self.jobs.claim)
        if not lease:
            return None
        try:
            return await self.jobs.supervise(lease, lambda: self.monitored(lease))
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
