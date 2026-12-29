"""R03 verification uses only three redacted fixture events, never peer source."""

import asyncio
import sys

from checks.trace_case import FIXTURE, replay
from src.kestrel.http.contract import ROOT, decode
from src.kestrel.telemetry import span_line


def compare(lines: list[str]):
    if len(lines) != 3:
        raise ValueError("three spans required")
    for stage, line in zip(("accepted", "resolve", "execute"), lines, strict=True):
        event = decode(line.encode(), cap=256)
        span_line(**event)
        if (
            event["correlation_id"] != str(FIXTURE)
            or event["stage"] != stage
            or event["outcome"] != "ok"
            or event["duration_ms"] > 120000
        ):
            raise ValueError("different fixture")
    return True


if __name__ == "__main__":
    gpu = sys.stdin.buffer.read(257)
    if len(gpu) > 256:
        raise ValueError("expected a single redacted event")
    line = gpu.decode().strip()
    saved = (ROOT / "parallel/mac/handoffs/R03.md").read_text().split("```jsonl\n")[1].split("```")[0]
    compare([*saved.splitlines(), line])
    compare([*asyncio.run(replay()), line])
    print("PASS R03 saved and fresh Mac API/worker vs reviewed Windows stub event")
