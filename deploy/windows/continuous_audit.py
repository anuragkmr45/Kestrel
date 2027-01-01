"""I06/E09 read-only inspection of operator-protected records after the route has retired."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import islice
import os
import re
import stat

from . import continuous_control as control, fixture, metrics, private_record, runtime_worker, token_budget, trace
from . import enrollment, identity_store as store, private_endpoint, windows_probe
from .gpu_kit import require

KINDS = {
    "cprobe": (), "cadmit": (), "cdispatch": ("sequence",), "cengine": (*runtime_worker.STATS, "valid"),
    "chealth": ("outcome", "duration_ms", "wait_ms"), "cfinish": ("outcome", "duration_ms", "wait_ms"),
    "creject": ("category",), "cfirst": ("input_tokens", "first_ns"),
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
    # Older stores have terminal-only timing. A new dispatch explicitly
    # commits to a first-token frame, so a missing frame cannot count as success.
    extra = ()
    if kind == "cdispatch" and "first_required" in row:
        require(row["first_required"] is True, "dispatch_progress")
        extra = ("first_required",)
    require(kind in KINDS and set(row) == {"epoch", "phase", "utc", *KINDS[kind], *extra}
            and row["phase"] in {"proof", "personal"} and number(row["epoch"], 1), "evidence_fields")
    if kind == "creject":
        require(row["phase"] == "personal" and type(row["category"]) is str
                and row["category"] in runtime_worker.PLAN_ERRORS | {"invalid_output"}, "rejection_category")
    if kind == "cfirst":
        require(number(row["input_tokens"], 1) and row["input_tokens"] <= token_budget.PROFILE["input_cap"]
                and number(row["first_ns"], 1) and row["first_ns"] <= 120 * 10**9, "progress_sample")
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


def ordered(stamps, status):
    """Compare causal stages within one request. A cancelled pipe may finish draining later."""
    steps = ["cprobe", "chealth", "cadmit", "cdispatch"]
    progress = [stamps[kind] for kind in ("cdispatch", "cfirst", "cengine") if kind in stamps]
    if progress != sorted(progress):
        return False
    if status == "ok" or "creject" in stamps:
        steps.extend(("cfirst", "cengine", "creject"))
    steps.append("cfinish")
    times = [stamps[kind] for kind in steps if kind in stamps]
    return times == sorted(times)


def distribution(values):
    return metrics.quantiles(values) if len(values) <= 4096 else {"n": len(values)}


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
    positions, proofs, modes = {}, set(), set()
    epoch_limits = {}
    timely = True
    if start:
        began, limit = map(control.timestamp, (start["start"], start["end"]))
        committed_at = control.timestamp(start["utc"])
        timely = began <= committed_at < limit
        if end:
            closed = control.timestamp(end["utc"])
            timely &= closed >= committed_at and (end["reason"] != "expired" or closed >= limit)
    counts, failed = Counter(), Counter()
    times, first, waiting, gateway = [], [], [], []
    incomplete = 0
    for key, group in records.items():
        view = next(iter(group.values()))
        phase, epoch = view["phase"], view["epoch"]
        proof = phase == "proof"
        require(all(v["epoch"] == epoch and v["phase"] == phase for v in group.values()), "changed_epoch")
        require((not end or epoch <= end["epochs"]) and (proof or start and epoch >= 2), "phase")
        stamps = {kind: control.timestamp(row["utc"]) for kind, row in group.items()}
        status = group.get("cfinish", {}).get("outcome")
        timely &= ordered(stamps, status)
        earliest, latest = min(stamps.values()), max(stamps.values())
        low, high = epoch_limits.get(epoch, (earliest, latest))
        epoch_limits[epoch] = (min(earliest, low), max(latest, high))
        if start:
            if proof:
                # The rounded lease start can precede the final proof. The marker cannot.
                timely &= latest <= committed_at
            else:
                # A cancelled request may settle after cutoff. New admissions and successful drains cannot.
                for kind, row in group.items():
                    at = stamps[kind]
                    timely &= at >= committed_at
                    if kind in {"cprobe", "cadmit", "cdispatch"} or row.get("outcome") == "ok":
                        timely &= at < limit
        if end:
            timely &= latest <= control.timestamp(end["utc"])
        if proof:
            require(epoch in {1, 2} and epoch not in proofs, "repeated_proof")
            proofs.add(epoch)
        probe = group.get("chealth", {}).get("outcome")
        if not proof and status:
            final = group["cfinish"]
            gateway.append(final["duration_ms"])
            if final["wait_ms"] is not None:
                waiting.append(final["wait_ms"])
        engine = group.get("cengine")
        dispatched = "cdispatch" in group
        rejected = "creject" in group
        missing = ("cprobe" not in group or not probe or not status or "cadmit" not in group
                   or probe != "ok" or (dispatched and engine is None))
        sample = group.get("cfirst")
        if dispatched:
            observed = group["cdispatch"].get("first_required", False)
            modes.add(observed)
            missing |= observed != bool(sample)
            position = group["cdispatch"]["sequence"]
            require(position not in positions, "repeated_dispatch")
            positions[position] = (key, status, epoch, proof, rejected, stamps["cdispatch"])
            counts["dispatches"] += 1
        if sample:
            missing |= not dispatched
            counts["first_observed"] += 1
            counts["first_unsettled"] += int(engine is None)
            if engine:
                missing |= any(sample[k] != engine[k] for k in KINDS["cfirst"])
        if engine:
            missing |= not dispatched
            counts["validated"] += engine["valid"]
            counts["measured"] += 1
            if not proof:
                for field in ("input_tokens", "output_tokens"):
                    counts[field] += engine[field]
                times.append(engine["total_ns"] / 1e6)
                first.append(engine["first_ns"] / 1e6)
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
    # Rotation requires an idle gateway. Idle epochs can be absent from the journal.
    windows = [epoch_limits[epoch] for epoch in sorted(epoch_limits)]
    timely &= all(previous[1] <= current[0] for previous, current in zip(windows, windows[1:]))
    digest, personal = sha256(), sha256()
    contiguous = True
    last_epoch, last_dispatch = 0, float("-inf")
    for expected, (index, position) in enumerate(sorted(positions.items()), 1):
        key, status, epoch, proof, rejected, dispatched_at = position
        timely &= last_epoch <= epoch and last_dispatch <= dispatched_at
        last_epoch, last_dispatch = epoch, dispatched_at
        contiguous &= expected == index and ((proof and index == epoch) or (not proof and index > 2))
        if status == "ok":
            raw = (("rejected:" if rejected else "") + key + "\n").encode("ascii")
            digest.update(raw)
            if not proof:
                personal.update(raw)
    reconciled = bool(timely and end and not incomplete and contiguous and len(modes) <= 1
                      and end["worker_absent"] and end["listener_absent"]
                      and end["committed"] == bool(start) and sum(failed.values()) == end["errors"]
                      and all(counts[k] == end[k] for k in ("health", "dispatches", "successes"))
                      and digest.hexdigest() == end["pairs_sha256"]
                      and (not start or counts["proof_successes"] == 2))
    summary = {k: counts[k] for k in ("health", "dispatches", "successes", "proof_successes", "personal_successes",
                                     "personal_rejections", "measured", "validated", "input_tokens", "output_tokens")}
    if True in modes or counts["first_observed"]:
        summary.update(first_observed=counts["first_observed"], first_unsettled=counts["first_unsettled"])
    summary.update(reconciled=reconciled, timing_consistent=timely, missing=incomplete, failures=dict(failed),
                   personal_model_ms=distribution(times), personal_first_ms=distribution(first),
                   personal_wait_ms=distribution(waiting), personal_gateway_ms=distribution(gateway),
                   closed=bool(end and end["worker_absent"] and end["listener_absent"]))
    if end:
        summary.update(reason=end["reason"], epochs=end["epochs"], denied=end["denied"],
                       committed=end["committed"], pressure=end["pressure"], fault=end["fault"],
                       samples=end["samples"], peak_vram_mib=end["peak_vram_mib"])
    return summary, personal.hexdigest()


# Read only closed operator stores. The process receives no certificate, key,
# content or filename in its command line. It returns one named ACL per entry.
_ACLS = """
$ErrorActionPreference = 'Stop'
foreach ($n in $env:KESTREL_AUDIT_NAMES.Split(',')) {
    $path = Join-Path -Path $env:KESTREL_AUDIT_PARENT -ChildPath $n
    $n + ' ' + (Get-Acl -LiteralPath $path -ErrorAction Stop).Sddl
}
"""
_BATCH = 64


def _snapshot(folder):
    stamps = {}
    for path in folder.iterdir():
        if path.name in (store.MODEL_FILES[0], enrollment.MODEL_KEY, enrollment.MODEL_REQUEST):
            continue
        kind, _, suffix = path.name.partition("-")
        require((kind in KINDS or kind == "cend") and re.fullmatch(r"[0-9a-f]{32}\.json", suffix),
                "unexpected_journal_file")
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 2048
                and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                and path.resolve(strict=True) == path, "journal_file")
        stamps[path.name] = info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
    return stamps


def _checked_rows(folder, owner, stamps):
    names = iter(stamps)
    while batch := tuple(islice(names, _BATCH)):
        env = os.environ | {"KESTREL_AUDIT_PARENT": str(folder), "KESTREL_AUDIT_NAMES": ",".join(batch)}
        output = windows_probe.run("WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-NonInteractive",
                                   "-Command", _ACLS, env=env, timeout=15)
        rows = output.splitlines()
        require(len(rows) == len(batch), "acl_count")
        for expected, row in zip(batch, rows, strict=True):
            name, _, sddl = row.partition(" ")
            require(name == expected, "acl_order")
            store.check_sddl(sddl, owner, directory=False)
        for name in batch:
            stamp, data = private_endpoint._read(folder / name)
            require(stamp.metadata == stamps[name], "journal_changed")
            kind, key = name[:-5].split("-")
            yield kind, key, data


def inspect_retired(trial, run):
    """Operator supplies the independently verified worker after route and process cleanup.

    Require a disabled service and stable protected entries. Return the same
    aggregate and private comparison digest as inspect, including partial evidence.
    """
    require(trial in store.RESIDENT_STORES, "resident_trial")
    private_record.external_id(run)
    folder, owner = store.directory(model=True, trial=trial)
    enrollment.retired_model(folder, owner)
    stamps = _snapshot(folder)
    result = inspect(run, _checked_rows(folder, owner, stamps))
    require(_snapshot(folder) == stamps, "journal_changed")
    enrollment.retired_model(folder, owner)
    return result
