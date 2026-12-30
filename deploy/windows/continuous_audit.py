"""I06/E09 read-only inspection of operator-protected records after the route has retired."""
from collections import Counter, defaultdict
from hashlib import sha256
import re

from . import continuous_control as control, fixture, metrics, private_record, runtime_worker, trace
from .gpu_kit import require

KINDS = {
    "cprobe": (), "cadmit": (), "cdispatch": ("sequence",), "cengine": (*runtime_worker.STATS, "valid"),
    "chealth": ("outcome", "duration_ms", "wait_ms"), "cfinish": ("outcome", "duration_ms", "wait_ms"),
    "creject": ("category",),
    "cbegin": ("start", "end", "successes", "vram_mib"),
}
TERMINAL = {"reason", "worker_absent", "listener_absent", "committed", "epochs", "health", "dispatches",
            "successes", "errors", "denied", "peak_waiting", "pressure", "fault", "peak_vram_mib",
            "samples", "pairs_sha256", "utc"}
DEADLINES = {"expired", "verification_expired", "heartbeat_lost", "credential_expired", "clock_changed",
             "revoked", "withdrawn", "control_failure", "control_lost", "evidence_failure",
             "unreconciled_response"}


def number(value, low=0):
    return type(value) is int and low <= value


def verified(kind, key, raw):
    row = fixture.decode(raw, 2048)
    require(fixture.encode(row) == raw, "noncanonical")
    control.timestamp(row["utc"])
    if kind == "cend":
        flags = {"committed", "worker_absent", "listener_absent", "fault", "pressure"}
        require(set(row) == TERMINAL and all(type(row[k]) is bool for k in flags)
                and all(number(row[k]) for k in TERMINAL - flags - {"reason", "utc", "pairs_sha256"})
                and row["peak_waiting"] <= 1 and row["reason"] in DEADLINES
                and re.fullmatch("[0-9a-f]{64}", row["pairs_sha256"]), "terminal")
        return row
    require(kind in KINDS and set(row) == {"epoch", "phase", "utc", *KINDS[kind]}
            and row["phase"] in {"proof", "personal"} and number(row["epoch"], 1), "evidence_fields")
    if kind == "creject":
        require(row["phase"] == "personal" and type(row["category"]) is str
                and row["category"] in runtime_worker.PLAN_ERRORS | {"invalid_output"}, "rejection_category")
    if kind == "cengine":
        runtime_worker.stats_valid({k: row[k] for k in runtime_worker.STATS})
        require(type(row["valid"]) is bool, "engine_sampling")
    if kind in {"chealth", "cfinish"}:
        trace.Span(key, "health" if kind == "chealth" else "execute", row["outcome"], row["duration_ms"])
        require(row["wait_ms"] is None or (kind == "cfinish" and number(row["wait_ms"])), "queue")
    if kind == "cdispatch":
        require(number(row["sequence"], 1), "dispatch_order")
    if kind == "cbegin":
        require(row["phase"] == "personal" and row["epoch"] == 2 and row["successes"] == 2
                and number(row["vram_mib"], 1) and number(row["successes"])
                and control.timestamp(row["end"]) - control.timestamp(row["start"]) == control.SECONDS,
                "interval")
    return row


def inspect(run, entries):
    """Input is an iterator of (kind, internal UUID, checked bytes). Never return identifiers."""
    records = defaultdict(dict)
    runtime = private_record.external_id(run)
    for kind, internal, raw in entries:
        key = private_record.external_id(internal)
        require((key == runtime) == (kind in ("cbegin", "cend")) and kind not in records[key], "mixed_or_repeated")
        records[key][kind] = verified(kind, key, raw)
    service = records.pop(runtime, {})
    end = service.get("cend")
    start = service.get("cbegin")
    positions, proofs = {}, set()
    timely = True
    if start:
        began, limit = map(control.timestamp, (start["start"], start["end"]))
        timely = began <= control.timestamp(start["utc"]) < limit
        if end:
            closed = control.timestamp(end["utc"])
            timely &= closed >= began and (end["reason"] != "expired" or closed >= limit)
    counts, failed = Counter(), Counter()
    times = []
    incomplete = 0
    for key, group in records.items():
        view = next(iter(group.values()))
        phase, epoch = view["phase"], view["epoch"]
        proof = phase == "proof"
        require(all(v["epoch"] == epoch and v["phase"] == phase for v in group.values()), "changed_epoch")
        require((not end or epoch <= end["epochs"]) and (proof or start and epoch >= 2), "phase")
        if start:
            if proof:
                # Activation is rounded down to UTC seconds. Both proof responses must precede the marker.
                timely &= all(control.timestamp(v["utc"]) <= control.timestamp(start["utc"])
                              for v in group.values())
            else:
                # A cancelled request may settle after cutoff. New admissions and successful drains cannot.
                for kind, row in group.items():
                    at = control.timestamp(row["utc"])
                    timely &= at >= began
                    if kind in {"cprobe", "cadmit", "cdispatch"} or row.get("outcome") == "ok":
                        timely &= at < limit
        if end:
            timely &= all(control.timestamp(v["utc"]) <= control.timestamp(end["utc"]) for v in group.values())
        if proof:
            require(epoch in {1, 2} and epoch not in proofs, "repeated_proof")
            proofs.add(epoch)
        probe = group.get("chealth", {}).get("outcome")
        status = group.get("cfinish", {}).get("outcome")
        engine = group.get("cengine")
        dispatched = "cdispatch" in group
        rejected = "creject" in group
        missing = ("cprobe" not in group or not probe or not status or "cadmit" not in group
                   or probe != "ok" or (dispatched and engine is None))
        if dispatched:
            position = group["cdispatch"]["sequence"]
            require(position not in positions, "repeated_dispatch")
            positions[position] = (key, status, epoch, proof, rejected)
            counts["dispatches"] += 1
        if engine:
            missing |= not dispatched
            counts["validated"] += engine["valid"]
            counts["measured"] += 1
            if not proof:
                for field in ("input_tokens", "output_tokens"):
                    counts[field] += engine[field]
                times.append(engine["total_ns"] / 1e6)
        if rejected:
            missing |= not (engine and not engine["valid"] and dispatched and not proof)
        if status == "ok":
            missing |= not (engine and engine["valid"] != rejected and dispatched)
            counts["successes"] += 1
            if not missing:
                if rejected:
                    counts["personal_rejections"] += 1
                else:
                    counts["proof_successes" if proof else "personal_successes"] += 1
        if probe == "ok":
            counts["health"] += 1
        for code in (probe, status):
            if code and code != "ok":
                failed[code] += 1
        incomplete += int(missing)
    digest, personal = sha256(), sha256()
    contiguous = True
    for expected, (index, (key, status, epoch, proof, rejected)) in enumerate(sorted(positions.items()), 1):
        contiguous &= expected == index and ((proof and index == epoch) or (not proof and index > 2))
        if status == "ok":
            raw = (("rejected:" if rejected else "") + key + "\n").encode("ascii")
            digest.update(raw)
            if not proof:
                personal.update(raw)
    reconciled = bool(timely and end and not incomplete and contiguous and end["worker_absent"] and end["listener_absent"]
                      and end["committed"] == bool(start) and sum(failed.values()) == end["errors"]
                      and all(counts[k] == end[k] for k in ("health", "dispatches", "successes"))
                      and digest.hexdigest() == end["pairs_sha256"]
                      and (not start or counts["proof_successes"] == 2))
    summary = {k: counts[k] for k in ("health", "dispatches", "successes", "proof_successes", "personal_successes",
                                     "personal_rejections", "measured", "validated", "input_tokens", "output_tokens")}
    summary.update(reconciled=reconciled, timing_consistent=timely, missing=incomplete, failures=dict(failed),
                   personal_model_ms=metrics.quantiles(times) if len(times) <= 4096 else {"n": len(times)},
                   closed=bool(end and end["worker_absent"] and end["listener_absent"]))
    if end:
        summary.update(reason=end["reason"], epochs=end["epochs"], denied=end["denied"],
                       committed=end["committed"], pressure=end["pressure"], fault=end["fault"],
                       samples=end["samples"], peak_vram_mib=end["peak_vram_mib"])
    return summary, personal.hexdigest()
