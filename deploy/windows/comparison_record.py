"""K25 and K32 exact private operator comparison. Never issue authority or infer observed turns."""
from hashlib import sha256
from uuid import UUID

from . import fixture, positive_cases as cases, positive_review as review, private_record, termination_record, trace
from .gpu_kit import require

BOUND = 4096
FIELDS = ("position", "transport", "call_kind", "status", "key", "runtime_id")
CLOSE = ("transport_complete", "transport_prefix", "arrivals", "dispatches", "unresolved", "omitted",
         "duplicate_generations", "active_runtime", "gateway_covered")


def read(raw, *, positions=cases.COUNT):
    """Accept a complete single frame including held prefixes. Keep order and original receipt bytes."""
    require(type(positions) is int and positions in (1, cases.COUNT), "comparison_scope")
    require(type(raw) is bytes and 0 < len(raw) <= BOUND + 1 and raw.endswith(b"\n"), "result_bound")
    packet = fixture.decode(raw[:-1], BOUND)
    require(tuple(packet) == ("result", "receipts") and packet["result"] in ("compared_pending", "held_reconcile")
            and raw == fixture.encode(packet) + b"\n", "result_changed")
    rows = packet["receipts"]
    require(type(rows) is list and len(rows) <= 2 * positions, "receipt_count")
    checked = []
    for row in rows:
        require(type(row) is dict and tuple(row) == FIELDS, "receipt_shape")
        item = review.Receipt(**(row | {"runtime_id": UUID(trace.correlation(row["runtime_id"]))}))
        item.check(positions=positions)
        checked.append(item)
    return packet["result"], checked, sha256(fixture.encode(rows)).hexdigest()


def compare(service, run, raw):
    name = private_record.external_id(run)
    positions = service.count
    state, receipts, digest = read(raw, positions=positions)
    report = review.compare(service, receipts, UUID(name), positions=positions)
    require(service.backend.run_id == run, "worker_changed")
    empty = not service.connections and not service.gate.active and not service.gate.depth
    claims = {k: report[k] for k in CLOSE}
    complete = state == "compared_pending" and report["transport_complete"] and empty
    frame = None
    if complete:
        require(tuple(claims.values()) == (True, positions, 2 * positions, positions, 0, 0, 0, True, True), "unmatched")
        frame = termination_record.frame(dict(run_id=name, receipts_sha256=digest, **claims, empty=True))
    return report, frame
