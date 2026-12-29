"""R14. Count only pairs of Mac CPU reads contained within the same Chrome wave."""

from scripts.validation.compose_core import require
from scripts.validation.load_score import integer

PROFILE = "mac_cpu_v1"


def clean(raw):
    """Allow only numeric relative counter readings into the private case report."""
    if not (
        type(raw) is dict
        and raw.keys() == {"span_us", "count", "points", "missing"}
        and type(raw["missing"]) is bool
        and integer(raw["span_us"], 150_000_000)
        and integer(raw["count"], 1024)
        and type(raw["points"]) is list
        and len(raw["points"]) <= 480
        and all(
            type(p) is list and len(p) == 4 and all(integer(n, 150_000_000) for n in p)
            for p in raw["points"]
        )
    ):
        return None
    return raw


def cpu_wave(raw, wall_ms):
    require(clean(raw) is not None and not raw["missing"], "missing CPU observations")
    span, count, points = raw["span_us"], raw["count"], raw["points"]
    require(
        integer(wall_ms)
        and wall_ms == (span + 500) // 1000
        and count >= 1
        and len(points) >= 2
        and points[0][2:] == [0, 0],
        "complete CPU readings",
    )
    require(
        points[0][0] <= 50_000 and span - points[-1][1] <= 50_000,
        "CPU coverage",
    )
    peak = 0
    previous = None
    for start, end, busy, total in points:
        require(
            start <= end <= span and end - start <= 50_000,
            "bounded CPU observation",
        )
        if previous is not None:
            elapsed = start - previous[1]
            used, ticks = busy - previous[2], total - previous[3]
            # Darwin reports per-core cumulative milliseconds in whole ticks.
            # Require a progressing counter and a plausible aggregate duration.
            require(
                0 < elapsed <= 750_000
                and 0 <= used <= ticks
                and ticks > 0
                and elapsed - 50_000 <= ticks * 1000 / count <= end - previous[0] + 50_000,
                "fresh in-wave CPU interval",
            )
            peak = max(peak, 10_000 * used // ticks)
        previous = start, end, busy, total
    return {
        "intervals": len(points) - 1,
        "logical_cpus": count,
        "busy_ms": points[-1][2],
        "total_ms": points[-1][3],
        "peak_bp": peak,
    }


def cpu_stage(waves):
    """Weight by observed ticks. Never pair a previous wave's end with the next start."""
    rows = [cpu_wave(wave.get("host_cpu"), wave["wall_ms"]) for wave in waves]
    require(len({r["logical_cpus"] for r in rows}) == 1, "consistent host observations")
    return {
        "intervals": sum(r["intervals"] for r in rows),
        "busy_bp": 10_000 * sum(r["busy_ms"] for r in rows) // sum(r["total_ms"] for r in rows),
        "peak_bp": max(r["peak_bp"] for r in rows),
    }
