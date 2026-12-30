"""MAC-K24-010. Compare private observations, never grant access or settle a turn.

Only the independent operator may call this code. It must authenticate the
peer and receive the observations separately from the retirement document.
Neither an application reply nor a worker marker can replace a witness.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID

from checks.interruption import Probe
from checks.ordered import require, uuid4_text
from checks.paired_command import Bound
from checks.paired_model import observation
from checks.period import review_sampler
from src.kestrel.adapters.inference.analysis import Runtime
from src.kestrel.control.termination import Observation
from src.kestrel.http.contract import decode, encode

_COUNTS = {"admissions": 1, "active": 0, "queued": 0}
_FENCES = (
    "process_exited",
    "container_absent",
    "no_survivor",
    "device_idle",
    "route_disabled",
    "sender_fenced",
)
_TIMES = ("admitted_at", "withdrawn_at", "drained_at", "stopped_at", "idle_at")
_FINISHED = ("clocks_agree", "retired", "service_identity_verified", "empty")
_RUNTIME = ("run_id", "runtime", "sampler_sha256")
_SKEW = timedelta(seconds=2)


def frame(raw: bytes, fields: tuple[str, ...]) -> dict:
    require(type(raw) is bytes and 0 < len(raw) <= 2048)
    packet = decode(raw, 2048)
    require(type(packet) is dict and tuple(packet) == fields and encode(packet, 2048) == raw)
    return packet


def utc(value: str) -> datetime:
    require(type(value) is str and len(value) <= 32)
    timestamp = datetime.fromisoformat(value)
    require(timestamp.utcoffset() == timedelta(0) and timestamp.isoformat() == value)
    return timestamp


def _profile(raw: bytes) -> Runtime:
    info = frame(raw, _RUNTIME)
    require(uuid4_text(info["run_id"]))
    review_sampler(info["sampler_sha256"])
    return observation(encode(info["runtime"], 2048), trusted_run=UUID(info["run_id"]))


def capacity_runtime(raw: bytes, *, expires: datetime) -> Runtime:
    """Only for the separate K36 series. Retain the grant reserve after listener expiry."""
    runtime = _profile(raw)
    require(
        420 < (runtime.expires_at - datetime.now(UTC)).total_seconds() <= 450
        and runtime.expires_at + timedelta(seconds=40) < expires
    )
    return runtime


def resident(raw: bytes, *, expires: datetime, minimum: int = 60) -> Runtime:
    """The authenticated operator supplies the independently observed resident ID."""
    require(type(minimum) is int and minimum in (60, 240))
    runtime = _profile(raw)
    require(
        minimum < (runtime.expires_at - datetime.now(UTC)).total_seconds() <= 300
        and runtime.expires_at <= expires
    )
    return runtime


@dataclass(frozen=True, slots=True, repr=False)
class Withdrawn:
    bound: Bound
    marker: bytes
    replacement: Runtime
    timeline: tuple[datetime, ...]
    duration_ms: int

    def witness(
        self,
        probe: Probe,
        raw: bytes,
        separate: bytes,
        *,
        issuer: str,
        status_at: datetime,
    ) -> Observation:
        """Require a new authenticated clock check after the actual replacement probe."""
        require(type(raw) is bytes and 0 < len(raw) <= 2048)
        r = self.bound.reservation
        observed = frame(
            separate,
            ("receipt_sha256", "command", "replacement", "checked_at", *_FINISHED, "utc_now"),
        )
        checked = utc(observed["checked_at"])
        peer_now = utc(observed["utc_now"])
        now = datetime.now(UTC)
        require(
            type(issuer) is str
            and 0 < len(issuer.strip()) <= 128
            and type(probe) is Probe
            and probe.bound == self.bound
            and probe.runtime == self.replacement
            and observed["command"] == str(self.bound.command)
            and observed["replacement"] == str(self.replacement.run_id)
            and all(observed[k] is True for k in _FINISHED)
            and self.timeline[-1] <= probe.at <= status_at <= now
            and self.timeline[-1] <= checked <= peer_now
            and probe.at - _SKEW <= checked <= now
            and abs(peer_now - now) <= _SKEW
            and now - min(checked, probe.at) < timedelta(seconds=30)
            and observed["receipt_sha256"] == sha256(raw).hexdigest()
        )
        # Build the expected document from independent observations. Only the
        # one-use opaque proof is chosen by the receipt issuer.
        doc = frame(
            raw,
            (
                "challenge",
                "correlation",
                "original",
                "command",
                "replacement",
                "proof",
                "model_revision",
                "transport",
                *_COUNTS,
                *_FENCES,
                *_TIMES,
                "restarted_at",
                "checked_at",
            ),
        )
        require(
            uuid4_text(doc["proof"])
            and UUID(doc["proof"])
            not in (r.challenge, r.correlation, r.run_id, self.bound.command, self.replacement.run_id)
        )
        expected = {
            "challenge": str(r.challenge),
            "correlation": str(r.correlation),
            "original": str(r.run_id),
            "command": str(self.bound.command),
            "replacement": str(self.replacement.run_id),
            "proof": doc["proof"],
            "model_revision": r.model_revision,
            "transport": r.transport,
            **_COUNTS,
            **dict.fromkeys(_FENCES, True),
            **dict(zip((*_TIMES, "restarted_at"), (t.isoformat() for t in self.timeline), strict=True)),
            "checked_at": checked.isoformat(),
        }
        require(encode(expected, 2048) == raw)
        trust = Observation(
            issuer,
            bytes.fromhex(observed["receipt_sha256"]),
            r.challenge,
            r.correlation,
            r.run_id,
            self.bound.command,
            r.transport,
            self.replacement.run_id,
            self.replacement,
            probe.at,
            *(observed[key] for key in _FINISHED),
        )
        return probe.witness(self.marker, trust)


def withdrawal(
    bound: Bound,
    disposition: bytes,
    restart: bytes,
    *,
    expires: datetime,
    issued_at: datetime,
    sender_fenced: bool,
) -> Withdrawn:
    """Check the original before permitting the independent, probe-only replacement."""
    require(type(bound) is Bound and sender_fenced is True)
    data = frame(disposition, ("dispatch", "span", "command", *_COUNTS, *_FENCES, *_TIMES))
    marker = encode(data["dispatch"], 512)
    span = data["span"]
    r = bound.reservation
    require(
        bound.matches(marker)
        and r.transport == 2
        and data["command"] == str(bound.command)
        and type(span) is dict
        and set(span) == {"correlation_id", "stage", "outcome", "duration_ms"}
        and span["correlation_id"] == str(r.correlation)
        and span["stage"] == "execute"
        and span["outcome"] in ("unavailable", "cancelled")
        and type(span["duration_ms"]) is int
        and 0 <= span["duration_ms"] <= 15000
        and all(type(data[k]) is int and data[k] == n for k, n in _COUNTS.items())
        and all(data[k] is True for k in _FENCES)
    )
    info = frame(restart, (*_RUNTIME, "restarted_at"))
    started = utc(info.pop("restarted_at"))
    times = tuple(utc(data[k]) for k in _TIMES)
    replacement = resident(encode(info, 2048), expires=expires)
    require(
        issued_at <= times[0]
        and times == tuple(sorted(times))
        and times[-1] < started <= datetime.now(UTC)
        and replacement.run_id not in (r.challenge, r.correlation, r.run_id, bound.command)
    )
    return Withdrawn(bound, marker, replacement, times + (started,), span["duration_ms"])
