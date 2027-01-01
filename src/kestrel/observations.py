"""K33 bounded, process-local measurements. No prompts, raw routes or exception text."""

import asyncio
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from threading import Lock
from time import monotonic_ns
from uuid import UUID

from .http.contract import OPERATIONS, decode
from .http.routes import Problem
from .telemetry import MAX_DURATION_MS, Tracer, span_line

WINDOW = 512
COMPONENTS = ("graph", "checkpoint", "warehouse", "simulation", "inference", "bi")


def summarize(values: list[int]):
    ordered = sorted(values)
    n = len(ordered)
    return dict(samples=n, p95_ms=ordered[(95 * n - 1) // 100], max_ms=ordered[-1])


class Observations(Tracer):
    """A separate bounded window per process, with optional exact-match lookup by trusted ID."""

    def __init__(self):
        self._lock = Lock()
        self._events = deque(maxlen=WINDOW)
        self._total = 0
        self._components = {
            name: Tracer(lambda event, key=name: self._record(event, key)) for name in COMPONENTS
        }
        super().__init__(self._record)

    def component(self, name):
        return self._components[name]

    def _add(self, event):
        with self._lock:
            self._events.append(event)
            self._total += 1

    def _record(self, line: str, component=None):
        span = decode(line.encode(), cap=256)
        if not isinstance(span, dict) or span_line(**span) != line:
            raise ValueError("invalid_span")
        label = span["stage"] if component is None else component + "." + span["stage"]
        self._add((span["correlation_id"], label, span["outcome"], span["duration_ms"], None))

    def queued(self, request_id: UUID, elapsed_ms: int) -> None:
        if (
            not isinstance(request_id, UUID)
            or request_id.version != 4
            or type(elapsed_ms) is not int
            or elapsed_ms < 0
        ):
            self.dropped += 1
            return
        self._add((str(request_id), "queue", "ok", min(elapsed_ms, MAX_DURATION_MS), None))

    @contextmanager
    def authorizing(self, request_id: UUID):
        outcome = "error"
        start = monotonic_ns()
        try:
            yield
            outcome = "ok"
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        except Problem as exc:
            if exc.status in {401, 403, 404}:
                outcome = "denied"
            raise
        finally:
            if isinstance(request_id, UUID) and request_id.version == 4:
                duration = min(MAX_DURATION_MS, (monotonic_ns() - start) // 1_000_000)
                self._add((str(request_id), "authorize", outcome, duration, None))
            else:
                self.dropped += 1

    def http(self, request_id, operation, outcome, status, start_ns):
        # This process keeps the route split separately. No headers, path or user labels.
        try:
            route = operation if type(operation) is str and operation in OPERATIONS else "other"
            group = str(status // 100) + "xx" if type(status) is int and 100 <= status < 600 else "lost"
            elapsed = min(MAX_DURATION_MS, max(0, (monotonic_ns() - start_ns) // 1_000_000))
            span_line(
                correlation_id=str(request_id), stage="accepted", outcome=outcome, duration_ms=elapsed
            )
            self._add((str(request_id), "accepted", outcome, elapsed, (route, group)))
        except Exception:
            self.dropped += 1

    def report(self, request_id: UUID | None = None):
        if request_id is not None and (not isinstance(request_id, UUID) or request_id.version != 4):
            raise ValueError("invalid_lookup")
        with self._lock:
            total, events = self._total, list(self._events)
        durations = defaultdict(list)
        outcomes, http = Counter(), Counter()
        for ident, stage, outcome, elapsed, route in events:
            if request_id and ident != str(request_id):
                continue
            durations[stage].append(elapsed)
            outcomes[outcome] += 1
            if route is not None:
                http[".".join(route)] += 1
        return dict(
            selected=sum(outcomes.values()),
            retained=len(events),
            evicted=total - len(events),
            dropped=self.dropped + sum(x.dropped for x in self._components.values()),
            outcomes=dict(outcomes),
            timings={k: summarize(v) for k, v in durations.items()},
            http=dict(http),
        )
