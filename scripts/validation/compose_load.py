"""Run a local Chrome workload on isolated synthetic services. No production or GPU claims."""

import argparse
import asyncio
import json
import os
import stat
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from apps.qa_load import STAGES
from scripts.portable.sealed import private_writer, seal
from scripts.validation.compose_core import require
from scripts.validation.host_cpu import PROFILE, clean, cpu_stage, cpu_wave
from scripts.validation.load_browser import CASES, browser, observations
from scripts.validation.load_fixture import stage
from scripts.validation.load_ledger import ledger, totals
from scripts.validation.load_resources import containers, host, pg, pg_delta, safe, snapshot, usage
from scripts.validation.load_score import Audit, summary
from scripts.validation.project import ROOT


def evidence_path():
    parent = ROOT / ".private"
    info = parent.lstat()
    require(
        parent.resolve() == parent
        and stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o022,
        "private output",
    )
    return Path(tempfile.mkdtemp(prefix="cpu-load-", dir=parent))


def write(folder, name, record):
    data = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    require(len(data) <= 131072, "trace cap")
    with private_writer(folder / name) as handle:
        handle.write(data + b"\n")
        seal(handle)


def observers(run, rows, matched):
    # On an unacknowledged admission look up the original server correlation.
    keys = [{"correlation": matched.get(row["ordinal"], row).get("correlation")} for row in rows]
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(lambda service: observations(run, service, keys), ("api", "worker"))
    return a, b


async def exercise(trial, users, baseline, waves, folder):
    run = trial.compose
    refs = containers(run)
    audit = Audit(users)
    require(totals(run) == (0,) * 11, "empty workload")
    async with browser(trial, users) as ui:
        for case in CASES:
            await ui.prepare(case)
            safe(host(), baseline)
            stats = pg(run)
            left = snapshot(refs)
            rows, elapsed, cpu = await ui.submit()
            wave = audit.offered(case, rows, elapsed)
            wave["host_cpu"] = clean(cpu)
            waves.append(wave)
            try:
                wave["services"] = usage(left, snapshot(refs))
                wave["host"] = host()
                safe(wave["host"], baseline)
                records = ledger(run, rows)
                matches = audit.attach(wave, rows, records)
                api, worker = observers(run, rows, matches)
                wave["warehouse"] = pg_delta(stats, pg(run))
                require(containers(run) == refs, "uninterrupted services")
                audit.verify_wave(wave, rows, matches, api, worker)
                cpu_wave(wave["host_cpu"], elapsed)
                print("OBS users", users, case, "verified", len(rows), "batch ms", elapsed, flush=True)
            finally:
                write(folder, f"u{users}-{case}.json", wave)
    return refs


def measure(users, folder, baseline):
    waves = []
    result = {"users": users, "route": "cpu-mock", "intact": False}
    try:
        safe(host(), baseline)
        with stage(users) as trial:
            refs = asyncio.run(exercise(trial, users, baseline, waves, folder))
            n = users * len(CASES)
            actual = totals(trial.compose)
            require(actual == (n,) * 6 + (2 * users, 0) + (n,) * 3, "exact effect counts")
            require(containers(trial.compose) == refs, "post sign-out health")
            result["counts"] = actual
        result["host_after"] = host()
        safe(result["host_after"], baseline)
        result["host_cpu"] = cpu_stage(waves)
        print("OBS host CPU", users, result["host_cpu"], flush=True)
        result["intact"] = True
    finally:
        result["classes"] = summary(users, waves, healthy=result["intact"])
        result["accepted"] = all(v["decision"] == "below" for v in result["classes"].values())
        write(folder, f"u{users}-summary.json", result)
        for kind, item in result["classes"].items():
            observed = item["timings"].get("complete_ms", {}).get("p95_ms")
            print(
                "OBS",
                users,
                kind,
                item["decision"],
                "p95 ms",
                observed,
                "verified",
                item["verified"],
                "omitted",
                item["omitted"],
                "errors",
                item["errors"],
                flush=True,
            )
    require(result["accepted"], "development latency target")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users", nargs="+", type=int, choices=STAGES, required=True)
    counts = parser.parse_args().users
    require(counts == sorted(set(counts)), "strict staging")
    baseline = host()
    safe(baseline, baseline)
    folder = evidence_path()
    write(
        folder,
        "series.json",
        {"users": counts, "baseline": baseline, "cases": CASES, "cpu_profile": PROFILE},
    )
    print("OBS private series", folder.name, flush=True)
    for count in counts:
        measure(count, folder, baseline)
    print("PASS CPU Chrome staged workload, scoped receipts, complete timings. Live capacity untested.")


if __name__ == "__main__":
    main()
