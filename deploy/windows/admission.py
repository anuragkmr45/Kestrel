"""One active generation with a finite FIFO, absolute deadlines and fail-closed recovery."""
import asyncio
from collections import deque
from dataclasses import dataclass
import math

from .fixture import Rejected


class Uncertain(Exception):
    """The engine has not confirmed that a cancelled or interrupted generation ended."""


@dataclass(frozen=True, slots=True)
class Served:
    value: object
    queue_ms: float
    service_ms: float


class GenerationGate:
    """Single event loop. No caller text, aliases or credentials retained in counters."""

    def __init__(self, waiting=19):
        if type(waiting) is not int or not 0 <= waiting <= 19:
            raise ValueError("queue_limit")
        self.limit = waiting
        self._queue = deque()
        self._ticket = None
        self._running = None
        self._available = True
        self._uncertain = False
        self._closed = False
        self.dispatched = self.peak_waiting = self.rejected = 0
        self.running = self.peak_running = self.finished = 0
        self.timeouts = self.cancelled = self.failed = 0
        self.overflows = self.timing_drops = 0
        self.failure_times = deque(maxlen=4096)
        self.peak_queue_ms = 0.0

    @property
    def ready(self):
        return self._available and not self._uncertain and not self._closed

    @property
    def uncertain(self):
        return self._uncertain

    @property
    def active(self):
        return int(self._ticket is not None)

    @property
    def depth(self):
        return len(self._queue)

    @property
    def has_capacity(self):
        return self.ready and (not self.active or self.depth < self.limit)

    def _reject_waiters(self):
        while self._queue:
            future = self._queue.popleft()
            if not future.done():
                future.set_result(False)

    def available(self, healthy):
        if type(healthy) is not bool:
            raise ValueError("invalid_health")
        self._available = healthy
        if not healthy:
            self._reject_waiters()

    def reconciled(self):
        """Call only after independently confirming no engine job remains."""
        if self.active or self._closed:
            raise RuntimeError("cannot_reconcile")
        self._uncertain = False

    def stop(self):
        self._closed = True
        self._reject_waiters()
        if self._running is not None and not self._running.cancelling():
            self._running.cancel()

    async def drain(self, seconds=2):
        """No slot reuse on shutdown. The supervisor must reconcile a stuck engine."""
        self.stop()
        running = self._running
        if running is not None:
            _, pending = await asyncio.wait((running,), timeout=seconds)
            if pending:
                self._uncertain = True
        if self._uncertain:
            raise Uncertain("unconfirmed_shutdown")

    def _release(self, ticket):
        if self._ticket is not ticket:
            if ticket in self._queue:
                self._queue.remove(ticket)
            return
        self._ticket = self._running = None
        if not self.ready:
            self._reject_waiters()
            return
        while self._queue:
            next_ticket = self._queue.popleft()
            if not next_ticket.done():
                self._ticket = next_ticket
                next_ticket.set_result(True)
                return

    def _finish(self, ticket, task):
        # A slow cancellation must retain the slot even after its caller's deadline.
        if not task.cancelled():
            error = task.exception()
            if error is not None and not isinstance(error, Rejected):
                self._uncertain = True
        self._release(ticket)

    async def _measure(self, operation, observation):
        """Count actual service executions, excluding a slot reserved for a waking waiter."""
        self.running += 1
        self.peak_running = max(self.peak_running, self.running)
        loop = asyncio.get_running_loop()
        began = loop.time()
        try:
            if self.running != 1:
                self._uncertain = True
                raise Uncertain("concurrent_dispatch")
            return await operation()
        finally:
            if observation is not None:
                observation.settled_ms = 1000 * (loop.time() - began)
            self.running -= 1
            self.finished += 1

    async def run(self, operation, deadline, *, observation=None):
        loop = asyncio.get_running_loop()
        arrival = loop.time()
        if type(deadline) not in (float, int) or not math.isfinite(deadline) or deadline <= arrival:
            self.timeouts += 1
            raise Rejected("deadline", 504)
        if not self.ready:
            self.rejected += 1
            raise Rejected("unavailable", 503)
        if not self.has_capacity:
            self.overflows += 1
            self.rejected += 1
            raise Rejected("capacity", 429)
        ticket = loop.create_future()
        if self.active:
            self._queue.append(ticket)
            self.peak_waiting = max(self.peak_waiting, self.depth)
        else:
            self._ticket = ticket
            ticket.set_result(True)
        task = start = None
        completed = False
        try:
            async with asyncio.timeout_at(deadline):
                if not await ticket or not self.ready:
                    raise Rejected("unavailable", 503)
                dispatch = loop.time()
                if dispatch >= deadline:
                    raise TimeoutError
                start = dispatch
                self.dispatched += 1
                task = asyncio.create_task(self._measure(operation, observation))
                self._running = task
                task.add_done_callback(lambda done: self._finish(ticket, done))
                # Wait without propagating client cancellation to cleanup. The gate
                # owns cancellation and _finish retrieves every late exception.
                # A cancelled shield can report that exception a second time.
                await asyncio.wait((task,))
                value = task.result()
                finish = loop.time()
                if finish >= deadline:
                    raise TimeoutError
                if not self.ready:
                    raise Rejected("unavailable", 503)
                completed = True
                return Served(value, 1000 * (start - arrival), 1000 * (finish - start))
        except asyncio.CancelledError:
            self.cancelled += 1
            if self._closed and not asyncio.current_task().cancelling():
                raise Rejected("unavailable", 503) from None
            raise
        except TimeoutError:
            self.timeouts += 1
            raise Rejected("deadline", 504) from None
        except Rejected:
            self.rejected += 1
            raise
        except Exception:
            self.failed += 1
            raise Rejected("unavailable", 503) from None
        finally:
            cut = loop.time()
            wait_ms = 1000 * ((cut if start is None else start) - arrival)
            if observation is not None:
                # The caller can lose the reply before the worker finishes cancellation.
                observation.wait_ms = wait_ms
                if start is not None:
                    observation.service_ms = 1000 * ((finish if completed else cut) - start)
            self.peak_queue_ms = max(self.peak_queue_ms, wait_ms)
            if not completed:
                # Elapsed at failure, never a claim that cancellation has settled on the device.
                self.timing_drops += int(len(self.failure_times) == self.failure_times.maxlen)
                self.failure_times.append((wait_ms, None if start is None else 1000 * (cut - start)))
            if task is None:
                self._release(ticket)
            elif not task.done() and not task.cancelling():
                task.cancel()
