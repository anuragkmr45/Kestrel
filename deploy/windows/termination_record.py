"""MAC-K24-010 bounded operator frames. No networking, issuer, database or authority here."""
from dataclasses import asdict
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from . import dynamic_plan, fixture, interruption, private_record, runtime_worker, trace
from .gpu_kit import require

FENCES = ("process_exited", "container_absent", "no_survivor", "device_idle", "route_disabled", "sender_fenced")
TIMES = ("admitted_at", "withdrawn_at", "drained_at", "stopped_at", "idle_at", "restarted_at", "checked_at")
MAXIMUM = 2048


def frame(item):
    raw = fixture.encode(item)
    require(type(item) is dict and 0 < len(raw) <= MAXIMUM and b"\r" not in raw and b"\n" not in raw
            and fixture.encode(fixture.decode(raw, MAXIMUM)) == raw, "invalid_operator_frame")
    return raw + b"\n"


def read(line, fields):
    require(type(line) is bytes and 0 < len(line) <= MAXIMUM + 1 and line.endswith(b"\n"), "missing_frame")
    item = fixture.decode(line[:-1], MAXIMUM)
    require(tuple(item) == tuple(fields) and frame(item) == line, "operator_frame_changed")
    return item


def stamp(value):
    require(type(value) is datetime and value.utcoffset() == timedelta(0), "utc_required")
    return value.isoformat()


def utc(value):
    require(type(value) is str and len(value) <= 40, "utc_required")
    point = datetime.fromisoformat(value)
    require(value == stamp(point), "noncanonical_time")
    return point


def clock(before, remote, after, elapsed):
    """The whole observed offset interval must be inside two seconds."""
    stamp(before)
    stamp(after)
    point = utc(remote)
    require(type(elapsed) in (float, int) and 0 <= elapsed <= 2 and before <= after
            and abs((after - before).total_seconds() - elapsed) <= .1
            and max(abs((point - before).total_seconds()), abs((point - after).total_seconds())) <= 2,
            "clock_uncertain")
    return after


def runtime(run, raw, now, sampler, *, restarted=None, series=False, dynamic=False):
    stamp(now)
    require(type(dynamic) is bool and (not dynamic or series is True), "dynamic_scope")
    require(not series or restarted is None, "series_has_no_replacement")
    checked = private_record.envelope("runtime", run, raw, now, series=series)
    envelope = fixture.decode(checked, MAXIMUM)
    require(sampler == (dynamic_plan.MASK if dynamic else runtime_worker.ANNUAL_MASK), "sampler_changed")
    envelope["sampler_sha256"] = sampler
    if restarted is not None:
        envelope["restarted_at"] = stamp(restarted)
        require(restarted <= now, "future_start")
    return frame(envelope)


def reserved(raw, seen, command):
    """Compare an independent command observation and the two read-backs byte for byte."""
    reservation = interruption.Reservation.from_operator(raw)
    expected = reservation.bind(UUID(reservation.worker).hex, UUID(trace.correlation(command)).hex)
    require(type(seen) is tuple and len(seen) == 2 and all(type(piece) is bytes
            and piece == fixture.encode(expected) for piece in seen), "reservation_mismatch")
    return frame(dict(binding=fixture.decode(seen[0], 512), reserved=fixture.decode(seen[1], 512), command=command))


def disposition(reservation, run, marker, event, command, counts, fences, times):
    """First replacement frame, after independent original retirement and observed Mac fencing."""
    require(type(reservation) is interruption.Reservation and reservation.ordinal == 2, "original_binding")
    expected = reservation.bind(run, UUID(trace.correlation(command)).hex)
    require(type(marker) is bytes and marker == fixture.encode(expected),
            "original_command")
    require(type(event) is trace.Span and event.correlation_id == expected["correlation"]
            and event.stage == "execute" and event.outcome in ("cancelled", "unavailable")
            and event.duration_ms <= 15000, "interruption_span")
    require(type(counts) is tuple and counts == (1, 0, 0) and all(type(v) is int for v in counts)
            and set(fences) == set(FENCES) and all(v is True for v in fences.values()), "incomplete_retirement")
    require(type(times) is tuple and len(times) == 5 and all(stamp(t) for t in times)
            and times == tuple(sorted(times)), "retirement_order")
    item = dict(dispatch=expected, span=asdict(event), command=command,
                admissions=counts[0], active=counts[1], queued=counts[2])
    item.update((k, fences[k]) for k in FENCES)
    item.update(zip(TIMES[:5], map(stamp, times), strict=True))
    return frame(item)


def close(original, replacement, restarted, checked, *, observed, probe_at, bracket, now):
    """Build two bounded frames only after separate operator observations of the replacement."""
    fields = ("dispatch", "span", "command", "admissions", "active", "queued") + FENCES + TIMES[:5]
    data = read(original, fields)
    claim = data["dispatch"]
    require(type(claim) is dict and type(data["span"]) is dict and set(claim) == {
        "attempt", "correlation", "ordinal", "worker", "revision", "command"}, "invalid_binding")
    reservation = interruption.Reservation.from_operator(fixture.encode({k: v for k, v in claim.items()
                                                                         if k != "command"}))
    run = UUID(trace.correlation(claim["worker"])).hex
    require(disposition(reservation, run, fixture.encode(claim), trace.Span(**data["span"]), data["command"],
                        tuple(data[k] for k in fields[3:6]), {k: data[k] for k in FENCES},
                        tuple(utc(data[k]) for k in TIMES[:5])) == original, "changed_original")
    command = trace.correlation(observed["command"])
    require(command == claim["command"] == data["command"] and observed["replacement"] == replacement
            and observed["checked_at"] == checked and observed["retired"] is True
            and observed["service_identity_verified"] is True and observed["empty"] is True,
            "witness_mismatch")
    bracket = clock(*bracket)
    for point in (restarted, checked, probe_at, bracket, now):
        stamp(point)
    require(utc(data["idle_at"]) < restarted <= probe_at <= checked <= now
            and bracket <= now < bracket + timedelta(seconds=5) and bracket >= probe_at
            and now < min(probe_at, checked) + timedelta(seconds=30), "stale_receipt")
    doc = dict(challenge=claim["attempt"], correlation=claim["correlation"], original=claim["worker"],
               command=command, replacement=replacement, proof=str(uuid4()))
    require(len({trace.correlation(v) for v in doc.values()}) == 6, "identity_collision")
    doc.update(model_revision=claim["revision"], transport=claim["ordinal"])
    doc.update((k, data[k]) for k in fields[3:])
    doc.update(restarted_at=stamp(restarted), checked_at=stamp(checked))
    receipt = frame(doc)
    witness = dict(receipt_sha256=sha256(receipt[:-1]).hexdigest(), command=command, replacement=replacement,
                   checked_at=stamp(checked), clocks_agree=True, retired=observed["retired"],
                   service_identity_verified=observed["service_identity_verified"], empty=observed["empty"],
                   utc_now=stamp(now))
    return receipt, frame(witness)
