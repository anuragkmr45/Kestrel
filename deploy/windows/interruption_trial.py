"""K24 and the separately authorized K36 interruption. Called only by the protected operator process.

No CLI, enrollment, SSH, database, self-activation or settlement. The interface is private
to the local operator. Its frames and the execution span must stay outside logs.
"""
import asyncio
from dataclasses import asdict
from datetime import UTC, datetime
from time import monotonic, monotonic_ns

from . import (fixture, interruption, live_endpoint, metrics, model_service, pilot_gates, private_endpoint,
               private_record, qualification_case, resident, runtime_worker, termination_record as wire, trace)
from .gpu_kit import require


def settings(trial="K24"):
    require(trial in ("K24", "K36-fault"), "interruption_scope")
    pilot_gates.check("K24" if trial == "K24" else "K36")
    return private_endpoint.configured(model=True, trial=trial)


def authority(service):
    service.window.verify()
    if service.client_scope is not None:
        service.client_scope.check()
    require(not service.peaks.pressure and not service.peaks.fault, "sampling_held")


async def receive(service, channel, fields, seconds):
    """Bound every local operator wait. The channel must cancel without sending a second frame."""
    limit = min(monotonic() + seconds, service.window.end)
    task = asyncio.create_task(channel.receive(fields, limit))
    heartbeat = monotonic() + 4
    try:
        while True:
            service.check()
            require(monotonic() < limit, "operator_timeout")
            if task.done():
                return wire.read(task.result(), fields)
            if monotonic() >= heartbeat and not service.gate.active:
                await service.backend.check()
                heartbeat = monotonic() + 4
            await asyncio.wait((task,), timeout=.1)
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def wait_drain(service, *, original):
    """Once the expected exchange finishes close the route before a new admission."""
    deadline = min(service.window.end, monotonic() + (22 if original else 30))
    heartbeat = monotonic() + 4
    while True:
        service.window.verify()
        require(monotonic() < deadline and not service.peaks.pressure and not service.peaks.fault,
                "exchange_expired")
        if not service.connections and not service.gate.active:
            if service.accepted >= (2 if original else 1):
                return datetime.now(UTC)
            if monotonic() >= heartbeat:
                await service.backend.check()
                heartbeat = monotonic() + 4
        if not (original and service.timing is not None):
            service.check()
        await asyncio.sleep(.015)


def announce(service, channel, restarted=None):
    service.check()
    item = dict(ready=True, run_id=private_record.external_id(service.backend.run_id),
                sampler_sha256=runtime_worker.ANNUAL_MASK)
    if restarted is not None:
        item["restarted_at"] = wire.stamp(restarted)
    channel.emit(wire.frame(item))


async def original(service, channel):
    """Require probe, operator exchange, interrupted generation and a closed listener in order."""
    current = service.window.settings
    async with service._listen(current.tls, current.address, current.port, current.source):
        announce(service, channel)
        raw = await receive(service, channel, ("attempt", "correlation", "ordinal", "worker", "revision"), 58)
        end = min(monotonic() + 5, service.window.end)
        claims = await service.prebind(fixture.encode(raw), min(service.window.end, monotonic() + 20))
        witnessed = private_record.external_id(service.binding.command)
        channel.emit(wire.reserved(fixture.encode(raw), claims, witnessed))
        answer = await receive(service, channel, ("command",), end - monotonic())
        service.confirm(answer["command"])
        require(monotonic() < end, "confirmation_deadline")
        channel.emit(wire.frame(dict(confirmed=True)))
        await wait_drain(service, original=True)
    drained_at = datetime.now(UTC)
    seen = service.drained()
    authority(service)
    row = service.observations.rows[-1]
    event = asdict(row.span)
    private_record.record(service.window.folder, "span", service.run, event)
    backend = service.backend
    require(not backend.retired and backend.process.returncode is None and not backend.lock.locked(),
            "unwitnessed_process")
    gate = service.gate
    channel.emit(wire.frame(dict(command=private_record.external_id(service.binding.command),
                                 admissions=gate.dispatched, active=gate.active, queued=gate.depth,
                                 admitted_at=wire.stamp(service.admitted_at),
                                 withdrawn_at=wire.stamp(service.withdrawn_at), drained_at=wire.stamp(drained_at))))
    first, settled = service.timing
    return dict(admissions=gate.dispatched, cancelled=gate.cancelled, replies=service.responses - 1,
                input_tokens=400, first_ms=round(first / 1e6, 3), guest_settlement_ms=round(settled / 1e6, 3),
                queue_ms=seen["queue_ms"], service_ms=seen["service_ms"], settlement_ms=seen["local_settlement_ms"])


async def replacement(service, channel, forbid, restarted):
    """Keep the independent replacement alive but unable to generate until its final disposition."""
    current = service.window.settings
    async with service._listen(current.tls, current.address, current.port, current.source):
        announce(service, channel, restarted)
        probe_at = await wait_drain(service, original=False)
    authority(service)
    backend = service.backend
    run = private_record.external_id(backend.run_id)
    require(run not in forbid and trace.correlation(service._health_turn) not in forbid | {run}
            and service.accepted == service._drained == service.responses == 1
            and not service.gate.dispatched and not service.gate.uncertain and not backend.stats
            and service.observations.report(service)["covered"]
            and service.observations.matches({service._health_turn: [("health", "ok")]}), "unconfirmed_probe")
    await backend.check()
    authority(service)
    model_service.healthy(backend, service.peaks)
    checked = datetime.now(UTC)
    require(restarted <= probe_at <= checked, "nonmonotonic_probe")
    channel.emit(wire.frame(dict(replacement=run, correlation=service._health_turn, probe_at=wire.stamp(probe_at),
                                 checked_at=wire.stamp(checked), active=service.gate.active, queued=service.gate.depth,
                                 dispatches=service.gate.dispatched)))
    # The route is already closed. Do not issue any second probe or grant.
    async with asyncio.timeout(min(29, service.window.end - monotonic())):
        end = monotonic() + 29
        ack = wire.read(await channel.receive(("closed",), end), ("closed",))
        require(ack["closed"] is True, "unsettled")
    await backend.check()
    authority(service)
    model_service.healthy(backend, service.peaks)
    return dict(admissions=0, health=1, replies=0)


async def run(channel, *, previous=None, trial="K24"):
    """The operator supplies the original four distinct identifiers for replacement only."""
    original_role = previous is None
    if not original_role:
        require(type(previous) is tuple and len(previous) == len({trace.correlation(k) for k in previous}) == 4,
                "replacement_binding")
    config = settings(trial)
    control = qualification_case.read()
    watch = model_service.Watch()
    async with (live_endpoint.watch_authority(config, watch) as permission,
                metrics.monitor(required=True, active=watch.withdraw) as peaks):
        permission.verify()
        async with resident.resident(watch) as backend:
            permission.verify()
            require(not watch.held and watch.worker is backend, "authority_changed")
            _, folder, stamps = await asyncio.to_thread(settings, trial)
            require((folder, stamps) == config[1:], "configuration_changed")
            await backend.check()
            window = live_endpoint.Window(*config, monotonic() + 300)
            if original_role:
                service = interruption.InterruptedTrial(window, backend, peaks, control)
            else:
                require(private_record.external_id(backend.run_id) not in previous, "replacement_reused")
                service = interruption.ProbeOnly(window, backend, peaks, control, previous[0])
            private_record.runtime(window, backend.run_id)
            if original_role:
                result = await original(service, channel)
            else:
                result = await replacement(service, channel, set(previous), datetime.now(UTC))
            result.update(startup_ms=round(backend.startup_ns / 1e6, 3), load_ms=round(backend.load_ns / 1e6, 3))
            exiting = monotonic_ns()
        watch.worker = None
        result.update(shutdown_ms=round((monotonic_ns() - exiting) / 1e6, 3))
        permission.verify()
    require(not watch.held and not peaks.fault and not peaks.pressure and peaks.samples >= 2, "sampling_held")
    return dict(result, retired=True, resources=peaks.public())
