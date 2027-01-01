"""K36. Local resource gates, cgroup v2 snapshots and post-wave PG17 counters."""

import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from time import monotonic_ns

from scripts.validation.compose_core import require
from scripts.validation.compose_drafts import sql
from scripts.validation.project import ROOT, docker

ROLES = ("api", "worker", "web", "mock", "control", "warehouse")

# Bounded Linux accounting. Do not copy container environments or process lists.
CGROUP = """
cd /sys/fs/cgroup
cat memory.current memory.peak memory.max
awk '$1=="usage_usec" {print $2}' cpu.stat
awk '$1=="oom_kill" {print $2}' memory.events
cat memory.swap.current pids.current
"""


def local(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, text=True, timeout=8).strip()


def host():
    pressure = re.search(r"(\d+)%", local("memory_pressure", "-Q"))
    swap = re.search(r"used =\s*([0-9.]+)M", local("/usr/sbin/sysctl", "-n", "vm.swapusage"))
    require(pressure and swap, "host counters")
    return {
        "free_percent": int(pressure[1]),
        "swap_mib": round(float(swap[1])),
        "free_disk_mib": shutil.disk_usage(ROOT).free // 1024**2,
    }


def safe(current, baseline):
    require(
        current["free_percent"] >= 18
        and current["free_disk_mib"] >= 20480
        and current["swap_mib"] - baseline["swap_mib"] <= 128,
        "host reserve",
    )


def containers(run, *, paired=False):
    roles = set(ROLES) - ({"mock"} if paired else set())
    refs = run("ps", "-q", "--status", "running").stdout.decode().splitlines()
    require(len(refs) == len(roles), "running service count")
    fmt = '{{index .Config.Labels "com.docker.compose.service"}} {{.Id}} {{.State.StartedAt}} {{.RestartCount}} {{.State.Health.Status}} {{.State.OOMKilled}}'
    info = docker("inspect", "--format", fmt, *refs).stdout.decode().splitlines()
    result = {}
    for row in info:
        name, ref, started, *flags = row.split()
        require(
            flags == ["0", "healthy", "false"] and re.fullmatch("[a-f0-9]{64}", ref), "healthy service"
        )
        result[name] = (ref, started)
    require(set(result) == roles, "deployment identities")
    return result


def sample(ref):
    result = docker("exec", ref, "/bin/sh", "-ec", CGROUP, timeout=6)
    current, peak, limit, time, oom, swap, pids = map(int, result.stdout.split())
    require(
        0 < current <= peak <= limit and oom == 0 and swap <= 128 * 1024**2 and pids > 0,
        "bounded cgroup",
    )
    return {
        "at_ns": monotonic_ns(),
        "memory": current,
        "peak": peak,
        "limit": limit,
        "cpu_us": time,
        "swap": swap,
        "pids": pids,
    }


def snapshot(services):
    with ThreadPoolExecutor(max_workers=3) as executor:
        return dict(zip(services, executor.map(sample, (p[0] for p in services.values())), strict=True))


def usage(before, after, *, paired=False):
    roles = tuple(name for name in ROLES if name != "mock" or not paired)
    require(before.keys() == after.keys() == set(roles), "measured service set")
    result = {}
    for name in roles:
        left = before[name]
        right = after[name]
        elapsed = (right["at_ns"] - left["at_ns"]) // 1000
        cpu = right["cpu_us"] - left["cpu_us"]
        require(elapsed > 0 and cpu >= 0 and left["limit"] == right["limit"], "cgroup continuity")
        result[name] = {
            "cpu_us": cpu,
            "interval_us": elapsed,
            "cpu_millicores": 1000 * cpu // elapsed,
            "peak_bytes": right["peak"],
            "maximum_bytes": right["limit"],
            "swap_bytes": right["swap"],
            "end_bytes": right["memory"],
        }
    return result


def pg(run):
    raw = sql(
        run,
        "warehouse",
        """SELECT jsonb_build_object(
      'temp_files',temp_files,'temp_bytes',temp_bytes,'reads',blks_read,'hits',blks_hit,
      'commits',xact_commit,'rollbacks',xact_rollback,
      'deadlocks',deadlocks,'connections',sessions,
      'pools',(SELECT count(*) FROM pg_roles WHERE rolname IN ('k_executor','k_results')
              AND rolcanlogin AND rolconnlimit=1),
      'usage',(SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()
              AND usename IN ('k_executor','k_results')))
      FROM pg_stat_database WHERE datname=current_database()""",
    )
    require(len(raw) < 1024, "database statistics")
    stats = json.loads(raw)
    require(stats.pop("pools") == 2 and stats.pop("usage") <= 2, "two restricted warehouse slots")
    return stats


def pg_delta(start, end):
    result = {name: end[name] - val for name, val in start.items()}
    require(all(n >= 0 for n in result.values()), "uninterrupted database counters")
    return result
