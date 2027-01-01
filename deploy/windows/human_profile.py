"""Synthetic Mac follow-ups. Exact premeasured inputs only. No general chat or access activation."""
from hashlib import sha256
from time import monotonic

from . import fixture, human_meter, period_cases, proposal, qualification_case
from .gpu_kit import require

LIMIT = human_meter.TURNS
INPUT_SECONDS = 360


def controls():
    """Require all 60 ordered projection bytes and the corresponding 4B token observations."""
    wires = b"".join(fixture.encode(packet) + b"\n"
                     for _, packet in human_meter.positions(qualification_case.read()))
    rows = human_meter.checked_wires(wires)
    counts = human_meter.readings()["rows"]
    # Only fixed digests and measured lengths survive setup. No application prompt is logged.
    pairs = [(sha256(raw).digest(), row[-1]) for raw, row in zip(rows, counts, strict=True)]
    width = human_meter.VARIANTS
    return tuple(dict(pairs[i:i + width]) for i in range(0, len(pairs), width))


class Session:
    """One human testing grant. Mac owns the user, thread, permission and SQL checks."""
    def __init__(self, listener_end):
        self.allow = controls()
        require(len(self.allow) == LIMIT and all(len(row) == human_meter.VARIANTS for row in self.allow),
                "interactive_scope")
        self.cutoff = min(monotonic() + INPUT_SECONDS, listener_end - 60)
        self.accepted = 0

    def available(self):
        return self.accepted < LIMIT and monotonic() < self.cutoff

    def bind(self, payload, position):
        if not self.available() or position != self.accepted:
            raise fixture.Rejected("unavailable", 503)
        context = proposal.servable(payload)
        total = self.allow[position].get(sha256(fixture.encode(payload)).digest())
        if (not total or payload["max_tokens"] != 2048 or context["state"]["year"] != 2025 - position % 2
                or context["state"]["excluded"] != ["e8"]):
            raise fixture.Rejected("invalid_fields")
        return total

    def confirm(self, position, decision):
        # No target is supplied to the sampler. The original answer either passes or is withheld.
        if (position != self.accepted or decision["period"] != period_cases.calendar(2024 + position % 2)
                or decision["changes"] or decision["dimensions"]):
            raise fixture.Rejected("unavailable", 503)
        self.accepted += 1
