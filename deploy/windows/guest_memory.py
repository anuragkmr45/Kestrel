"""Private Linux worker pressure measurements. Never expose paths or counters on the model API."""
import asyncio
from pathlib import Path

MIB = 2**20
LIMIT = 12 * 1024
GUEST_FLOOR = 1024
WORKING_RESERVE = 768
FIELDS = {"samples", "limit_mib", "peak_working_mib", "peak_charged_mib", "min_available_mib"}


def require(ok):
    if not ok:
        raise ValueError("guest_memory")


def counter(path):
    data = path.read_bytes().strip()
    require(0 < len(data) <= 20 and data.isdigit())
    return int(data)


def fields(path, keys, *, kb=False):
    result = {}
    for line in path.read_bytes().splitlines():
        parts = line.split()
        if not parts or parts[0] not in keys:
            continue
        require(parts[0] not in result and len(parts) == (3 if kb else 2)
                and (not kb or parts[2] == b"kB") and parts[1].isdigit() and len(parts[1]) <= 20)
        result[parts[0]] = int(parts[1]) * (1024 if kb else 1)
    require(result.keys() == keys)
    return result


def read(root=Path("/sys/fs/cgroup"), meminfo=Path("/proc/meminfo")):
    """Require a private cgroup v2 at the actual Compose limit, with swap disabled."""
    require(counter(root / "memory.max") == LIMIT * MIB
            and counter(root / "memory.swap.max") == counter(root / "memory.swap.current") == 0)
    require(not any(fields(root / "memory.events", {b"oom", b"oom_kill"}).values()))
    mem = fields(meminfo, {b"MemTotal:", b"MemAvailable:"}, kb=True)
    total, available = mem[b"MemTotal:"], mem[b"MemAvailable:"]
    require(14 * 1024 * MIB <= total and available <= total)
    inactive = fields(root / "memory.stat", {b"inactive_file"})[b"inactive_file"]
    charge = counter(root / "memory.current")
    require(0 < charge <= LIMIT * MIB)
    # Readings are not atomic. Never subtract stale cache larger than the entire charge.
    working = charge - inactive if inactive < charge else charge
    return (available // MIB, (charge + MIB - 1) // MIB, (working + MIB - 1) // MIB)


def checked(row, previous=None):
    """Validate bounded monotonically accumulated summaries on both sides of the private pipe."""
    require(type(row) is dict and row.keys() == FIELDS
            and all(type(n) is int and 0 < n <= 2**31 for n in row.values())
            and row["limit_mib"] == LIMIT and GUEST_FLOOR <= row["min_available_mib"]
            and row["peak_working_mib"] <= row["peak_charged_mib"] <= LIMIT
            and row["peak_working_mib"] <= LIMIT - WORKING_RESERVE)
    if previous is not None:
        require(row["samples"] > previous["samples"]
                and row["min_available_mib"] <= previous["min_available_mib"]
                and row["peak_working_mib"] >= previous["peak_working_mib"]
                and row["peak_charged_mib"] >= previous["peak_charged_mib"])
    return row.copy()


class Budget:
    def __init__(self):
        self.last = None
        self.failed = False

    def sample(self):
        require(not self.failed)
        self.failed = True
        available, charge, working = read()
        require(0 < working <= charge and (self.last is not None or available >= 6144))
        before = self.last or {}
        self.last = checked(dict(samples=before.get("samples", 0) + 1, limit_mib=LIMIT,
                                 peak_charged_mib=max(charge, before.get("peak_charged_mib", 0)),
                                 peak_working_mib=max(working, before.get("peak_working_mib", 0)),
                                 min_available_mib=min(available, before.get("min_available_mib", available))))
        self.failed = False
        return self.last.copy()

    async def poll(self):
        while True:
            await asyncio.sleep(0.5)
            self.sample()

    async def supervise(self, serve):
        """Loss of measurements or pressure cancels the pipe loop and its current generation."""
        async with asyncio.TaskGroup() as tasks:
            observer = tasks.create_task(self.poll())
            try:
                return await serve()
            finally:
                observer.cancel()
