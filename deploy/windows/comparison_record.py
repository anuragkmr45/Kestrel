"""K25, K32 and K36 exact private operator comparison. Never issue authority or infer observed turns."""
from hashlib import sha256
from uuid import UUID

from . import (fixture, human_profile, positive_cases as cases, positive_review as review, private_record,
               termination_record, trace)
from .gpu_kit import require

BOUND = 4096
SERIES_BOUND = 16384
FIELDS = ("position", "transport", "call_kind", "status", "key", "runtime_id")
CLOSE = ("transport_complete", "transport_prefix", "arrivals", "dispatches", "unresolved", "omitted",
         "duplicate_generations", "active_runtime", "gateway_covered")


def read(raw, *, positions=cases.COUNT):
    """Accept a complete single frame including held prefixes. Keep order and original receipt bytes."""
    require(type(positions) is int and positions in (1, cases.COUNT, review.POSITIONS, human_profile.LIMIT),
            "comparison_scope")
    limit = SERIES_BOUND if positions == review.POSITIONS else BOUND
    require(type(raw) is bytes and 0 < len(raw) <= limit + 1 and raw.endswith(b"\n"), "result_bound")
    packet = fixture.decode(raw[:-1], limit)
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
    human = getattr(service, "trial", None) in ("HUMAN", "DYNAMIC", "PERSONAL")
    if human:
        # Use the gateway count. Preserve the trailing probe on an interrupted submission.
        positions = max(1, service.gate.dispatched)
    report = review.compare(service, receipts, UUID(name), positions=positions)
    require(service.backend.run_id == run, "worker_changed")
    empty = not service.connections and not service.gate.active and not service.gate.depth
    claims = {k: report[k] for k in CLOSE}
    complete = state == "compared_pending" and report["transport_complete"] and empty
    if human:
        complete = (complete and not service.stopped and service.human.accepted == positions
                    and service.validated == [True] * positions and len(service.keys) == positions)
    frame = None
    prefix = claims["transport_prefix"]
    # A controlled growth stop can acknowledge only the independently matched pairs. A dangling
    # probe, ambiguous outcome, untrusted arrival or extra row must never acquire a close receipt.
    partial = (positions == review.POSITIONS and state == "held_reconcile" and empty and 0 < prefix < positions
               and len(receipts) == 2 * prefix and service.gate.finished == prefix
               and service.gate.peak_running == 1 and not service.gate.uncertain)
    if complete or partial:
        require(tuple(claims.values()) == (complete, prefix, 2 * prefix, prefix, 0, positions - prefix,
                                           0, True, True), "unmatched")
        frame = termination_record.frame(dict(run_id=name, receipts_sha256=digest, **claims, empty=True))
    return report, frame
