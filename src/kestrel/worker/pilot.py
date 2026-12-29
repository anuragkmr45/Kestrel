"""Leased graph worker. All external calls are outside control transactions."""

import asyncio
from contextlib import suppress
from time import monotonic

import psycopg

from warehouse.execution import Cancellation
from warehouse.sales import Warehouse

from ..http.routes import Problem
from . import graph
from .boards import Boards, PrivateBI, selected
from .effects import Effects
from .flow import Analysis
from .idle import IdleHistory
from .leases import Fenced, Lease, Leases, Stopped
from .model import ModelRoute


class PilotWorker:
    def __init__(
        self,
        jobs: Leases,
        warehouse: Warehouse,
        *,
        model: ModelRoute | None = None,
        dashboards: PrivateBI | None = None,
    ):
        self.jobs = jobs
        self.warehouse = warehouse
        self.effects = Effects(jobs)
        self.model = model
        self.dashboards = dashboards
        graph.prepare()

    def process(self, lease: Lease, cancel: Cancellation | None = None):
        flow = Analysis(self.jobs, self.effects, self.warehouse, lease, cancel, self.model)
        try:
            if selected(self.jobs, lease):
                flow = Boards(self.jobs, self.warehouse, lease, self.dashboards)
            return graph.run(flow.entry(), flow)
        except Stopped:
            # Reconciliation may have advanced the phase under the original token.
            try:
                self.jobs.stop(flow.lease)
                return "stopped"
            except (Stopped, Fenced, Problem):
                return "reconcile"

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
        history = IdleHistory(self.jobs, self.warehouse)
        next_check = 0.0
        while not halt.is_set():
            try:
                state = await self.once()
            except (psycopg.Error, OSError):
                state = "unavailable"
            if state is None and not halt.is_set() and monotonic() >= next_check:
                # Yield between owners even when no work is due. Interactive
                # claims always go first. No private model or free text here.
                with suppress(Problem, psycopg.Error, OSError):
                    await asyncio.to_thread(history.once)
                next_check = monotonic() + 0.5
            if state in (None, "reconcile", "unavailable", "fenced"):
                try:
                    await asyncio.wait_for(halt.wait(), timeout=0.15 if state is None else 1)
                except TimeoutError:
                    pass
