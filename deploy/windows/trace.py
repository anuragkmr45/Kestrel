"""Allowlisted R03 span projection. No exception messages or payload-shaped metadata."""
from collections import deque
from dataclasses import asdict, dataclass
import json
from threading import Lock
from uuid import UUID

STAGES = frozenset({"execute", "health"})
OUTCOMES = frozenset({"ok", "denied", "invalid", "timeout", "unavailable", "cancelled", "capacity"})
MAX_DURATION_MS = 120_000
HEADER = "X-Correlation-ID"


def correlation(value: str) -> str:
    if type(value) is not str or len(value) != 36:
        raise ValueError("correlation")
    try:
        key = UUID(value)
    except ValueError:
        raise ValueError("correlation") from None
    if value != str(key) or key.version != 4:
        raise ValueError("correlation")
    return value


@dataclass(frozen=True, slots=True)
class Span:
    correlation_id: str
    stage: str
    outcome: str
    duration_ms: int

    def __post_init__(self):
        correlation(self.correlation_id)
        if (type(self.stage) is not str or self.stage not in STAGES
                or type(self.outcome) is not str or self.outcome not in OUTCOMES):
            raise ValueError("label")
        if type(self.duration_ms) is not int or not 0 <= self.duration_ms <= MAX_DURATION_MS:
            raise ValueError("duration")


class Collector:
    """Fixed-size local exporter. Opaque IDs belong in restricted spans only."""

    def __init__(self, capacity=256):
        if type(capacity) is not int or not 1 <= capacity <= 4096:
            raise ValueError("capacity")
        self._rows = deque(maxlen=capacity)
        self._lock = Lock()
        self.evicted = 0

    def emit(self, row: Span) -> None:
        if type(row) is not Span:
            raise ValueError("span")
        with self._lock:
            self.evicted += len(self._rows) == self._rows.maxlen
            self._rows.append(row)

    def export(self) -> list[dict]:
        with self._lock:
            return [asdict(row) for row in self._rows]

    def encode(self) -> bytes:
        return json.dumps(self.export(), separators=(",", ":"), allow_nan=False).encode()
