"""MAC-K21-003 private comparisons. No transport, grant, retry or state change.

Windows keeps a runtime record and a single execution span per resident run.
Use the independently confirmed run and local PostgreSQL reservation. Neither
the health body nor a supplied record can choose the trusted identity.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from src.kestrel.adapters.inference.analysis import BASELINE, Runtime
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.http.contract import decode
from src.kestrel.telemetry import span_line
from src.kestrel.worker.model import Reservation


def _uuid(value):
    return type(value) is UUID and value.version == 4


def observation(raw: bytes, *, trusted_run: UUID) -> Runtime:
    """Check the protected Windows record against a separately pinned resident."""
    try:
        if type(raw) is not bytes or not _uuid(trusted_run):
            raise ValueError
        record = decode(raw, 2048)
        if type(record) is not dict or record.pop("run_id") != str(trusted_run):
            raise ValueError
        stamp = record.pop("expires_at")
        end = datetime.fromisoformat(stamp)
        if (
            end.utcoffset() != timedelta(0)
            or end.isoformat() != stamp
            or end > datetime.now(UTC) + timedelta(seconds=900)
        ):
            raise ValueError
        runtime = Runtime(**record, expires_at=end, run_id=trusted_run)
        runtime.verify()
        return runtime
    except (KeyError, TypeError, ValueError, OverflowError, Unavailable):
        raise Unavailable("unqualified_runtime") from None


def _span(raw: bytes, turn: UUID, stage: str, limit: int) -> bool:
    event = decode(raw, 256)
    span_line(**event)
    return (
        event["correlation_id"] == str(turn)
        and event["stage"] == stage
        and event["outcome"] == "ok"
        and event["duration_ms"] <= limit
    )


def match_delivery(
    reservation: Reservation,
    *,
    attempts: list[tuple],
    worker: list[str],
    peer_run: UUID,
    execution: bytes,
) -> bool:
    """Compare two ordered local rows and three spans after settlement.

    Read only this turn's attempt_id, runtime_id, correlation_id, transport,
    call_kind and status ordered by transport, without filtering failures.
    A match establishes delivery only. Retirement, final authority, the denial
    and resource measurements still need independent review.
    """
    if (
        type(reservation) is not Reservation
        or type(attempts) is not list
        or len(attempts) != 2
        or type(worker) is not list
        or len(worker) != 2
        or type(execution) is not bytes
        or any(type(line) is not str or len(line) > 256 for line in worker)
        or any(type(row) is not tuple or len(row) != 6 or type(row[3]) is not int for row in attempts)
    ):
        return False
    turn = reservation.correlation
    probe = attempts[0][0]
    key = reservation.challenge
    expected = [
        (probe, peer_run, turn, 1, "health", "probe"),
        (key, peer_run, turn, 2, "analysis", "answered"),
    ]
    if (
        not all(_uuid(v) for v in (peer_run, turn, probe, key))
        or len({peer_run, turn, probe, key}) != 4
        or reservation.run_id != peer_run
        or reservation.model_revision != BASELINE[0]
        or type(reservation.transport) is not int
        or reservation.transport != 2
        or attempts != expected
    ):
        return False
    try:
        return (
            _span(worker[0].encode(), turn, "resolve", 3000)
            and _span(worker[1].encode(), turn, "execute", 15000)
            and _span(execution, turn, "execute", 15000)
        )
    except (TypeError, ValueError):
        return False
