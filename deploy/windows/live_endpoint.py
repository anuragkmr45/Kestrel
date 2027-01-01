"""One paired K21 development request. No fallback, autonomous retry or public service."""
import argparse
import asyncio
from contextlib import asynccontextmanager, redirect_stdout
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import monotonic, monotonic_ns

from . import (fixture, gateway, identity_store, metrics, model_service, observations, pilot_gates, private_endpoint,
               private_record, qualification_case, r08_probe, resident, runtime_log, worker_pipe)
from .gpu_kit import require

READY = "K21 pairing window open for a single authorized projection."


@dataclass(frozen=True, repr=False)
class Window:
    settings: private_endpoint.Settings
    folder: Path
    expected: tuple[private_endpoint.FileStamp, ...]
    end: float
    epoch: int = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, "epoch", self.settings.identity.epoch)

    def verify(self):
        """Check before admission, after waiting, before reply and while idle."""
        private_endpoint.verify_files(self.folder, self.expected, model=True)
        self.settings.identity.check(self.epoch)
        require(monotonic() < self.end and datetime.now(timezone.utc) < self.settings.expires_at,
                "expired_window")


class Qualification(gateway.Gateway):
    def __init__(self, window, backend, peaks, control):
        require(type(backend) is worker_pipe.Backend, "model_worker_required")
        super().__init__(window.settings.identity, backend, waiting=0, timeout_ms=model_service.TIMEOUT * 1000,
                         client_scope=window.settings.client_scope)
        observations.Window(self, 256)
        self.window = window
        self.peaks = peaks
        self.control = fixture.encode(control)
        self.consumed = False
        self.validated = False
        self.generation_key = None
        self.baseline = len(backend.stats)
        self._challenge = None
        self._health_turn = None

    @staticmethod
    def _leaf(session):
        leaf = session.getpeercert(binary_form=True)
        return sha256(leaf).digest() if type(leaf) is bytes and 0 < len(leaf) <= 16384 else None

    def authorize(self, raw, session):
        # A rejected bearer cannot bind ClientScope, a request ID or a turn.
        # Compare only the local TLS leaf to subsequent, independently authorized calls.
        try:
            request = super().authorize(raw, session)
        except gateway.IncorrectBearer:
            if self.accepted == 1:
                self._challenge = self._leaf(session)
            raise
        if self._challenge is not None and self._challenge != self._leaf(session):
            self._challenge = None
        return request

    def check(self):
        self.window.verify()
        model_service.healthy(self.backend, self.peaks)
        require(self.gate.ready and self.accepted < 256, "withdrawn")

    def current(self, request):
        super().current(request)
        try:
            self.check()
        except (ValueError, OSError):
            self.gate.available(False)
            raise fixture.Rejected("unavailable", 503) from None

    def decode(self, raw):
        payload = super().decode(raw)
        if raw != self.control:
            raise fixture.Rejected("invalid_fields")
        return payload

    async def execute(self, request, reader, deadline):
        result = await super().execute(request, reader, deadline)
        if request.route == "GET /health" and self._health_turn is None:
            # An authenticated health result binds the first turn. Later probes cannot rebind it.
            self._health_turn = request.key
        return result

    def operation(self, request, payload, deadline):
        return self.backend.prepare(payload)

    def accepting(self):
        return not self.consumed and super().accepting()

    def prepare(self, request, payload, deadline):
        if self.consumed and not self.gate.active:
            raise fixture.Rejected("unavailable", 503)
        operation = self.operation(request, payload, deadline)

        async def once():
            if self.consumed:
                raise fixture.Rejected("unavailable", 503)
            self.consumed = True
            self.generation_key = request.key
            result = await operation()
            try:
                model_service.checked(payload, fixture.encode(result))
                model_service.last_stat(self.backend, self.baseline + 1, model_service.CONTROL_TOKENS)
            except ValueError:
                raise fixture.Rejected("unavailable", 503) from None
            self.validated = True
            return result

        return once

    def report(self):
        spans = self.traces.export()
        evidence = self.observations.report(self)
        require(not self.connections and not self.gate.active and not self.gate.depth
                and not evidence["reconciliation_required"] and (not self.accepted or evidence["covered"])
                and not self.traces.evicted and len(spans) == self.accepted
                and self.gate.dispatched <= 1, "incomplete_trace")
        ok = [s["stage"] for s in spans if s["outcome"] == "ok"]
        executions = [s for s in spans if s["stage"] == "execute" and s["outcome"] == "ok"]
        require(self.responses == len(ok) and all(s["correlation_id"] == self.generation_key
                                                 for s in executions), "incomplete_trace")
        sequence = (self._challenge is not None and self._drained == 3 and self.validated
                    and self.gate.dispatched == 1 and evidence["covered"]
                    and evidence["turns"] == 1 and self._health_turn == self.generation_key
                    and [(r.route, r.span.outcome) for r in self.observations.rows] ==
                    [("unattributed", "denied"), ("health", "ok"), ("execute", "ok")])
        return dict(requests=self.accepted, successes=self.responses, health=ok.count("health"),
                    control_sequence=sequence,
                    admission=metrics.incidents(self.gate),
                    replies=ok.count("execute"), dispatches=self.gate.dispatched,
                    denied=sum(s["outcome"] == "denied" for s in spans),
                    cancelled=self.gate.cancelled, validated=self.validated,
                    queue_ms=metrics.quantiles(row[0] for row in self.completed_ms),
                    service_ms=metrics.quantiles(row[1] for row in self.completed_ms),
                    engine=metrics.engine(list(self.backend.stats)[self.baseline:]))


class PairedTrial(Qualification):
    """Only the paired K21 listener requires the MAC-K21-003 prefix before generation."""

    def current(self, request):
        super().current(request)
        if request.route != "POST /v1/chat/completions":
            return
        rows = self.observations.rows
        # Check before reading the body, before dispatch and before sending the reply.
        # A concurrent arrival invalidates the experiment. Keep all prior observations.
        if not (self.accepted == len(rows) == 3 and self._drained == 2
                and self._challenge is not None and self._health_turn == request.key
                and rows[2] is request.observation and rows[2].turn == request.key
                and all(r.valid() for r in rows[:2])
                and rows[0].turn is None and rows[0].span.outcome == "denied"
                and rows[1].route == "health" and rows[1].turn == request.key and rows[1].span.outcome == "ok"):
            self.gate.available(False)
            raise fixture.Rejected("unavailable", 503)


async def monitor(service):
    """Never queue diagnostics behind a model operation. Keep expiry and withdrawal responsive."""
    heartbeat = None
    next_check = monotonic() + 5
    try:
        while monotonic() < service.window.end:
            service.check()
            if heartbeat is not None and heartbeat.done():
                await heartbeat
                heartbeat = None
            if service.consumed and not service.connections and not service.gate.active:
                break
            if heartbeat is None and not service.gate.active and monotonic() >= next_check:
                heartbeat = asyncio.create_task(service.backend.check())
                next_check = monotonic() + 5
            await asyncio.sleep(min(0.2, max(0, service.window.end - monotonic())))
    finally:
        if heartbeat is not None:
            if not heartbeat.done():
                heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)


def configuration():
    pilot_gates.check("K21")
    settings, folder, expected = private_endpoint.configured(model=True)
    require(not (folder / "stop").exists(), "operator_stop")
    return settings, folder, expected


async def pair(backend, peaks, control, initial, seconds, *, ready=None):
    """Recheck source and ACLs after loading. No identity file may change during startup."""
    settings, folder, stamps = initial
    _, current_folder, current_stamps = await asyncio.to_thread(configuration)
    require(current_folder == folder and current_stamps == stamps, "configuration_changed")
    await backend.check()
    window = Window(settings, folder, stamps, monotonic() + seconds)
    service = PairedTrial(window, backend, peaks, control)
    service.check()
    private_record.runtime(window, backend.run_id)
    service.check()
    async with service._listen(settings.tls, settings.address, settings.port, settings.source):
        service.check()
        if ready is not None:
            ready()
        await monitor(service)
    await backend.check()
    model_service.healthy(backend, peaks)
    report = service.report()
    if report["replies"]:
        private_record.span(folder, backend.run_id, service.traces.export(), service.generation_key)
        try:
            window.verify()
        except (ValueError, OSError):
            # Delivery was observed. Never turn a retired identity into a pass
            # or erase the settled dispatch to make another attempt possible.
            report["control_sequence"] = False
    return report


@asynccontextmanager
async def watch_authority(initial, watch):
    """Withdraw even while a file check or engine startup is still outstanding."""
    window = Window(*initial, monotonic() + private_endpoint.PAIRING_SECONDS)
    window.verify()

    async def poll():
        while not watch.held:
            await asyncio.sleep(.2)
            try:
                window.verify()
            except Exception:
                watch.withdraw()
                return

    task = asyncio.create_task(poll())
    try:
        yield window
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def serve(seconds, *, ready=None):
    require(type(seconds) is int and 1 <= seconds <= 300, "bounded_window")
    private = configuration()
    control = qualification_case.read()
    contexts = r08_probe.credentials()
    watch = model_service.Watch()
    start = monotonic_ns()
    async with (watch_authority(private, watch) as authority,
                metrics.monitor(required=True, active=watch.withdraw) as peaks):
        authority.verify()
        async with resident.resident(watch) as backend:
            authority.verify()
            require(type(backend) is worker_pipe.Backend and not watch.held, "launch_pressure")
            local = await model_service.check_local(backend, control, contexts, peaks)
            require(not watch.held and peaks.samples >= 2, "insufficient_monitoring")
            authority.verify()
            paired = await pair(backend, peaks, control, private, seconds, ready=ready)
            await backend.check()
            memory = backend.memory
            startup, load = backend.startup_ns, backend.load_ns
            closing = monotonic_ns()
        watch.worker = None
        stopped = monotonic_ns()
    require(not watch.held and not peaks.pressure and not peaks.fault, "unsafe_measurements")
    return dict(local=local, paired=paired, resources=peaks.public(), guest_memory=memory, retired=True,
                startup_ms=round(startup / 1e6, 3), worker_load_ms=round(load / 1e6, 3),
                shutdown_ms=round((stopped - closing) / 1e6, 3), total_ms=round((stopped - start) / 1e6, 3))


def supervised(seconds):
    """Reserve the CLI pipe for one post-bind signal and a settled report."""
    channel = sys.stdout
    signalled = False

    def signal():
        nonlocal signalled
        require(not signalled, "duplicate_ready")
        signalled = True
        print(READY, file=channel, flush=True)

    with open(os.devnull, "w", encoding="utf8") as sink, redirect_stdout(sink):
        report = asyncio.run(serve(seconds, ready=signal))
    require(signalled, "missing_ready")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inventory", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--serve-seconds", type=int)
    args = parser.parse_args()
    if args.inventory:
        print(json.dumps(identity_store.inventory(model=True), sort_keys=True))
    elif args.check:
        configuration()
        qualification_case.read()
        print("Private K21 settings and projection checked. No listener or model started.")
    elif args.serve_seconds is not None:
        with runtime_log.measure("model_pair"):
            report = supervised(args.serve_seconds)
            print(json.dumps(report, allow_nan=False, sort_keys=True))
            counts = report["paired"]
            require(counts["control_sequence"] and counts["health"] and counts["denied"] and counts["validated"]
                    and counts["dispatches"] == counts["replies"] == 1, "missing_paired_controls")
    else:
        print("K21 disabled. No identity, listener or model accessed.")


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        raise SystemExit("K21 pairing held. Check evidence, retirement and the Mac reservation before retry.") from None
