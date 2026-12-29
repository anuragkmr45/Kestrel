"""K25 transport accounting. In-memory observations only. No authority to advance or retry."""
from collections import Counter
from dataclasses import dataclass
import json
from uuid import UUID

from . import fixture, metrics, positive_cases as cases, trace
from .gpu_kit import require

MAX_ATTEMPTS = json.loads((fixture.ROOT / "contracts/workflow.json").read_bytes())["limits"][
    "model_transport_attempts_per_turn"]
UNRESOLVED = {"issued", "unknown"}
TERMINAL = {"answered", "not_sent", "invalid", "rejected"}


@dataclass(frozen=True, slots=True, repr=False)
class Receipt:
    """Private caller observation. The caller owns the position and durable transport ordinal."""
    position: int
    transport: int
    call_kind: str
    status: str
    key: str
    runtime_id: UUID

    def check(self):
        require(type(self.position) is int and 1 <= self.position <= cases.COUNT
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


def compare(service, receipts, runtime_id):
    """Compare a single ordered window to caller evidence without exporting trace identities."""
    require(type(runtime_id) is UUID and runtime_id.int and type(receipts) is list
            and len(receipts) <= cases.COUNT * MAX_ATTEMPTS and service.observations is not None, "family_bound")
    for item in receipts:
        require(type(item) is Receipt, "receipt_type")
        item.check()
    window = service.observations
    counts = window.report(service)
    require(counts["local_idle"], "unsettled")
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
        for i in range(cases.COUNT):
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
    complete = (prefix == cases.COUNT and len(receipts) == counts["seen"] == 2 * cases.COUNT
                and service.gate.dispatched == cases.COUNT and service.gate.peak_running == 1)
    # Preserve the cost of rejected work, uncredited replies and observed duplicate dispatches.
    # An omitted service interval never becomes a zero-valued sample.
    return dict(transport_complete=complete, eligible=cases.COUNT, transport_prefix=prefix,
                probes=len(receipts) - len(generation), generation_records=len(generation),
                answered=sum(r.status == "answered" for r in generation), unresolved=unresolved,
                omitted=cases.COUNT - len({r.position for r in generation}),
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
