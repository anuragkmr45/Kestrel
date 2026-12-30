"""K23 local regression probe for the first held position. No external service or raw failure output."""
import asyncio
import json
import secrets
from uuid import uuid4

from deploy.windows import (fixture, gateway, loopback_client, metrics, model_replay, model_service, observations,
                            pilot_gates, proposal, qualification_case, r08_probe, resident, runtime_log, runtime_worker)
from deploy.windows.gpu_kit import require


async def inspect_position(backend, peaks, contexts, frame):
    require(frame.group == "history" and frame.position == 3 and not backend.stats, "position")
    model_service.healthy(backend, peaks)
    key = secrets.token_hex(32)
    service = gateway.Gateway(gateway.ServiceIdentity(key), backend, waiting=0, timeout_ms=1000 * model_service.TIMEOUT)
    events = observations.Window(service, 1)
    server, tls = contexts
    identifier = str(uuid4())
    async with service.loopback(server) as address:
        reply = await loopback_client.exchange(address, tls, key, frame.payload,
                                               remaining=model_service.TIMEOUT, key=identifier)
    observed = events.report(service)
    require(observed["covered"] and not observed["reconciliation_required"] and reply.echoed
            and service.gate.dispatched == service.accepted == len(backend.stats) == 1
            and not backend.stats_dropped and not backend.unavailable, "unsettled")
    code = backend.last_refusal
    if code is not None:
        require(code in runtime_worker.INVALID and reply.status == 503 and backend.invalid_outputs == 1
                and not backend.stats[0]["valid"] and fixture.decode(reply.body) == {"error": "unavailable"}
                and events.matches({identifier: [("execute", "unavailable")]}), "exposed")
    else:
        require(reply.status == 200 and backend.stats[0]["valid"] and not backend.invalid_outputs
                and events.matches({identifier: [("execute", "ok")]}), "invalid")
        value = proposal.verify(frame.payload, fixture.decode(reply.body))
        code = "miss" if model_replay.cases.misses(frame, value) else "matched"
    await backend.check()
    return dict(disposition=code, dispatches=1, input_tokens=backend.stats[0]["input_tokens"],
                output_tokens=backend.stats[0]["output_tokens"])


async def run():
    pilot_gates.check("K23")
    frame = model_replay.cases.frozen(qualification_case.read())[1]
    watch = model_service.Watch()
    contexts = r08_probe.credentials()
    async with metrics.monitor(required=True, active=watch.withdraw) as peaks:
        async with resident.resident(watch) as backend:
            await asyncio.to_thread(pilot_gates.check, "K23")
            result = await inspect_position(backend, peaks, contexts, frame)
        watch.worker = None
    require(result["input_tokens"] == 410 and not watch.held and not peaks.pressure and not peaks.fault
            and peaks.samples >= 2, "resources")
    return dict(result, retired=True, peak_vram_mib=peaks.public()["peak_vram_mib"])


if __name__ == "__main__":
    try:
        with runtime_log.measure("model_probe"):
            print(json.dumps(asyncio.run(run()), sort_keys=True))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Replay held. Inspect the gated diagnostic and retirement.") from None
