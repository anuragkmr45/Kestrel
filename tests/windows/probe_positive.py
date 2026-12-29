"""K25 CPU simulation. No live handshake, weights, warehouse, answer file or shared endpoint."""
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from deploy.windows import (fixture, gateway, gpu_kit, loopback_client, model_service, observations, period_cases,
                            positive_cases as cases, positive_review as review, proposal, r08_probe)
from deploy.windows.gpu_kit import require
from tests.windows.probe_worker_pipe import FixturePipe, fixture_worker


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


async def run():
    packets = cases.packets(cases.read())
    gpu_kit.inspect_local()
    contexts = r08_probe.credentials()
    with tempfile.TemporaryDirectory(prefix="kestrel-family-") as folder:
        async with fixture_worker(Path(folder).resolve(), "cpu_positive") as (backend, _, _):
            async with asyncio.timeout(90):
                result = await exercise(backend, packets, contexts)
    return dict(result, retired=True)


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(run()), sort_keys=True))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("CPU comparison held. Check reviewed family, isolated worker and receipts.") from None
