"""K25, K32 and K36 transport accounting. In-memory observations only. No authority to advance or retry."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from uuid import UUID

from . import dynamic_plan, fixture, human_profile, metrics, positive_cases as cases, trace
from .gpu_kit import require
from .identity_store import CATALOGUE, INTERACTIVE

MAX_ATTEMPTS = json.loads((fixture.ROOT / "contracts/workflow.json").read_bytes())["limits"][
    "model_transport_attempts_per_turn"]
UNRESOLVED = {"issued", "unknown"}
TERMINAL = {"answered", "not_sent", "invalid", "rejected"}
SERIES = (1, 5, 10, 20)
POSITIONS = sum(SERIES)


@dataclass(frozen=True, slots=True, repr=False)
class Receipt:
    """Private caller observation. The caller owns the position and durable transport ordinal."""
    position: int
    transport: int
    call_kind: str
    status: str
    key: str
    runtime_id: UUID

    def check(self, *, positions=cases.COUNT):
        require(type(positions) is int and (1 <= positions <= 20 or positions == POSITIONS)
                and type(self.position) is int and 1 <= self.position <= positions
                and type(self.transport) is int and 1 <= self.transport <= MAX_ATTEMPTS
                and type(self.runtime_id) is UUID and self.runtime_id.int
                and type(self.call_kind) is str and type(self.status) is str
                and ((self.call_kind == "health" and self.status == "probe")
                     or (self.call_kind in {"analysis", "repair"} and self.status in TERMINAL | UNRESOLVED)),
                "invalid_receipt")
        trace.correlation(self.key)


def paired(receipt, event):
    """A health record witnesses an attempt. Its success must come from the trusted gateway."""
    route = "health" if receipt.call_kind == "health" else "execute"
    return (event.turn == receipt.key and event.route == route and event.span is not None
            and event.span.outcome == "ok" and event.valid())


def checked_window(service, receipts, runtime_id, positions):
    require(type(runtime_id) is UUID and runtime_id.int and type(receipts) is list
            and len(receipts) <= positions * MAX_ATTEMPTS and service.observations is not None, "family_bound")
    for item in receipts:
        require(type(item) is Receipt, "receipt_type")
        item.check(positions=positions)
    window = service.observations
    counts = window.report(service)
    require(counts["local_idle"], "unsettled")
    return window, counts


def compare(service, receipts, runtime_id, *, positions=cases.COUNT):
    """Only an interactive session has a variable count. Never trust a caller's reported length."""
    scope = getattr(service, "trial", None)
    if scope in INTERACTIVE:
        limit = dynamic_plan.LIMIT if scope in CATALOGUE else human_profile.LIMIT
        require(service.count == limit and type(positions) is int
                and 1 <= positions <= service.count and positions == max(1, service.gate.dispatched),
                "comparison_scope")
    else:
        require(type(positions) is int and positions in (1, cases.COUNT, POSITIONS)
                and positions == getattr(service, "count", cases.COUNT)
                and (scope == "K36") == (positions == POSITIONS), "comparison_scope")
    window, counts = checked_window(service, receipts, runtime_id, positions)
    clean = (counts["covered"] and not counts["unattributed"] and not counts["reconciliation_required"])
    active = all(r.runtime_id == runtime_id for r in receipts)
    generation = [r for r in receipts if r.call_kind != "health"]
    unresolved = sum(r.status in UNRESOLVED for r in generation)
    observed = Counter(row.turn for row in window.rows if row.turn and row.route == "execute")
    requested = Counter(r.key for r in generation)
    # Pair in admission order. Grouping by turn first would hide reordered transports.
    prefix = 0
    keys = set()
    if clean:
        for i in range(positions):
            offset = 2 * i
            if min(len(receipts), len(window.rows)) < offset + 2:
                break
            probe, answer = receipts[offset:offset + 2]
            if (probe.position != i + 1 or answer.position != i + 1
                    or probe.runtime_id != runtime_id or answer.runtime_id != runtime_id
                    or probe.key != answer.key or probe.key in keys
                    or (probe.transport, probe.call_kind) != (1, "health")
                    or (answer.transport, answer.call_kind, answer.status) != (2, "analysis", "answered")
                    or window.rows[offset].last_arrival != offset + 1
                    or window.rows[offset + 1].last_arrival != offset + 2
                    or not paired(probe, window.rows[offset]) or not paired(answer, window.rows[offset + 1])):
                break
            keys.add(probe.key)
            prefix += 1
    complete = (prefix == positions and len(receipts) == counts["seen"] == 2 * positions
                and service.gate.dispatched == positions and service.gate.peak_running == 1)
    # Preserve the cost of rejected work, uncredited replies and observed duplicate dispatches.
    # An omitted service interval never becomes a zero-valued sample.
    return dict(transport_complete=complete, eligible=positions, transport_prefix=prefix,
                probes=len(receipts) - len(generation), generation_records=len(generation),
                answered=sum(r.status == "answered" for r in generation), unresolved=unresolved,
                omitted=positions - len({r.position for r in generation}),
                duplicate_generations=len(generation) - len({r.position for r in generation}),
                generation_outcomes=dict(Counter(r.status for r in generation)),
                without_trusted_arrival=(requested - observed).total() if counts["covered"] else None,
                unmatched_arrivals=(observed - requested).total() if counts["covered"] else None,
                active_runtime=active if receipts else None,
                gateway_covered=counts["covered"], arrivals=counts["seen"], dispatches=service.gate.dispatched,
                untrusted=counts["unattributed"], refused_before_queue=counts["refused_before_queue"],
                failed_dispatch=counts["failed_dispatch"], requires_review=not complete,
                queue_ms=counts["queue_ms"], service_ms=counts["service_ms"],
                failed_service_ms=metrics.incidents(service.gate)["failed_service_ms"],
                settlement_ms=counts["local_settlement_ms"])


def compare_wave(service, keys, receipts, runtime_id):
    """K36 final model wave. Compare a private ordered caller roster, never global reply order.

    Separate owners may interleave. Each position still needs one completed probe
    before its own analysis arrives. Only the caller can confirm receipt.
    """
    from .benchmark import LOADS

    require(type(keys) is tuple and len(keys) in LOADS
            and len({trace.correlation(key) for key in keys}) == len(keys), "invalid_roster")
    users = len(keys)
    window, counts = checked_window(service, receipts, runtime_id, users)
    callers = defaultdict(list)
    arrivals = defaultdict(list)
    for item in receipts:
        callers[item.position].append(item)
    for event in window.rows:
        arrivals[event.turn].append(event)

    matches = 0
    overlaps = 0
    for i, key in enumerate(keys, 1):
        pair = callers[i]
        events = arrivals[key]
        if (len(pair) != 2 or len(events) != 2
                or not all(r.runtime_id == runtime_id and r.key == key for r in pair)
                or (pair[0].transport, pair[0].call_kind, pair[0].status) != (1, "health", "probe")
                or (pair[1].transport, pair[1].call_kind) != (2, "analysis")
                or not all(paired(r, event) for r, event in zip(pair, events, strict=True))):
            continue
        if events[0].last_arrival >= events[1].arrival:
            overlaps += 1
        elif pair[1].status == "answered":
            matches += 1
    generation = [r for r in receipts if r.call_kind != "health"]
    attempted = Counter(r.key for r in generation if r.status != "not_sent")
    observed = Counter(r.turn for r in window.rows if r.turn and r.route == "execute")
    unresolved = sum(r.status in UNRESOLVED for r in generation)
    gate = service.gate
    complete = (counts["covered"] and not counts["reconciliation_required"] and not counts["unattributed"]
                and matches == users == gate.dispatched == gate.finished and gate.peak_running == 1
                and gate.peak_waiting < users and len(receipts) == counts["seen"] == users * 2)
    return dict(transport_complete=complete, planned=users, matched=matches, overlaps=overlaps,
                probes=len(receipts) - len(generation), generation_records=len(generation),
                generation_outcomes=dict(Counter(r.status for r in generation)), unresolved=unresolved,
                omitted=users - len({r.position for r in generation}),
                duplicates=len(generation) - len({r.position for r in generation}),
                without_trusted_arrival=(attempted - observed).total() if counts["covered"] else None,
                unexpected_arrivals=(observed - attempted).total() if counts["covered"] else None,
                unattributed=counts["unattributed"], failed_dispatch=counts["failed_dispatch"],
                refused_before_queue=counts["refused_before_queue"], failed_wait=counts["failed_wait"],
                dispatches=gate.dispatched, peak_running=gate.peak_running, peak_waiting=gate.peak_waiting,
                requires_review=not complete, arrivals=counts["seen"], covered=counts["covered"],
                queue_ms=counts["queue_ms"], service_ms=counts["service_ms"],
                failed_service_ms=metrics.incidents(gate)["failed_service_ms"],
                settlement_ms=counts["local_settlement_ms"])
