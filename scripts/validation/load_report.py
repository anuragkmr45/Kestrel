"""R14. Reproduce sealed K36 stages, including a controlled paired stop."""

import argparse
import hashlib
import json
import re

from apps.qa_load import STAGES
from scripts.portable.images import private
from scripts.portable.sealed import exact_entries, reader
from scripts.validation.compose_core import require
from scripts.validation.host_cpu import PROFILE, cpu_stage
from scripts.validation.load_browser import CASES
from scripts.validation.load_resources import ROLES, safe
from scripts.validation.load_score import (
    API,
    CLOCKS,
    KINDS,
    MOCK,
    PAIRED,
    WORKER,
    integer,
    summary,
    within_wave,
)
from scripts.validation.project import ROOT
from src.kestrel.http.contract import decode

CAP = 131073
REFS = ("submission_ref", "admitted_ref", "correlation_ref", "receipt_ref", "result_ref")
CHECKS = ("acknowledged", "admitted", "dispatched", "witness", "settled", "verified")
TIMES = (*CLOCKS, "service_ms", "queue_ms", "warehouse_ms")
COUNTERS = ("issued", "http", "streams", "transports", "answered", "position")


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def verify_position(case, row, position, seen, *, wall_ms, paired=False):
    simulation = case == "simulation"
    keys = {*REFS, *TIMES, *CHECKS, *COUNTERS, "status", "failed_at", "stages_ms"}
    if simulation:
        keys.add("generation_ms")
        require(integer(row.get("generation_ms")), "generation observation")
    require(
        keys == row.keys()
        and row["status"] == "succeeded"
        and row["failed_at"] is None
        and all(row[k] is True for k in CHECKS)
        and all(integer(row[k]) for k in TIMES + COUNTERS)
        and row["issued"] == 1
        and row["http"] == 202
        and row["streams"] <= 1
        and row["position"] == position
        and row["answered"] == int(simulation)
        and row["transports"] == (2 if simulation else 0),
        "successful position",
    )
    stages = row["stages_ms"]
    calls = PAIRED if paired else MOCK
    require(
        stages.keys() == API | WORKER | (calls if simulation else set())
        and all(integer(value) for value in stages.values())
        and row["warehouse_ms"] == stages["warehouse.execute"]
        and within_wave(row, wall_ms),
        "trace clocks",
    )
    for key in REFS:
        value = row[key]
        require(
            isinstance(value, str) and re.fullmatch("[a-f0-9]{32}", value) and value not in seen,
            "reused or missing reference",
        )
        seen.add(value)


def read_series(
    folder, expected=None, *, require_host=False, cpu_rows=None, paired=False, stages=STAGES
):
    """Accept a shorter paired series only at its first independently recomputed breach."""
    private(folder)
    require(
        type(stages) is tuple
        and all(type(n) is int for n in stages)
        and stages
        and stages == STAGES[: len(stages)]
        and (paired is True or stages == STAGES),
        "stage order",
    )
    files = ("series.json", *(f"u{n}-{c}.json" for n in stages for c in (*CASES, "summary")))
    require(exact_entries(folder, files), "complete staged workload")
    digest = hashlib.sha256()

    def read(name):
        with reader(folder / name, CAP) as stream:
            raw = stream.read(CAP + 1)
        doc = decode(raw, CAP)
        require(raw == canonical(doc) + b"\n", "canonical observation")
        digest.update(name.encode() + b"\0" + hashlib.sha256(raw).digest())
        return doc

    setup = read("series.json")
    require(setup["cases"] == list(CASES) and setup["users"] == list(STAGES), "series ordering")
    route = "paired-qa" if paired else "cpu-mock"
    require(type(paired) is bool and setup.get("route", "cpu-mock") == route, "release route")
    measured = setup.get("cpu_profile") == PROFILE
    require(measured or not paired, "paired host coverage")
    require(measured or ("cpu_profile" not in setup and not require_host), "CPU measurement profile")
    if paired:
        require(
            measured
            and set(setup) == {"cases", "users", "baseline", "cpu_profile", "route"}
            and all(type(n) is int for n in setup["users"]),
            "paired measurement profile",
        )
    base = setup["baseline"]
    safe(base, base)
    output, seen, recorded = [], set(), []
    for users in stages:
        waves, peaks, spills = [], {}, 0
        for case in CASES:
            wave = read(f"u{users}-{case}.json")
            require(("host_cpu" in wave) == measured, "CPU series completeness")
            require(
                wave["case"] == case
                and wave["class"] == KINDS[case]
                and len(wave["positions"]) == users
                and set(wave["services"]) == (set(ROLES) - ({"mock"} if paired else set()))
                and integer(wave["wall_ms"]),
                "wave coverage",
            )
            safe(wave["host"], base)
            for role, service in wave["services"].items():
                peak = service["peak_bytes"]
                require(
                    all(integer(n, 2**63 - 1) for n in service.values())
                    and 0 < service["end_bytes"] <= peak <= service["maximum_bytes"]
                    and service["swap_bytes"] <= 128 * 1024**2
                    and peak >= peaks.get(role, 0),
                    "resource history",
                )
                peaks[role] = peak
            require(integer(wave["warehouse"]["temp_bytes"], 2**63 - 1), "spill observation")
            spills += wave["warehouse"]["temp_bytes"]
            for position, value in enumerate(wave["positions"], 1):
                verify_position(case, value, position, seen, wall_ms=wave["wall_ms"], paired=paired)
            waves.append(wave)
        result = read(f"u{users}-summary.json")
        safe(result["host_after"], base)
        n = len(CASES) * users
        stats = summary(users, waves)
        cpu = cpu_stage(waves) if measured else None
        require(
            canonical(result)
            == canonical(
                {
                    "users": users,
                    "route": route,
                    "intact": True,
                    "host_after": result["host_after"],
                    **({"host_cpu": cpu} if measured else {}),
                    "counts": [n] * 6 + [users * 2, 0] + [n] * 3,
                    "classes": stats,
                    "accepted": all(s["decision"] == "below" for s in stats.values()),
                }
            ),
            "summary mismatch",
        )
        if paired:
            decisions = {s["decision"] for s in stats.values()}
            require(decisions <= {"below", "breach"}, "incomplete paired evidence")
            if "breach" in decisions:
                require(users == stages[-1], "growth after breach")
            elif users == stages[-1]:
                require(stages == STAGES, "unexplained stop")
        output.append((users, stats, sum(peaks.values()), spills))
        if measured:
            recorded.append((users, cpu))
    pin = digest.hexdigest()
    require(expected is None or pin == expected, "trace digest mismatch")
    if cpu_rows is not None:
        cpu_rows.extend(recorded)
    return pin, output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--expected-sha256")
    parser.add_argument("--require-host", action="store_true")
    args = parser.parse_args()
    require(re.fullmatch(r"cpu-load-[a-z0-9_]{8}", args.run), "local run name")
    try:
        cpu_rows = []
        pin, rows = read_series(
            ROOT / ".private" / args.run,
            args.expected_sha256,
            require_host=args.require_host,
            cpu_rows=cpu_rows,
        )
    except (ValueError, OSError, RuntimeError, AttributeError, KeyError, TypeError):
        raise SystemExit("Held. Incomplete or inconsistent CPU series.") from None
    print("Reviewed" if args.expected_sha256 else "Candidate", "CPU-only SHA-256", pin)
    if cpu_rows:
        print("users complete_intervals host_busy_percent host_interval_peak_percent")
        for users, cpu in cpu_rows:
            print(users, cpu["intervals"], cpu["busy_bp"] / 100, cpu["peak_bp"] / 100)
    else:
        print("Legacy series without whole-host CPU measurements")
    print(
        "users class verified decision queue_p95_ms service_p95_ms complete_p95_ms peak_sum_bytes temp_bytes"
    )
    for users, stats, peak, spills in rows:
        for name, item in stats.items():
            values = [item["timings"][k + "_ms"]["p95_ms"] for k in ("queue", "service", "complete")]
            print(users, name, item["verified"], item["decision"], *values, peak, spills)
    if any(item["decision"] != "below" for _, stats, *_ in rows for item in stats.values()):
        raise SystemExit("Recorded class target breach")


if __name__ == "__main__":
    main()
