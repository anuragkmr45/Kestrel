"""Small write-once operator observations. Nothing in these files confers trust or settles an attempt."""
from datetime import datetime, timedelta, timezone
import os
from time import monotonic
from uuid import UUID

from . import fixture, gpu_kit, offline_checks, runtime_worker, stage_model, trace
from .gpu_kit import require


def external_id(value):
    require(type(value) is str and runtime_worker.IDENTIFIER.fullmatch(value), "internal_id")
    return trace.correlation(str(UUID(hex=value)))


def record(folder, kind, internal, value):
    """The caller supplies a previously ACL-checked directory, never an HTTP field."""
    external_id(internal)
    require(kind in {"runtime", "span", "binding", "reserved", "dispatch",
                     "dreserve", "dplan", "dhealth", "danswer", "dsummary",
                     "cprobe", "chealth", "cadmit", "cdispatch", "cfirst", "cengine", "creject", "cfinish",
                     "cbegin", "cend"}, "unknown_record")
    target = offline_checks.store_root(folder) / (kind + "-" + internal + ".json")
    raw = fixture.encode(value)
    require(0 < len(raw) <= 2048 and fixture.encode(fixture.decode(raw, 2048)) == raw, "record_bound")
    with target.open("xb") as out:
        require(out.write(raw) == len(raw), "short_write")
        out.flush()
        os.fsync(out.fileno())
    gpu_kit.regular(target)
    require(target.stat().st_size == len(raw) and target.read_bytes() == raw, "private_write")
    return target


def pins():
    files = stage_model.expected_files()
    return dict(model_revision=stage_model.PIN["revision"], tokenizer_sha256=files["tokenizer.json"]["sha256"],
                template_blob=files["chat_template.jinja"]["git_blob"], engine=runtime_worker.VERSIONS["vllm"])


def envelope(kind, run, raw, now, *, series=False):
    """Validate the exact MAC-K21-007 public observation inside the protected channel.

    The caller must obtain run independently from the validated resident and read
    the ACL-checked local file for that run. Never log or persist this envelope.
    """
    require(type(series) is bool and (not series or kind == "runtime"), "runtime_scope")
    external = external_id(run)
    require(kind in ("runtime", "span") and type(raw) is bytes and 0 < len(raw) <= 2048, "record_bound")
    item = fixture.decode(raw, 2048)
    require(fixture.encode(item) == raw, "record_encoding")
    if kind == "runtime":
        stamp = item.get("expires_at")
        require(type(stamp) is str and item == dict(pins(), expires_at=stamp, run_id=external), "runtime_pins")
        end = datetime.fromisoformat(stamp)
        minimum, maximum = (420, 450) if series else (60, 300)
        require(end.utcoffset() == timedelta(0) and end.isoformat() == stamp
                and minimum < (end - now).total_seconds() <= maximum, "runtime_window")
    else:
        require(set(item) == {"correlation_id", "stage", "outcome", "duration_ms"}, "span_shape")
        event = trace.Span(**item)
        require(event.stage == "execute" and event.outcome == "ok" and event.duration_ms <= 15000
                and event.correlation_id != external, "span_mismatch")
    packet = fixture.encode({"run_id": external, kind: item})
    require(len(packet) <= 2048, "record_bound")
    return packet


def runtime(window, run):
    """Short-lived local comparison data for the operator's independent observation."""
    window.verify()
    until = min(window.settings.expires_at.astimezone(timezone.utc),
                datetime.now(timezone.utc) + timedelta(seconds=window.end - monotonic()))
    require(until > datetime.now(timezone.utc), "expiry")
    data = dict(pins(), expires_at=until.isoformat(), run_id=external_id(run))
    return record(window.folder, "runtime", run, data)


def span(folder, run, rows, expected):
    """Only the single matched four-field R03 span goes into the protected store."""
    matches = [r for r in rows if r["stage"] == "execute" and r["outcome"] == "ok"]
    require(len(matches) == 1 and matches[0]["correlation_id"] == trace.correlation(expected), "paired_trace")
    trace.Span(**matches[0])
    return record(folder, "span", run, matches[0])
