"""K36 CPU-only model wave from MAC-K36-001. No Mac traffic, weights, browser or database."""
import argparse
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import secrets
import tempfile
from time import monotonic_ns
from uuid import uuid4

from deploy.windows import (benchmark, fixture, gateway, gpu_kit, loopback_client, metrics, model_service,
                            observations, positive_review, qualification_case, r08_probe)
from deploy.windows.gpu_kit import require
from tests.windows.probe_worker_pipe import FixturePipe, fixture_worker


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


async def wave(backend, control, contexts, users, runtime, sampler):
    require(type(backend) is FixturePipe and backend.opcode == "cpu_wave"
            and type(users) is int and users in benchmark.LOADS, "cpu_wave_only")
    await backend.check()
    initial = len(backend.stats)
    keys = tuple(str(uuid4()) for _ in range(users))
    require(len(set(keys)) == users, "roster")
    token = secrets.token_hex(32)
    service = gateway.Gateway(gateway.ServiceIdentity(token), backend, waiting=19, timeout_ms=15_000)
    observations.Window(service, 2 * users + 1)
    server, tls = contexts
    rows = [positive_review.Receipt(n, 1, "health", "probe", key, runtime) for n, key in enumerate(keys, 1)]

    async def call(address, index, payload):
        result = await loopback_client.exchange(address, tls, token, payload, remaining=15, key=keys[index])
        require(result.status == 200 and result.echoed, "reply")
        if payload is None:
            health = fixture.decode(result.body)
            require(health == backend.health() and health["synthetic"] is True and health["ready"] is True,
                    "probe")
        else:
            model_service.checked(payload, result.body)
            rows[users + index] = replace(rows[users + index], status="answered")
        return result.duration_ms

    async with service.loopback(server) as address:
        async with sampler.interval() as peaks:
            # One barrier isolates admission pressure from connection setup skew.
            # The real application is free to interleave different owners.
            async with asyncio.TaskGroup() as batch:
                for i in range(users):
                    batch.create_task(call(address, i, None))
            require(not service.gate.dispatched and not sampler.fault and not sampler.pressure, "health_hold")
            rows.extend(positive_review.Receipt(n, 2, "analysis", "issued", key, runtime)
                        for n, key in enumerate(keys, 1))
            async with asyncio.TaskGroup() as batch:
                jobs = [batch.create_task(call(address, i, control)) for i in range(users)]
            resources = peaks.stage_report(monotonic_ns())
    report = positive_review.compare_wave(service, keys, rows, runtime)
    await backend.check()
    stats = list(backend.stats)[initial:]
    require(report["transport_complete"] and len(stats) == users and not backend.retired
            and not backend.stats_dropped and not backend.invalid_inputs and not backend.invalid_outputs
            and not backend.unavailable and not sampler.pressure and not sampler.fault
            and all(row["valid"] is True and row["input_tokens"] == 400 and row["output_tokens"] == 66
                    for row in stats), "held_stage")
    # Timing of simulated iterator events is never an engine measurement.
    return dict(users=users, transports=report["arrivals"], matched=report["matched"],
                settled=report["settlement_ms"]["n"], peak_running=report["peak_running"],
                peak_waiting=report["peak_waiting"], held_changes=controls(service, keys, rows, runtime),
                queue_ms=report["queue_ms"], service_ms=report["service_ms"],
                caller_ms=metrics.quantiles(job.result() for job in jobs), resources=resources,
                guest_cumulative=backend.memory)


async def run(control):
    gpu_kit.inspect_local()
    contexts = r08_probe.credentials()
    runtime = uuid4()
    watch = model_service.Watch()
    results = []
    async with metrics.monitor(required=True, active=watch.withdraw) as sampler:
        with tempfile.TemporaryDirectory(prefix="kestrel-wave-") as folder:
            async with fixture_worker(Path(folder).resolve(), "cpu_wave") as (backend, _, _):
                watch.worker = backend
                async with asyncio.timeout(90):
                    for users in benchmark.LOADS:
                        require(not watch.held, "pressure")
                        results.append(await wave(backend, control, contexts, users, runtime, sampler))
                    require(len(backend.stats) == 36 and not watch.held, "unfinished")
                watch.worker = None
    require(not watch.held, "resource_hold")
    return dict(kind="cpu_simulated_sdk", paired=False, full_chat=False, model_loaded=False,
                retired=True, stages=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--from-kit", action="store_true")
    args = cli.parse_args()
    try:
        packet = qualification_case.cpu_control() if args.from_kit else qualification_case.read()
        print(json.dumps(asyncio.run(run(packet)), sort_keys=True))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Model wave held. Review the isolated worker, settlement and resource checks.") from None
