"""K36 CPU-only model wave from MAC-K36-001. No Mac traffic, weights, browser or database."""
import argparse
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import secrets
import tempfile
from time import monotonic_ns
from uuid import UUID, uuid4

from deploy.windows import (benchmark, fixture, gateway, gpu_kit, loopback_client, metrics, model_service,
                            observations, positive_review, qualification_case, r08_probe, trace)
from deploy.windows.gpu_kit import require
from tests.windows.probe_worker_pipe import FixturePipe, fixture_worker

SERIES = 200


def controls(service, keys, rows, runtime):
    """Vary evidence after shutdown. No further calls, new claims or repairs."""
    users = len(keys)
    for i in range(users):
        index = i + users  # the second wave is the one generation per simulated caller
        for name, update in (("unknown", {"status": "unknown"}), ("ordinal", {"transport": 3}),
                             ("stale", {"runtime_id": uuid4()}), ("key", {"key": str(uuid4())})):
            changed = rows.copy()
            changed[index] = replace(changed[index], **update)
            held = positive_review.compare_wave(service, keys, changed, runtime)
            require(not held["transport_complete"] and held["matched"] == users - 1
                    and held["unresolved"] == int(name == "unknown")
                    and held["service_ms"]["n"] == users, "unheld_mutation")
    if users > 1:
        # Even a consistent swap of both caller records must not move evidence between owners.
        swapped = [replace(r, position=3 - r.position) if r.position <= 2 else r for r in rows]
        held = positive_review.compare_wave(service, keys, swapped, runtime)
        require(not held["transport_complete"] and held["matched"] == users - 2, "swapped_pair")
    return 4 * users + int(users > 1)


def series_report(service, keys, rows, runtime, users):
    """Validate successive synchronized bursts without raising the 20-position caller bound."""
    require(type(keys) is tuple and type(users) is int and users in benchmark.LOADS
            and users < len(keys) <= SERIES and len(keys) % users == 0
            and len({trace.correlation(key) for key in keys}) == len(keys)
            and type(runtime) is UUID and runtime.int and type(rows) is list
            and len(rows) == len(keys) * 2, "series_roster")
    n = len(keys)
    data = service.observations.report(service)
    gate = service.gate
    require(data["covered"] and data["seen"] == 2*n and data["turns"] == n
            and data["outcomes"] == {"ok": 2*n} and not data["reconciliation_required"]
            and gate.dispatched == gate.finished == n and gate.peak_running == 1
            and gate.peak_waiting < users, "series_coverage")
    actual = service.observations.rows
    for start in range(0, n, users):
        for part, expected in enumerate(((1, "health", "probe"), (2, "analysis", "answered"))):
            end = start*2 + (part+1)*users
            seen = {a.turn: a for a in actual[end-users:end]}
            for i in range(users):
                key = keys[start+i]
                event = seen.get(key)
                receipt = rows[part*n+start+i]
                require(type(receipt) is positive_review.Receipt, "receipt_type")
                receipt.check(positions=users)
                require(receipt.runtime_id == runtime and receipt.position == i+1 and receipt.key == key
                        and (receipt.transport, receipt.call_kind, receipt.status) == expected
                        and event is not None and event.last_arrival <= end
                        and positive_review.paired(receipt, event), "series_receipt")
    return dict(transport_complete=True, matched=n, arrivals=data["seen"], peak_running=gate.peak_running,
                peak_waiting=gate.peak_waiting, queue_ms=data["queue_ms"], service_ms=data["service_ms"],
                settlement_ms=data["local_settlement_ms"])


async def wave(backend, control, contexts, users, runtime, sampler, *, sustained=False):
    require(type(sustained) is bool and type(backend) is FixturePipe
            and backend.opcode == ("cpu_series" if sustained else "cpu_wave")
            and type(users) is int and users in benchmark.LOADS, "cpu_wave_only")
    await backend.check()
    initial = len(backend.stats)
    count = SERIES if sustained else users
    keys = tuple(str(uuid4()) for _ in range(count))
    require(len(set(keys)) == count, "roster")
    token = secrets.token_hex(32)
    service = gateway.Gateway(gateway.ServiceIdentity(token), backend, waiting=19, timeout_ms=15_000)
    service.traces = trace.Collector(2 * count + 1)
    observations.Window(service, 2 * count + 1)
    server, tls = contexts
    rows = [positive_review.Receipt(i % users + 1, ordinal, kind, status, key, runtime)
            for ordinal, kind, status in ((1, "health", "probe"), (2, "analysis", "not_sent"))
            for i, key in enumerate(keys)]

    async def call(address, index, payload):
        if payload is not None:
            rows[count + index] = replace(rows[count + index], status="issued")
        result = await loopback_client.exchange(address, tls, token, payload, remaining=15, key=keys[index])
        require(result.status == 200 and result.echoed, "reply")
        if payload is None:
            health = fixture.decode(result.body)
            require(health == backend.health() and health["synthetic"] is True and health["ready"] is True,
                    "probe")
        else:
            model_service.checked(payload, result.body)
            rows[count + index] = replace(rows[count + index], status="answered")
        return result.duration_ms

    async with service.loopback(server) as address:
        async with sampler.interval() as peaks:
            durations = []
            started = monotonic_ns()
            for offset in range(0, count, users):
                require(not sampler.fault and not sampler.pressure and not backend.retired, "resource_hold")
                group = range(offset, offset + users)
                # No pacing or idle fill. A new group never reuses a preceding turn.
                async with asyncio.TaskGroup() as batch:
                    for i in group:
                        batch.create_task(call(address, i, None))
                require(service.gate.dispatched == offset and not sampler.fault and not sampler.pressure, "health_hold")
                opened = asyncio.get_running_loop().time()
                async with asyncio.TaskGroup() as batch:
                    jobs = [batch.create_task(call(address, i, control)) for i in group]
                wave_ms = (asyncio.get_running_loop().time() - opened) * 1000
                group_ms = [job.result() for job in jobs]
                require(all(0 <= duration <= wave_ms for duration in group_ms), "outside_wave")
                durations.extend(group_ms)
            end = monotonic_ns()
            resources = peaks.stage_report(end)
    report = (series_report(service, keys, rows, runtime, users) if sustained
              else positive_review.compare_wave(service, keys, rows, runtime))
    await backend.check()
    stats = list(backend.stats)[initial:]
    require(report["transport_complete"] and len(stats) == count and not backend.retired
            and not backend.stats_dropped and not backend.invalid_inputs and not backend.invalid_outputs
            and not backend.unavailable and not sampler.pressure and not sampler.fault
            and all(report[k]["n"] == count for k in ("queue_ms", "service_ms", "settlement_ms"))
            and all(row["valid"] is True and row["input_tokens"] == 400 and row["output_tokens"] == 66
                    for row in stats), "held_stage")
    # Timing of simulated iterator events is never an engine measurement.
    return dict(users=users, transports=report["arrivals"], matched=report["matched"],
                settled=report["settlement_ms"]["n"], peak_running=report["peak_running"],
                peak_waiting=report["peak_waiting"], held_changes=0 if sustained else controls(service, keys, rows, runtime),
                queue_ms=report["queue_ms"], service_ms=report["service_ms"],
                caller_ms=metrics.quantiles(durations), resources=resources, waves=count // users,
                elapsed_ms=round((end - started) / 1e6, 3),
                guest_cumulative=backend.memory)


async def run(control, *, sustained=False):
    require(type(sustained) is bool, "cpu_wave_only")
    gpu_kit.inspect_local()
    contexts = r08_probe.credentials()
    runtime = uuid4()
    watch = model_service.Watch()
    results = []
    async with metrics.monitor(required=True, active=watch.withdraw) as sampler:
        with tempfile.TemporaryDirectory(prefix="kestrel-wave-") as folder:
            mode = "cpu_series" if sustained else "cpu_wave"
            async with fixture_worker(Path(folder).resolve(), mode) as (backend, _, _):
                watch.worker = backend
                async with asyncio.timeout(90):
                    for users in benchmark.LOADS:
                        require(not watch.held, "pressure")
                        results.append(await wave(backend, control, contexts, users, runtime, sampler,
                                                  sustained=sustained))
                    require(len(backend.stats) == (800 if sustained else 36) and not watch.held, "unfinished")
                watch.worker = None
    require(not watch.held, "resource_hold")
    sampled = all(stage["resources"]["covered"] and stage["resources"]["full_cpu_intervals"] > 0
                  for stage in results)
    return dict(kind="cpu_simulated_sdk", paired=False, full_chat=False, model_loaded=False,
                sustained=sustained, all_stages_sampled=sampled,
                retired=True, stages=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--from-kit", action="store_true")
    cli.add_argument("--sustained", action="store_true", help="200 simulated positions per load, one CPU worker")
    args = cli.parse_args()
    try:
        packet = qualification_case.cpu_control() if args.from_kit else qualification_case.read()
        result = asyncio.run(run(packet, sustained=args.sustained))
        print(json.dumps(result, sort_keys=True))
        if args.sustained and not result["all_stages_sampled"]:
            raise SystemExit("Incomplete in-stage resource sampling.")
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Model wave held. Review the isolated worker, settlement and resource checks.") from None
