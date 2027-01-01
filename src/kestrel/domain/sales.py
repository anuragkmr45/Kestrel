"""R01. This distribution can serve only the owner-approved synthetic pilot."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import ClassVar


@dataclass(frozen=True, slots=True)
class SyntheticSales:
    snapshot_hours: int = 336
    result_hours: int = 168
    metric: ClassVar[str] = "net_revenue@5"

    def __post_init__(self) -> None:
        for hours, ceiling in ((self.snapshot_hours, 336), (self.result_hours, 168)):
            if type(hours) is not int or not 0 < hours <= ceiling:
                raise ValueError("Invalid synthetic retention")

    @staticmethod
    def require_scope(*, dataset: str, environment: str, metric: str) -> None:
        if (dataset != "synthetic_only" or metric != SyntheticSales.metric or
                environment not in ("development", "synthetic_pilot")):
            raise PermissionError("Outside R01")

    def result_expiry(self, *, now: datetime, captured_at: datetime,
                      source_expiry: datetime) -> datetime:
        if any(t.utcoffset() is None for t in (now, captured_at, source_expiry)):
            raise ValueError("Offset required")
        now, captured_at, source_expiry = (
            t.astimezone(timezone.utc) for t in (now, captured_at, source_expiry)
        )
        end = min(source_expiry, captured_at + timedelta(hours=self.snapshot_hours),
                  now + timedelta(hours=self.result_hours))
        if not captured_at <= now < end:
            raise PermissionError("Source unavailable")
        return end
