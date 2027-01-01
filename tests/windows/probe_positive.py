"""K25 CPU simulation. No live handshake, weights, warehouse, answer file or shared endpoint."""
import argparse
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from deploy.windows import (admission, fixture, gateway, gpu_kit, loopback_client, model_service, observations,
                            period_cases, positive_cases as cases, positive_review as review, proposal, r08_probe)
from deploy.windows.gpu_kit import require
from tests.windows.probe_worker_pipe import FixturePipe, fixture_worker, lifecycle


def controls(service, rows, runtime):
    """Test independent changes to the caller ledger without issuing additional requests."""
    held = 0
    for i in range(len(rows)):
        row = rows[i]
        variants = [
            rows[:i] + rows[i + 1:],
            rows[:i] + [row] + rows[i:],
            rows[:i] + list(reversed(rows[i:i + 2])) + rows[i + 2:] if i + 1 < len(rows)
            else list(reversed(rows)),
        ]
        for change in (dict(key=str(uuid4())), dict(runtime_id=uuid4()), dict(transport=3)):
            variants.append(rows[:i] + [replace(row, **change)] + rows[i + 1:])
        if row.call_kind == "analysis":
            for status in ("issued", "unknown", "rejected", "not_sent", "invalid"):
                variants.append(rows[:i] + [replace(row, status=status)] + rows[i + 1:])
        for data in variants:
            result = review.compare(service, data, runtime)
            require(not result["transport_complete"] and result["requires_review"]
                    and result["service_ms"]["n"] == cases.COUNT, "unearned_credit")
            held += 1
    return held


async def exercise(backend, packets, contexts):
    require(type(backend) is FixturePipe and backend.opcode == "cpu_positive"
            and not backend.stats and not backend.invalid_inputs and not backend.invalid_outputs, "cpu_only")
    # Local simulation of the caller's durable runtime and per-turn keys. Never export them.
    runtime = uuid4()
    rows, keys = [], set()
    token = secrets.token_hex(32)
    service = gateway.Gateway(gateway.ServiceIdentity(token), backend, waiting=0, timeout_ms=15_000)
    observations.Window(service, 2 * cases.COUNT)
    server, tls = contexts
    previous = 2024
    async with service.loopback(server) as address:
        for i, (packet, expected) in enumerate(zip(packets, cases.RENDERED, strict=True), 1):
            base = proposal.servable(packet)
            state = base["state"]
            require(state["year"] == previous and state["products"] == ["e8"] and not state["excluded"]
                    and base["editable"] == ["period"], "previous_reply")
            key = str(uuid4())
            require(key not in keys, "duplicate")
            keys.add(key)
            rows.append(review.Receipt(i, 1, "health", "probe", key, runtime))
            probe = await loopback_client.exchange(address, tls, token, key=key)
            health = fixture.decode(probe.body)
            require(probe.status == 200 and probe.echoed and health == backend.health()
                    and health["synthetic"] is True and health["ready"] is True
                    and service.gate.dispatched == i - 1, "health")
            rows.append(review.Receipt(i, 2, "analysis", "issued", key, runtime))
            result = await loopback_client.exchange(address, tls, token, packet, key=key, remaining=16)
            require(result.status == 200 and result.echoed and service.gate.dispatched == i, "dispatch")
            answer = proposal.verify(packet, fixture.decode(result.body))
            model_service.last_stat(backend, i, expected)
            year = cases.year(base["request"])
            require(answer["period"] == period_cases.calendar(year) and not answer["changes"]
                    and not answer["dimensions"], "changed_membership")
            previous = int(answer["period"]["start"][:4])
            rows[-1] = replace(rows[-1], status="answered")
    result = review.compare(service, rows, runtime)
    require(result["transport_complete"] and not backend.stats_dropped and not backend.unavailable
            and not backend.invalid_inputs and not backend.invalid_outputs, "unmatched")
    rejected = controls(service, rows, runtime)
    require(rejected == 170, "negative_controls")
    await backend.check()
    # SDK event timestamps are synthetic. Report only real transport counts and coverage.
    return dict(synthetic=True, paired=False, model_loaded=False, arrivals=result["arrivals"],
                probes=result["probes"], dispatches=result["dispatches"], answered=result["answered"],
                trusted_positions=result["transport_prefix"], input_tokens=[s["input_tokens"] for s in backend.stats],
                service_intervals=result["service_ms"]["n"], queue_intervals=result["queue_ms"]["n"],
                settled=result["settlement_ms"]["n"], caller_mutations_held=rejected)


def interrupted_report(service, rows, runtime):
    """A cancelled SDK operation does not resolve the caller's unknown receipt."""
    result = review.compare(service, rows, runtime)
    require(len(rows) == 2 and result["active_runtime"] and result["gateway_covered"]
            and not result["transport_complete"] and result["requires_review"]
            and result["transport_prefix"] == result["answered"] == 0
            and result["omitted"] == cases.COUNT - 1 and result["generation_outcomes"] == {"unknown": 1},
            "held_position")
    probe, generation = rows
    require(probe.key == generation.key and probe.position == generation.position == 1
            and (probe.call_kind, probe.transport, generation.call_kind, generation.transport)
            == ("health", 1, "analysis", 2)
            and service.observations.matches({probe.key: [("health", "ok"), ("execute", "cancelled")]})
            and [r.last_arrival for r in service.observations.rows] == [1, 2], "interrupted_sequence")
    require(service.gate.uncertain and result["failed_dispatch"] == result["dispatches"] == 1
            and all(result[k]["n"] == 1 for k in ("queue_ms", "service_ms", "failed_service_ms", "settlement_ms")),
            "interrupted_settlement")
    return {k: result[k] for k in ("arrivals", "probes", "dispatches", "unresolved", "omitted",
                                   "answered", "transport_prefix", "requires_review")} | dict(
        synthetic=True, paired=False, model_loaded=False, queue_intervals=result["queue_ms"]["n"],
        service_intervals=result["service_ms"]["n"], settled=result["settlement_ms"]["n"],
        p95_client_ms=None)


async def interrupt(backend, cid, packet, contexts):
    """MAC-K25-003. Drop the caller only after this disposable guest sees the first dispatch."""
    require(type(backend) is FixturePipe and backend.opcode == "cpu_interrupted" and not backend.stats,
            "interruption_fixture")
    token, key, runtime = secrets.token_hex(32), str(uuid4()), uuid4()
    service = gateway.Gateway(gateway.ServiceIdentity(token), backend, waiting=0, timeout_ms=20_000)
    observations.Window(service, 2)
    server, tls = contexts
    rows = [review.Receipt(1, 1, "health", "probe", key, runtime)]
    try:
        async with service.loopback(server) as address:
            probe = await loopback_client.exchange(address, tls, token, key=key)
            require(probe.status == 200 and probe.echoed and fixture.decode(probe.body) == backend.health()
                    and backend.health()["ready"] is True and service.gate.dispatched == 0, "initial_health")
            rows.append(review.Receipt(1, 2, "analysis", "issued", key, runtime))
            call = asyncio.create_task(loopback_client.exchange(address, tls, token, packet, key=key, remaining=22))
            try:
                await lifecycle.observe(cid, "unhealthy")
                require(service.gate.active and backend.lock.locked() and not call.done(), "missing_dispatch")
            finally:
                call.cancel()
                await asyncio.gather(call, return_exceptions=True)
            require(call.cancelled(), "ambiguous_response")
            rows[-1] = replace(rows[-1], status="unknown")
            async with asyncio.timeout(5):
                while service.gate.active or service.connections:
                    await asyncio.sleep(0.01)
            require(backend.retired and backend.unavailable == 1 and not backend.stats, "missing_retirement")
    except admission.Uncertain as exc:
        require(str(exc) == "unconfirmed_shutdown" and exc.__context__ is None, "shutdown")
    else:
        raise ValueError("missing_retirement_hold")
    return interrupted_report(service, rows, runtime)


async def run(*, interrupted=False):
    packets = cases.packets(cases.read())
    gpu_kit.inspect_local()
    contexts = r08_probe.credentials()
    with tempfile.TemporaryDirectory(prefix="kestrel-family-") as folder:
        mode = "cpu_interrupted" if interrupted else "cpu_positive"
        async with fixture_worker(Path(folder).resolve(), mode) as (backend, cid, _):
            async with asyncio.timeout(90):
                if interrupted:
                    result = await interrupt(backend, cid, packets[0], contexts)
                else:
                    result = await exercise(backend, packets, contexts)
    return dict(result, retired=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--interrupt", action="store_true", help="Cancel the first dispatched CPU position")
    args = cli.parse_args()
    try:
        print(json.dumps(asyncio.run(run(interrupted=args.interrupt)), sort_keys=True))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("CPU comparison held. Check reviewed family, isolated worker and receipts.") from None
