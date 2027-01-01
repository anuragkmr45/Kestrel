"""K27. Bound a Windows and WSL2 resource sample. Never launch a model or qualify placement."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
from datetime import UTC, datetime
import json
import os
import re
import subprocess
import sys
from time import monotonic, sleep

from . import offline_checks as offline
from .bi_preflight import MIB
from .gpu_kit import require

# The observer uses an already verified local Python image, without mounts, devices or network.
GUEST = """
import os, sys, time
for index in range(int(sys.argv[1]) + 1):
    if index:
        time.sleep(1)
    with open('/proc/stat') as counters:
        cpu = [int(s) for s in counters.readline().split()[1:9]]
    with open('/proc/meminfo') as counters:
        mem = {k: int(n) * 1024 for k, n, unit in
               (s.split() for s in counters if s.startswith(('MemTotal:', 'MemFree:')))
               if unit == 'kB'}
    print(time.monotonic_ns() // 1000000, os.cpu_count(), sum(cpu), cpu[3],
          mem['MemTotal:'], mem['MemFree:'])
"""


def run(command, timeout):
    result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, check=True, timeout=timeout)
    require(len(result.stdout) <= 65536, "oversize_counters")
    return result.stdout.decode("ascii").strip()


def engine():
    offline.kit.require_local()
    line = run(["docker", "info", "--format", "{{.NCPU}} {{.MemTotal}} {{.KernelVersion}}"], 10)
    match = re.fullmatch(r"([0-9]+) ([0-9]+) [\w.-]+WSL2", line)
    require(match is not None, "local_wsl2_required")
    return tuple(map(int, match.groups()))


def guest(seconds):
    require(type(seconds) is int and 1 <= seconds <= 300, "invalid_duration")
    lines = run(["docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
                 "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
                 "--cpus=0.25", "--memory=64m", "--pids-limit=16", "--entrypoint=python",
                 offline.BASE, "-I", "-B", "-c", GUEST, str(seconds)], seconds + 15).splitlines()
    require(len(lines) == seconds + 1, "incomplete_guest_sample")
    return [tuple(map(int, line.split())) for line in lines]


class Memory(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                ("unused", ctypes.c_uint64 * 5)]


def host():
    kernel = ctypes.windll.kernel32
    memory = Memory()
    memory.length = ctypes.sizeof(memory)
    idle, system, user = (ctypes.c_uint64() for _ in range(3))
    require(kernel.GetSystemTimes(ctypes.byref(idle), ctypes.byref(system), ctypes.byref(user))
            and kernel.GlobalMemoryStatusEx(ctypes.byref(memory)), "windows_counters_unavailable")
    cpus = kernel.GetActiveProcessorCount(0xffff)
    require(1 <= cpus <= 64, "unsupported_processor_group")
    return (int(monotonic() * 1000), cpus, system.value + user.value, idle.value,
            memory.total, memory.available)


def device():
    raw = run(["nvidia-smi.exe", "--query-gpu=memory.total,memory.free,utilization.gpu",
               "--format=csv,noheader,nounits"], 4)
    require(re.fullmatch(r"[0-9]+, *[0-9]+, *[0-9]+", raw), "single_gpu_required")
    return tuple(map(int, raw.split(",")))


def capacity(rows):
    """Use interval deltas, round spare CPU and memory down and round guest use up."""
    require(len(rows) >= 2, "incomplete_sample")
    for rec in rows:
        require(len(rec) == 6 and all(type(v) is int and v >= 0 for v in rec), "invalid_counters")
        _, cpus, ticks, idle, total, free = rec
        require(cpus == rows[0][1] > 0 and total == rows[0][4] > 0
                and 0 <= free <= total and idle <= ticks, "inconsistent_counters")
    margin = cpus * 1000
    gap = 0
    for first, last in zip(rows, rows[1:]):
        elapsed = last[0] - first[0]
        ticks, idle = last[2] - first[2], last[3] - first[3]
        require(0 < elapsed <= 2500 and 0 <= idle <= ticks and ticks > 0, "invalid_interval")
        margin = min(margin, cpus * 1000 * idle // ticks)
        gap = max(gap, elapsed)
    lowest = min(row[5] for row in rows)
    return margin, lowest // MIB, (total - lowest + MIB - 1) // MIB, gap


def summarize(windows, linux, gpu, machine):
    host_spare, available, _, hgap = capacity(windows)
    guest_spare, _, used, ggap = capacity(linux)
    require((linux[0][1], linux[0][4]) == machine, "guest_changed")
    require(len(gpu) == len(windows), "missing_device_sample")
    for item in gpu:
        require(len(item) == 3 and all(type(n) is int for n in item)
                and item[0] == gpu[0][0] > 0 and 0 <= item[1] <= item[0]
                and 0 <= item[2] <= 100, "invalid_gpu_sample")
    return dict(host_samples=len(windows), guest_samples=len(linux), max_interval_ms=max(hgap, ggap),
                host_min_available_mib=available, guest_peak_used_mib=used,
                guest_cpus=machine[0], guest_memory_bytes=machine[1],
                cpu_min_available_millicores=min(host_spare, guest_spare),
                gpu_min_free_mib=min(row[1] for row in gpu), gpu_peak_busy_pct=max(row[2] for row in gpu),
                residency_verified=False, qualified=False, placement="hold")


def sample(seconds):
    require(os.name == "nt", "windows_required")
    require(type(seconds) is int and 1 <= seconds <= 300, "invalid_duration")
    initial = engine()
    start = datetime.now(UTC)
    windows, gpu = [host()], [device()]
    with ThreadPoolExecutor(max_workers=1) as pool:
        observer = pool.submit(guest, seconds)
        while True:
            sleep(1)
            # Include a final host observation after the guest counter process exits.
            finished = observer.done()
            windows.append(host())
            gpu.append(device())
            if finished:
                break
        linux = observer.result()
    require(engine() == initial, "guest_changed")
    result = summarize(windows, linux, gpu, initial)
    result.update(started_utc=start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  measured_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=10, help="1 to 300 seconds of guest counters")
    try:
        print(json.dumps(sample(parser.parse_args().seconds), sort_keys=True))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        code = str(error) if type(error) is ValueError and str(error).isidentifier() else "sample_unavailable"
        print(json.dumps(dict(qualified=False, placement="hold", failure=code)))
        sys.exit(2)
