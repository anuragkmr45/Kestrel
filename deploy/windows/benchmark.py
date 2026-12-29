"""Foreground local transport benchmarks. No automatic model launch or production scaling."""
import argparse
import asyncio
from collections import Counter
import json
import secrets
from time import monotonic_ns
from uuid import uuid4

from . import (fixture, gateway, loopback_client as client, metrics, model_service, observations, pilot_gates,
               proposal, qualification_case, r08_probe, resident, trace)
from .gpu_kit import require

LOADS = (1, 5, 10, 20)
ERRORS = {401: "denied", 413: "input", 422: "input", 429: "capacity", 503: "unavailable", 504: "timeout"}


def record(outcomes, completed, elapsed, dispatched):
    issued = len(outcomes)
    require(0 < issued <= 4096 and 0 < elapsed and len(completed) <= dispatched <= issued, "missing_outcomes")
    counts = Counter(name for name, _ in outcomes)
    valid = ("ok", "denied", "input", "capacity", "unavailable", "timeout", "invalid", "interrupted")
    require(all(key in valid for key in counts), "unknown_outcome")
    return {"requests": issued, "dispatches": dispatched, "outcomes": dict(counts),
            "structured_success_pct": round(counts["ok"] * 100 / issued, 3),
            "failure_pct": round((issued - counts["ok"]) * 100 / issued, 3),
            "timeout_pct": round(counts["timeout"] * 100 / issued, 3),
            "wall_seconds": round(elapsed / 1e9, 4),
            "successful_per_second": round(counts["ok"] * 1e9 / elapsed, 3),
            "end_to_end_ms": metrics.quantiles(ms for name, ms in outcomes if name == "ok"),
            "failed_ms": metrics.quantiles(ms for name, ms in outcomes if name != "ok"),
            "gateway_queue_ms": metrics.quantiles(q for q, _ in completed),
            "service_ms": metrics.quantiles(ms for _, ms in completed)}


def receipts(keys, outcomes, collector):
    """Reconcile local spans without disclosing or persisting request identifiers."""
    require(0 < len(keys) == len(outcomes) <= 4096, "missing_attempts")
    expected = {trace.correlation(k): name for k, (name, _) in zip(keys, outcomes, strict=True)}
    require(len(expected) == len(keys), "repeated_attempt")
    rows = collector.export()
    observed = Counter(row["correlation_id"] for row in rows)
    matches = {"ok": "ok", "input": "invalid", "invalid": "invalid", "denied": "denied",
               "interrupted": "cancelled", "capacity": "capacity", "unavailable": "unavailable",
               "timeout": "timeout"}
    accepted = sum(row["stage"] == "execute" and observed[row["correlation_id"]] == 1
                   and row["outcome"] == matches.get(expected.get(row["correlation_id"])) for row in rows)
    return dict(matched=accepted, missing=len(expected.keys() - observed.keys()),
                unexpected=sum(n for k, n in observed.items() if k not in expected),
                duplicates=sum(n - 1 for n in observed.values()), dropped=collector.evicted)


async def attempt(address, tls, token, payload, live, key):
    before = monotonic_ns()
    seconds = 15 if live else 3
    outcome = "invalid"
    try:
        reply = await client.exchange(address, tls, token, payload, remaining=seconds, key=key)
        if reply.status != 200:
            outcome = ERRORS.get(reply.status, "invalid")
        else:
            if live:
                value = proposal.verify(payload, fixture.decode(reply.body))
                if qualification_case.assess(value):
                    outcome = "ok"
            else:
                fixture.verify(payload, reply.body)
                outcome = "ok"
    except client.Discard as error:
        outcome = "timeout" if str(error) == "deadline" else "interrupted"
    except (fixture.Rejected, ValueError):
        outcome = "invalid"
    duration = (monotonic_ns() - before) / 1e6
    return ("timeout" if duration >= seconds * 1000 else outcome), duration


async def stage(users, requests, contexts, *, backend=None, control=None, monitor=None):
    """At most one outstanding call per synthetic user. Stop after a failed wave."""
    require(type(users) is int and users in LOADS and type(requests) is int and users <= requests <= 4096
            and requests % users == 0, "unbalanced_load")
    live = backend is not None
    require(live == (control is not None) == (monitor is not None), "missing_fixture")
    token = secrets.token_hex(32)
    service = gateway.Gateway(gateway.ServiceIdentity(token), backend if live else gateway.Synthetic(),
                              waiting=19, timeout_ms=15_000 if live else 3000)
    server, tls = contexts
    responses = []
    keys = [str(uuid4()) for _ in range(requests)]
    require(len(set(keys)) == requests, "repeated_attempt")
    first_stat = len(backend.stats) if live else 0
    async with service.loopback(server) as address:
        key = str(uuid4())
        require(key not in keys, "readiness_identity")
        ready = await client.exchange(address, tls, token, ready=True, key=key)
        require(ready.status == 200 and ready.echoed and fixture.decode(ready.body) == service.backend.health(),
                "readiness")
        # A full stage can exceed the ordinary collector. Separate its health call before timing.
        warm, = service.traces.export()
        require(warm["correlation_id"] == key and warm["stage"] == "health" and warm["outcome"] == "ok"
                and not service.traces.evicted and not service.connections, "readiness_trace")
        service.traces = trace.Collector(requests)
        events = observations.Window(service, requests)
        resources = monitor.interval() if live else metrics.monitor(
            required=False, active=lambda: service.gate.available(False))
        async with resources as peaks:
            start = monotonic_ns()
            for offset in range(0, requests, users):
                wave = []
                for index in range(offset, offset + users):
                    data = control if live else fixture.request(tuple(fixture.FIXTURES)[index % len(fixture.FIXTURES)])
                    wave.append(attempt(address, tls, token, data, live, keys[index]))
                outcomes = await asyncio.gather(*wave)
                responses.extend(outcomes)
                if (not service.gate.ready or any(name != "ok" for name, _ in outcomes)
                        or peaks.pressure or peaks.fault):
                    break
            end = monotonic_ns()
            elapsed = end - start
            if live:
                stage_resources = peaks.stage_report(end)
            async with asyncio.timeout(3):
                while service.gate.active or service.gate.depth or service.connections:
                    await asyncio.sleep(0.001)
    row = record(responses, service.completed_ms, elapsed, service.gate.dispatched)
    ledger = receipts(keys[:len(responses)], responses, service.traces)
    evidence = events.report(service)
    row.update(users=users, requested=requests, peak_waiting=service.gate.peak_waiting,
               peak_running=service.gate.peak_running, finished=service.gate.finished, receipts=ledger,
               generation_limit=1, resources=stage_resources if live else peaks.public(), gateway_idle=True,
               admission=metrics.incidents(service.gate))
    if live:
        require(not backend.stats_dropped, "incomplete_statistics")
        engine = row["engine"] = metrics.engine(list(backend.stats)[first_stat:])
        row["engine_complete"] = (engine["observed"] == engine["validated"] == requests
                                  and engine["input_tokens"].get("min") == model_service.CONTROL_TOKENS
                                  and engine["input_tokens"].get("max") == model_service.CONTROL_TOKENS
                                  and all(engine[name]["n"] == requests for name in (
                                      "engine_queue_ms", "prefill_tokens_per_second", "decode_tokens_per_second")))
        if not backend.retired:
            await backend.check()
            row["guest_memory_cumulative"] = backend.memory
    row["passed"] = (row["outcomes"] == {"ok": requests}
                     and evidence["covered"] and not evidence["reconciliation_required"]
                     and events.matches({k: [("execute", "ok")] for k in keys})
                     and service.gate.dispatched == service.gate.finished == requests
                     and service.gate.peak_running == 1 and not service.gate.running
                     and ledger == dict(matched=requests, missing=0, unexpected=0, duplicates=0, dropped=0)
                     and (not live or (row["engine_complete"] and stage_resources["covered"]))
                     and len(service.completed_ms) == requests and not peaks.pressure and not peaks.fault
                     and not service.gate.timing_drops)
    return row


async def stages(samples, *, backend=None, monitor=None):
    require(type(samples) is int and 20 <= samples <= 1000 and samples % 20 == 0, "sample_size")
    if backend is not None:
        pilot_gates.check("K36")
    contexts = r08_probe.credentials()
    control = qualification_case.read() if backend is not None else None
    observations = []
    for users in LOADS:
        if backend is not None:
            await backend.check()
        row = await stage(users, samples, contexts, backend=backend, control=control, monitor=monitor)
        observations.append(row)
        if not row["passed"]:
            break
    return {"kind": "local_model_transport" if backend is not None else "cpu_k05_loopback",
            "full_chat": False, "warehouse": False, "generation_limit": 1, "stages": observations}


async def live(samples):
    pilot_gates.check("K36")
    watch = model_service.Watch()
    async with metrics.monitor(required=True, active=watch.withdraw) as peaks:
        async with resident.resident(watch) as backend:
            require(not watch.held, "launch_pressure")
            result = await stages(samples, backend=backend, monitor=peaks)
        watch.worker = None
    result["lifetime_resources"] = peaks.public()
    result["withdrawn"] = watch.held or peaks.fault or peaks.pressure
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stub", action="store_true")
    mode.add_argument("--live", action="store_true")
    cli.add_argument("--samples", type=int, default=100)
    args = cli.parse_args()
    require(20 <= args.samples <= 1000 and args.samples % 20 == 0, "sample_size")
    results = asyncio.run(live(args.samples) if args.live else stages(args.samples))
    print(json.dumps(results, sort_keys=True, allow_nan=False))
    if (results.get("withdrawn") or len(results["stages"]) != len(LOADS)
            or not all(row["passed"] for row in results["stages"])):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("Benchmark held. Verify gates, current worker state, inputs and resources.") from None
