"""Local Kestrel service counters. Only bounded scalar observations, never prompts, IDs or grants."""
import asyncio
from contextlib import asynccontextmanager
from math import ceil, isfinite
import os
import subprocess
from time import monotonic_ns, sleep

from . import bi_sample, processor_time, runtime_log, runtime_worker
from .gpu_kit import require

MIB = 2**20
SAMPLE_DEADLINE = 5
TICKS_PER_MS = 10_000  # GetSystemTimes reports 100 ns across all active CPUs.
COUNTER_SLACK_MS = 50
VRAM_FLOOR_MIB = 2048
RAM_FLOOR = 3 * 1024 * MIB


def counter_delta(before, after):
    """Compare kernel counter time to elapsed host time over exactly the same interval."""
    ms, cpus, ticks, counter, total, free = processor_time.fields(after)
    busy = isinstance(after, processor_time.Busy)
    require(isinstance(before, processor_time.Busy) == busy, "invalid_sample_delta")
    dt, di = ticks - before[2], counter - processor_time.fields(before)[3]
    if busy:
        require(after.privileged >= before.privileged and after.user >= before.user, "invalid_sample_delta")
        di = dt - di
    elapsed = ms - before[0]
    require(all(type(x) is int and x >= 0 for x in after)
            and cpus == before[1] and total == before[-2] and free <= total
            and elapsed > 0 and dt > 0 and 0 <= di <= dt, "invalid_sample_delta")
    scale = cpus * TICKS_PER_MS
    return dt, di, elapsed, abs(dt - elapsed * scale) <= COUNTER_SLACK_MS * scale


def quantiles(data):
    """Nearest rank. Require at least one expected observation in each upper tail."""
    items = sorted(data)
    size = len(items)
    require(size <= 4096 and all(type(v) in (float, int) and isfinite(v) and v >= 0 for v in items),
            "invalid_observation")
    result = {"n": size}
    if size:
        result.update(min=round(items[0], 3), max=round(items[-1], 3))
    for p, floor in ((50, 2), (95, 20), (99, 100)):
        if size >= floor:
            result["p" + str(p)] = round(items[ceil(p * size / 100) - 1], 3)
    return result


def incidents(gate):
    """Local counters. Refused requests never enter the queue or acquire service time."""
    return dict(overflows=gate.overflows, timeouts=gate.timeouts, cancelled=gate.cancelled,
                queue_alert=bool(gate.overflows or gate.timeouts or round(gate.peak_queue_ms, 3) >= 1000),
                timing_drops=gate.timing_drops,
                failed_wait_ms=quantiles(wait for wait, _ in gate.failure_times),
                failed_service_ms=quantiles(elapsed for _, elapsed in gate.failure_times if elapsed is not None))


def engine(rows):
    """Use server timestamps for token throughput, client-side time to the first worker token."""
    rows = list(rows)
    require(len(rows) <= 4096, "too_many_observations")
    for row in rows:
        require(type(row.get("valid")) is bool, "invalid_outcome")
        runtime_worker.stats_valid({k: v for k, v in row.items() if k != "valid"})
    result = {"observed": len(rows), "validated": sum(row["valid"] for row in rows)}
    for name in ("first", "total", "prefill", "decode", "engine_queue"):
        ns = name + "_ns"
        result[name + "_ms"] = quantiles(r[ns] / 1e6 for r in rows if r[ns] is not None)
    result["input_tokens"] = quantiles(r["input_tokens"] for r in rows)
    result["output_tokens"] = quantiles(r["output_tokens"] for r in rows)
    result["prefill_tokens_per_second"] = quantiles(
        r["input_tokens"] * 1e9 / r["prefill_ns"] for r in rows if r["prefill_ns"])
    result["decode_tokens_per_second"] = quantiles(
        (r["output_tokens"] - 1) * 1e9 / r["decode_ns"] for r in rows
        if r["decode_ns"] and r["output_tokens"] >= 2)
    return result


class ResourcePeaks:
    """Whole Windows workstation observations. The sampler cannot assign peaks to a single process."""
    def __init__(self):
        self.previous = None
        self.last_ns = 0
        self.max_gap_ns = self.peak_vram = self.peak_gpu = self.peak_ram = 0
        self.max_cpu_pct = 0.0
        self.interior_cpu_pct = None
        self.interior_busy = self.interior_ticks = self.interior_ms = 0
        self.samples = 0
        self.fault = False
        self.pressure = False
        self.hold_reason = None
        self.total_vram = None
        self.last_device = None
        self.window = None
        self.window_start = None
        self.crossing = 0

    def _baseline(self, parent):
        """Carry the CPU delta origin only. Never assign a preceding stage's peaks to this one."""
        require(self.samples <= 1, "late_sample_boundary")
        self.previous = parent.previous
        self.last_ns = parent.last_ns
        self.total_vram = parent.total_vram
        self.last_device = parent.last_device
        self.samples = 1

    def add(self, host, device, now, *, began=None):
        _, cpus, ticks, counter, total, free = processor_time.fields(host)
        vram, spare, busy = device
        require(all(type(n) is int and n >= 0 for n in (*host, *device, now)), "invalid_resource")
        require(0 < cpus <= 64 and ticks >= counter and total >= free and vram >= spare
                and total > 0 and vram > 0 and busy <= 100, "invalid_resource")
        if self.previous:
            dt, di, ms, aligned = counter_delta(self.previous, host)
            require(vram == self.total_vram and now > self.last_ns and aligned, "invalid_sample_delta")
            cpu = 100 * (dt - di) / dt
            self.max_cpu_pct = max(self.max_cpu_pct, cpu)
            # A CPU rate needs two counter samples. The first delta after a
            # stage boundary may contain work belonging to the prior stage.
            if self.window_start is not None and self.samples >= 2:
                self.interior_cpu_pct = max(self.interior_cpu_pct or 0., cpu)
                self.interior_busy += dt - di
                self.interior_ticks += dt
                self.interior_ms += ms
            self.max_gap_ns = max(self.max_gap_ns, now - self.last_ns)
            self.fault |= self.max_gap_ns > SAMPLE_DEADLINE * 10**9
        else:
            self.total_vram = vram
        self.last_ns = now
        self.previous = host
        self.last_device = device
        self.peak_vram = max(self.peak_vram, vram - spare)
        self.peak_gpu = max(self.peak_gpu, busy)
        self.peak_ram = max(self.peak_ram, total - free)
        self.pressure |= spare < VRAM_FLOOR_MIB or free < RAM_FLOOR
        self.samples += 1
        if self.window is not None:
            if began is not None and began < self.window.window_start:
                # A single background poll can cross a stage boundary. It still
                # contributes to lifetime safety and becomes the new delta origin.
                self.window._baseline(self)
                self.window.crossing += 1
            else:
                self.window.add(host, device, now)

    def begin_interval(self):
        """Open one interval on this sampler, even when its endpoints are separate HTTP handlers."""
        require(self.window is None and self.previous and not self.fault and not self.pressure,
                "invalid_sample_window")
        current = ResourcePeaks()
        current.window_start = monotonic_ns()
        current._baseline(self)
        self.window = current
        return current

    def end_interval(self, current):
        require(current is not None and self.window is current, "wrong_sample_window")
        self.window = None
        current.fault |= self.fault
        current.pressure |= self.pressure

    @asynccontextmanager
    async def interval(self):
        """One benchmark stage shares the lifetime sampler. Include its last pre-stage reading."""
        current = self.begin_interval()
        try:
            yield current
        finally:
            self.end_interval(current)

    def public(self):
        if not self.samples:
            return {"samples": 0, "fault": self.fault}
        result = {"samples": self.samples, "fault": self.fault, "pressure": self.pressure}
        if self.window_start is not None:
            result.update(in_window_samples=self.samples - 1, excluded_crossing=self.crossing)
            if self.samples == 1:
                return result
        return dict(result, max_sample_gap_ms=round(self.max_gap_ns / 1e6, 3),
                    peak_cpu_pct=round(self.max_cpu_pct, 2) if self.samples > 1 else None,
                    peak_ram_mib=ceil(self.peak_ram / MIB), peak_vram_mib=self.peak_vram,
                    peak_gpu_pct=self.peak_gpu)

    def stage_report(self, end):
        """Freeze coverage before draining. A late cleanup reading cannot qualify a stage."""
        require(self.window_start is not None and end >= self.window_start, "invalid_sample_window")
        covered = (self.samples >= 2 and self.window_start <= self.last_ns <= end
                   and end - self.last_ns <= SAMPLE_DEADLINE * 10**9 and not self.fault and not self.pressure)
        return dict(self.public(), covered=covered, full_cpu_intervals=max(0, self.samples - 2),
                    in_window_cpu_pct=(round(100 * self.interior_busy / self.interior_ticks, 2)
                                       if self.interior_ticks else None),
                    in_window_cpu_span_ms=self.interior_ms,
                    in_window_peak_cpu_pct=(round(self.interior_cpu_pct, 2)
                                            if self.interior_cpu_pct is not None else None))


def snapshot(previous=None):
    """Preserve GPU and minimum RAM readings when Windows CPU ticks update in bursts."""
    host = bi_sample.host()
    device = bi_sample.device()
    if previous is not None and device[1] >= VRAM_FLOOR_MIB and host[-1] >= RAM_FLOOR:
        # Only skew can trigger another local CPU read. Never move the accepted
        # baseline, repeat the GPU query, or relax the five-second poll deadline.
        for attempt in range(3):
            if counter_delta(previous, host)[3]:
                break
            if attempt:
                sleep(COUNTER_SLACK_MS / 1000)
            later = bi_sample.host()
            counter_delta(host, later)  # Reject regressions even inside a poll.
            host = (*later[:-1], min(host[-1], later[-1]))
            if host[-1] < RAM_FLOOR:
                break
    # ResourcePeaks.add always validates the final sample against the baseline.
    return host, device, monotonic_ns()


@asynccontextmanager
async def monitor(*, required, active=None, interval=0.25, interactive=False):
    """Bounded-frequency polling during a foreground test or service lifetime only."""
    require(type(interval) in (int, float) and 0.25 <= interval <= 1, "sampling_interval")
    require(type(interactive) is bool and (not interactive or interval == 1), "sampling_interval")
    source = processor_time.snapshot if interactive else snapshot
    measured = ResourcePeaks()
    if os.name != "nt":
        require(not required, "windows_required")
        yield measured
        return
    done = asyncio.Event()

    async def read():
        began = monotonic_ns()
        try:
            async with asyncio.timeout(SAMPLE_DEADLINE):
                measured.add(*await asyncio.to_thread(source, measured.previous), began=began)
        except Exception as exc:
            measured.fault = True
            if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
                reason = "sample_timeout"
            elif isinstance(exc, ValueError) and str(exc) in runtime_log.RESOURCE_ERRORS:
                reason = str(exc)
            else:
                reason = "sample_failed"
            measured.hold_reason = measured.hold_reason or reason
            if measured.window is not None:
                measured.window.fault = True
        if measured.hold_reason is None:
            if measured.fault:
                measured.hold_reason = "sample_gap"
            elif measured.pressure:
                measured.hold_reason = ("device_memory_pressure" if measured.last_device[1] < VRAM_FLOOR_MIB
                                        else "host_memory_pressure")
        if (measured.fault or measured.pressure) and active:
            active()

    async def sample():
        while not done.is_set():
            try:
                await asyncio.wait_for(done.wait(), interval)
            except TimeoutError:
                await read()
            if measured.fault:
                break

    await read()
    require(not (required and (measured.fault or measured.pressure)), measured.hold_reason or "initial_pressure")
    sampler = asyncio.create_task(sample())
    try:
        yield measured
    except Exception as exc:
        # Cleanup may report a nonzero worker exit after the monitor cancelled
        # startup. Keep the first reason and preserve the full failure chain.
        if measured.hold_reason is not None:
            raise ValueError(measured.hold_reason) from exc
        raise
    finally:
        done.set()
        await sampler
        if not measured.fault:
            if interactive:
                # PDH is sampled at most once a second, including the final post-worker poll.
                remaining = 1 - (monotonic_ns() - measured.last_ns) / 1e9
                if remaining > 0:
                    await asyncio.sleep(remaining)
            await read()
