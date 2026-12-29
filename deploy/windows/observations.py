"""Private Windows side of K33. Retain only a bounded in-memory view of one isolated run."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import isfinite

from . import metrics, trace
from .gpu_kit import require

ROUTES = {"GET /health": "health", "GET /ready": "ready", "POST /v1/chat/completions": "execute"}


@dataclass(slots=True, repr=False)
class Attempt:
    """Arrival order belongs to this process. It is never a Mac transport or retry number."""
    arrival: int
    turn: str | None = None
    route: str = "unattributed"
    span: trace.Span | None = None
    busy: bool = False
    wait_ms: float | None = None
    service_ms: float | None = None
    settled_ms: float | None = None
    # The most recent arrival seen when this HTTP exchange ended. Local to
    # one observer, independent of the engine cleanup and the caller's clock.
    last_arrival: int | None = None

    def bind(self, key, route):
        # Only the gateway can bind, after both authentication checks.
        self.turn = trace.correlation(key)
        self.route = ROUTES[route]

    def valid(self):
        if (type(self.arrival) is not int or type(self.last_arrival) is not int
                or not 1 <= self.arrival <= self.last_arrival):
            return False
        if self.span is None or any(type(v) not in (float, int) or not isfinite(v) or v < 0
                                    for v in (self.wait_ms, self.service_ms, self.settled_ms) if v is not None):
            return False
        if self.turn is None:
            return (self.route == "unattributed" and self.span.outcome != "ok" and not self.busy
                    and self.wait_ms is self.service_ms is self.settled_ms is None)
        stage = "execute" if self.route == "execute" else "health"
        if (self.route not in ROUTES.values() or self.turn != self.span.correlation_id
                or self.span.stage != stage):
            return False
        if stage == "health":
            return (self.wait_ms is self.service_ms is self.settled_ms is None
                    and (not self.busy or (self.route == "ready" and self.span.outcome == "unavailable")))
        if self.busy or (self.service_ms is None) != (self.settled_ms is None):
            return False
        if self.service_ms is not None and self.wait_ms is None:
            return False
        if self.span.outcome == "capacity":
            return self.wait_ms is None
        return self.span.outcome != "ok" or self.service_ms is not None


class Window:
    """Attach before the first measured admission. Overflow invalidates coverage without affecting service."""

    def __init__(self, service, limit):
        require(type(limit) is int and 1 <= limit <= 4096 and not service.connections
                and not service.gate.active and not service.gate.depth and not service.gate.dispatched
                and service.observations is None and not service.traces.export() and not service.traces.evicted,
                "observation_window")
        self.limit = limit
        self.rows = []
        self.dropped = 0
        self.offset = service.accepted
        self.sent = service.responses
        service.observations = self

    def begin(self):
        if len(self.rows) >= self.limit:
            self.dropped += 1
            return None
        item = Attempt(len(self.rows) + 1)
        self.rows.append(item)
        return item

    def finish(self, item, span):
        item.last_arrival = len(self.rows) + self.dropped
        item.span = span

    def matches(self, turns, *, unattributed=0):
        """Compare an independent local expectation in arrival order per turn, never reply order.

        Only already matched transport observations belong here. An absent Mac dispatch, an
        uncertain attempt or an untrusted ID cannot be recovered by inventing an ordinal.
        """
        if (self.dropped or type(unattributed) is not int or unattributed < 0 or type(turns) is not dict
                or not self.rows or len(turns) > self.limit):
            return False
        seen = defaultdict(list)
        anonymous = 0
        for index, row in enumerate(self.rows, 1):
            if row.arrival != index or not row.valid() or row.last_arrival > len(self.rows):
                return False
            if row.turn is None:
                anonymous += 1
            else:
                seen[row.turn].append((row.route, row.span.outcome))
        return anonymous == unattributed and seen == turns

    def report(self, service):
        """Match each R03 span once. A completed send is never evidence of client acceptance."""
        gate = service.gate
        spans = Counter(trace.Span(**row) for row in service.traces.export())
        terminal = [row for row in self.rows if row.span is not None]
        trusted = [row for row in terminal if row.turn is not None]
        outcome = Counter(row.span.outcome for row in terminal)
        waiting = [row.wait_ms for row in terminal if row.wait_ms is not None]
        service_ms = [row.service_ms for row in terminal if row.service_ms is not None]
        settled = [row.settled_ms for row in terminal if row.settled_ms is not None]
        actual = Counter((row.wait_ms, row.service_ms) for row in terminal if row.wait_ms is not None)
        measured = Counter(service.completed_ms) + Counter(gate.failure_times)
        idle = not (service.connections or gate.active or gate.depth or gate.running)
        covered = (service.observations is self and idle and not self.dropped and not service.traces.evicted
                   and not gate.timing_drops and 0 < len(terminal) == len(self.rows) == service.accepted - self.offset
                   and all(row.arrival == i and row.valid() and row.last_arrival <= len(self.rows)
                           for i, row in enumerate(self.rows, 1))
                   and spans == Counter(row.span for row in terminal)
                   and outcome["ok"] == service.responses - self.sent
                   and actual == measured
                   and len(service_ms) == gate.dispatched == gate.finished == len(settled)
                   and gate.overflows == outcome["capacity"])
        ready = [r for r in trusted if r.route == "ready" and r.span.outcome == "unavailable"]
        return dict(covered=covered, local_idle=idle, reconciliation_required=gate.uncertain,
                    seen=len(self.rows) + self.dropped, dropped=self.dropped, terminal=len(terminal),
                    trusted=len(trusted), unattributed=len(terminal) - len(trusted),
                    turns=len({r.turn for r in trusted}), outcomes=dict(outcome),
                    busy_ready=sum(r.busy for r in ready), down_ready=sum(not r.busy for r in ready),
                    refused_before_queue=sum(r.wait_ms is None and r.route == "execute" for r in trusted),
                    failed_wait=sum(r.wait_ms is not None and r.service_ms is None for r in terminal),
                    failed_dispatch=sum(r.service_ms is not None and r.span.outcome != "ok" for r in terminal),
                    queue_ms=metrics.quantiles(waiting), service_ms=metrics.quantiles(service_ms),
                    local_settlement_ms=metrics.quantiles(settled))
