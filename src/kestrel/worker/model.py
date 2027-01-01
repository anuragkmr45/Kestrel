"""Optional K24 private model path. Only a period correction may reach this adapter."""

import asyncio
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from time import monotonic
from uuid import UUID

from warehouse.execution import Cancellation
from warehouse.sales import Warehouse

from ..adapters.inference.analysis import AnalysisClient, Runtime
from ..adapters.inference.private import TurnBudget, Unavailable
from ..adapters.inference.projection import year_decoder
from ..domain.analysis import Base, Explicit
from ..domain.proposal import Prompt
from .attempts import Attempts
from .catalogue import require_sales
from .guard import ProposalGuard
from .leases import Lease, Leases, Stopped


class AwaitingTermination(RuntimeError):
    """Do not close an issued attempt or start another plan."""


@dataclass(frozen=True, slots=True, repr=False)
class Reservation:
    challenge: UUID
    correlation: UUID
    run_id: UUID
    transport: int
    model_revision: str


@dataclass(frozen=True, slots=True, repr=False)
class _Journal:
    log: Attempts
    runtime: Runtime
    client: AnalysisClient
    reserve: Callable[[Reservation], bool]

    def begin(self, generation: bool):
        if self.client.observe() != self.runtime:
            raise Unavailable("unqualified_runtime")
        self.runtime.verify()
        key = self.log.begin(generation)
        if key is None:
            return None
        lease = self.log.lease
        try:
            with self.log.jobs.locked(lease) as (c, row):
                require_sales(c, row)
                ordinal = row["checkpoint"]["attempts"]["transport"]
            # Transfer no user data. This is not an HTTP header. The trusted
            # reservation acknowledgement precedes transmission on this run.
            challenge = Reservation(
                key, lease.correlation, self.runtime.run_id, ordinal, self.runtime.model_revision
            )
            if self.reserve(challenge) is not True:
                raise Unavailable("unbound_attempt")
            self.client.require_runtime(self.runtime)
            with self.log.jobs.locked(lease) as (c, row):
                require_sales(c, row)
                if row["checkpoint"].get("proposal_ref") != str(key):
                    raise Stopped("stale_attempt")
        except BaseException:
            self.log.finish(key, "not_sent")
            raise
        return key

    def finish(self, key: UUID, outcome: str):
        self.log.finish(key, outcome)


@dataclass(frozen=True, slots=True, repr=False)
class Proposed:
    guard: ProposalGuard
    journal: _Journal
    key: UUID
    prompt: Prompt
    content: bytes

    def check(self):
        record = self.journal.log
        record.require_answer(self.key)
        plan = self.guard.check(record.lease, self.prompt, self.content)
        self.journal.client.require_runtime(self.journal.runtime)
        return plan


async def _monitored(call, cancel: Cancellation | None):
    if cancel is None:
        return await call
    task = asyncio.create_task(call)
    try:
        while not task.done():
            if cancel.cancelled:
                raise Stopped("cancelled")
            await asyncio.wait({task}, timeout=0.05)
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task


@dataclass(frozen=True, slots=True, repr=False)
class ModelRoute:
    """Injected by the private harness. The normal pilot has no configured route."""

    factory: Callable[[], AnalysisClient]
    reserve: Callable[[Reservation], bool]

    @staticmethod
    def eligible(base: Base, request: Explicit):
        old = base.plan
        return bool(
            old
            and not old.dimensions
            and old.population == "all_permitted"
            and request.year is not None
            and request == Explicit(year=request.year)
        )

    def propose(
        self, jobs: Leases, warehouse: Warehouse, lease: Lease, cancel: Cancellation | None
    ) -> Proposed:
        client = self.factory()
        runtime = client.observe()
        if (
            not isinstance(runtime, Runtime)
            or not isinstance(runtime.run_id, UUID)
            or runtime.run_id.version != 4
        ):
            raise Unavailable("unqualified_runtime")
        runtime.verify()
        guard = ProposalGuard(jobs, warehouse, client.meter)
        prompt = guard.prompt(lease)
        year_decoder(prompt)
        with jobs.locked(lease) as (c, row):
            remaining = c.execute(
                "SELECT extract(epoch FROM %s::timestamptz-clock_timestamp())", (row["deadline_at"],)
            ).fetchone()[0]
            total = row["checkpoint"].get("attempts", {}).get("transport", 0)
        if remaining <= 0 or cancel and cancel.cancelled:
            raise Stopped("inactive")
        record = Attempts(jobs, lease, runtime.run_id)
        journal = _Journal(record, runtime, client, self.reserve)
        budget = TurnBudget(
            lease.correlation, monotonic() + float(remaining), attempts=total, journal=journal
        )

        async def execute():
            nonlocal prompt, journal
            while True:
                await client.probe(budget)
                client.require_runtime(runtime)
                try:
                    content = await client.propose(budget, prompt)
                except Unavailable as error:
                    if str(error) != "invalid_completion" or budget.uncertain or prompt.repair:
                        raise
                    # One canonical repair. No previous response or user history is echoed.
                    prompt = guard.repair(lease, prompt)
                    journal = replace(journal, log=replace(record, repair=True))
                    budget.journal = journal
                    continue
                if not budget.answered:
                    raise Stopped("unsettled_reply")
                return Proposed(guard, journal, budget.answered, prompt, content)

        # PilotWorker runs its synchronous graph in a supervised worker thread.
        # Use a fresh isolated client and loop per turn. No event loop is shared.
        try:
            return asyncio.run(_monitored(execute(), cancel))
        except (Stopped, Unavailable):
            if budget.uncertain or client.channel.unsettled:
                raise AwaitingTermination("inference_uncertain") from None
            raise
