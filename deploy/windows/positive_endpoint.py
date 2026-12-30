"""Authenticated serial model sessions. No public launcher or automatic activation."""
import asyncio
from datetime import UTC, datetime
from time import monotonic, monotonic_ns

from . import (comparison_record, dynamic_plan, fixture, gateway, human_profile, interactive_record,
               live_endpoint, metrics,
               model_service, observations,
               period_cases, pilot_gates, positive_cases as cases, positive_review as review,
               private_endpoint, private_record, proposal, qualification_case, resident, runtime_worker,
               termination_record as wire, worker_pipe)
from .gpu_kit import require


class Waves:
    """Only the authenticated model wave of each K36 group. Mac owns the full browser measurements."""
    def __init__(self, peaks):
        self.peaks = peaks
        self.current = None
        self.rows = []
        self.issued = 0
        self.running = 0
        self.waiting = 0

    def begin(self, position):
        if self.current is None:
            require(len(self.rows) < len(review.SERIES) and position == self.issued,
                    "stage_order")
            self.running = self.waiting = 0
            self.current = self.peaks.begin_interval()

    def observe(self, gate):
        require(self.current is not None and gate.running == 1 and gate.depth == 0, "load_concurrency")
        self.running = max(self.running, gate.running)
        self.waiting = max(self.waiting, gate.depth)
        self.issued += 1

    def finish(self, drained, *, stop=False):
        if self.current is None:
            return True
        users = review.SERIES[len(self.rows)]
        end = sum(review.SERIES[:len(self.rows) + 1])
        if not stop and drained < 2 * end:
            return True
        at = monotonic_ns()
        self.peaks.end_interval(self.current)
        complete = not stop and drained == 2 * end and self.issued == end
        report = self.current.stage_report(at)
        self.rows.append(dict(users=users, complete=complete, peak_running=self.running,
                              peak_waiting=self.waiting, **report))
        self.current = None
        return complete and report["covered"] and report["full_cpu_intervals"] > 0


class InteractiveSession:
    """One bounded proof window, without any expected input, measured length or plan."""
    def __init__(self, end):
        self.cutoff = min(monotonic() + human_profile.INPUT_SECONDS, end - 60)
        self.finish_by = min(self.cutoff + model_service.TIMEOUT, end - 45)
        self.accepted = 0
        self.pending = None

    def available(self):
        return self.accepted < dynamic_plan.LIMIT and monotonic() < self.cutoff

    def bind(self, payload, position):
        if not self.available() or position != self.accepted or self.pending is not None:
            raise fixture.Rejected("unavailable", 503)
        dynamic_plan.parse(payload)
        self.pending = position
        # Only the isolated worker owns the tokenizer. Its measured counters bind the response.
        return None

    def confirm(self, position, decision):
        # The submission cutoff is not a credential extension. An already admitted generation
        # may drain within its original timeout. Window.verify still checks authority on reply.
        if (position != self.accepted or position != self.pending or self.accepted >= dynamic_plan.LIMIT
                or monotonic() >= self.finish_by or not decision):
            raise fixture.Rejected("unavailable", 503)
        self.pending = None
        self.accepted += 1


class Comparison(gateway.Gateway):
    """One distinct, ordered health and model admission per turn."""

    def __init__(self, window, backend, peaks, raw, *, trial="K25"):
        self.dynamic = trial in ("DYNAMIC", "PERSONAL")
        kind = worker_pipe.Interactive if self.dynamic else worker_pipe.Backend
        require(type(backend) is kind and not backend.stats and not backend.stats_dropped, "fresh_worker")
        require(trial in ("K25", "K32", "K36", "HUMAN", "DYNAMIC", "PERSONAL"), "comparison_scope")
        self.trial = trial
        self.waves = Waves(peaks) if trial == "K36" else None
        self.human = human_profile.Session(window.end) if trial == "HUMAN" else None
        if self.dynamic:
            self.human = InteractiveSession(window.end)
        if self.human:
            require(raw is None, "no_frozen_inputs")
            self.count = dynamic_plan.LIMIT if self.dynamic else human_profile.LIMIT
            self.controls = self.rendered = ()
        else:
            if trial in ("K32", "K36"):
                count = review.POSITIONS if trial == "K36" else 1
                controls = [qualification_case.validate(raw, "adapter")] * count
                self.rendered = (400,) * count
                raw = raw * count
            else:
                controls = cases.packets(raw)
                self.rendered = cases.RENDERED
            self.count = len(self.rendered)
            require(len(controls) == self.count, "frozen_count")
            require(b"".join(fixture.encode(packet) + b"\n" for packet in controls) == raw, "frozen_input")
            self.controls = tuple(raw.splitlines())
        super().__init__(window.settings.identity, backend, waiting=0, timeout_ms=model_service.TIMEOUT * 1000,
                         client_scope=window.settings.client_scope)
        observations.Window(self, 2 * self.count)
        self.window, self.peaks = window, peaks
        self.run = backend.run_id
        self.journal = interactive_record.Journal(window.folder, self.run) if self.dynamic else None
        self.keys = []
        self.validated = []
        self.generated = set()
        self.token_mismatches = 0
        self.stopped = False

    def verify(self):
        self.window.verify()
        model_service.healthy(self.backend, self.peaks)
        require(self.backend.run_id == self.run and not self.backend.stats_dropped, "worker_changed")

    def freeze(self):
        self.stopped = True
        self.gate.available(False)

    def current(self, request):
        super().current(request)
        item = request.observation
        try:
            self.verify()
            expected = self._drained + 1
            require(not self.stopped and self.gate.ready and len(self.connections) == 1
                    and item is not None and item.arrival == self.accepted == expected <= 2 * self.count
                    and self.responses == self._drained, "order_changed")
            position = (expected - 1) // 2
            require(len(self.keys) == position + 1 and request.key == self.keys[position]
                    and request.route == ("GET /health" if expected % 2 else "POST /v1/chat/completions"),
                    "turn_mismatch")
        except (OSError, ValueError):
            self.freeze()
            raise fixture.Rejected("unavailable", 503) from None

    async def execute(self, request, reader, deadline):
        if self.human and not self.human.available():
            self.freeze()
            raise fixture.Rejected("unavailable", 503)
        if self._drained % 2 == 0:
            if (request.route != "GET /health" or request.key in self.keys or len(self.keys) >= self.count
                    or len(self.keys) != self._drained // 2 or len(self.validated) != len(self.keys)
                    or not all(self.validated)):
                self.freeze()
                raise fixture.Rejected("unavailable", 503)
            if self.waves:
                self.waves.begin(len(self.keys))
            self.keys.append(request.key)
        return await super().execute(request, reader, deadline)

    async def handle(self, reader, writer):
        index = len(self.observations.rows)
        try:
            await super().handle(reader, writer)
        finally:
            if self.journal is not None:
                try:
                    self.journal.finish(self, self.observations.rows[index])
                except (IndexError, OSError, ValueError):
                    self.journal.held = True
                if self.journal.held:
                    self.freeze()
            # A denied or disconnected caller cannot reopen the same position.
            if self._drained != self.accepted or self.responses != self.accepted:
                self.freeze()
            if self.waves and not self.waves.finish(self._drained, stop=self.stopped):
                self.freeze()

    def decode(self, raw):
        position = self._drained // 2
        if self.human:
            payload = super().decode(raw)
            if not self.dynamic and fixture.encode(payload) != raw:
                raise fixture.Rejected("invalid_fields")
            return payload
        if position >= self.count or raw != self.controls[position]:
            raise fixture.Rejected("invalid_fields")
        return super().decode(raw)

    def prepare(self, request, payload, deadline):
        position = self._drained // 2
        if (self._drained % 2 != 1 or position in self.generated or position != len(self.validated)
                or not all(self.validated) or len(self.keys) != position + 1
                or request.key != self.keys[position]
                or (not self.human and fixture.encode(payload) != self.controls[position])):
            self.freeze()
            raise fixture.Rejected("unavailable", 503)
        expected = self.human.bind(payload, position) if self.human else self.rendered[position]
        action = self.backend.prepare(payload)

        async def once():
            self.current(request)
            if position in self.generated or (self.human and not self.human.available()):
                self.freeze()
                raise fixture.Rejected("unavailable", 503)
            if self.waves:
                self.waves.observe(self.gate)
            if self.journal is not None:
                try:
                    self.journal.reserve(position, request.key)
                except ValueError:
                    # This rejection precedes the worker call. Later failures stay uncertain.
                    self.freeze()
                    raise fixture.Rejected("unavailable", 503) from None
            self.generated.add(position)
            answer = await action()
            # A completed command with a different measured input must withhold its answer.
            # Missing or invalid engine evidence remains an uncertain operation.
            if self.dynamic:
                decision = dynamic_plan.verify(payload, answer, self.backend.stats[-1])
                expected_tokens = answer["usage"]["prompt_tokens"]
            else:
                expected_tokens = expected
            if (len(self.backend.stats) == position + 1 and not self.backend.stats_dropped
                    and self.backend.stats[-1]["valid"] is True
                    and self.backend.stats[-1]["input_tokens"] != expected_tokens):
                self.token_mismatches += 1
                self.freeze()
                raise fixture.Rejected("unavailable", 503)
            model_service.last_stat(self.backend, position + 1, expected_tokens)
            if not self.dynamic:
                decision = proposal.verify(payload, answer)
            if self.journal is not None:
                self.journal.generated(position, request.key, payload, decision, self.backend.stats[-1])
            if self.human:
                self.human.confirm(position, decision)
                correct = True
            elif self.trial in ("K32", "K36"):
                correct = qualification_case.assess(decision)
            else:
                context = proposal.servable(payload)
                correct = (decision["period"] == period_cases.calendar(cases.year(context["request"]))
                           and not decision["changes"] and not decision["dimensions"])
            self.validated.append(correct)
            # A legal but incorrect proposal remains a model observation. Mac owns the independent score.
            return answer

        return once

    def summary(self, comparison):
        counts = self.observations.report(self)
        observed = self.backend.stats
        require(counts["local_idle"] and len(observed) <= self.count and not self.backend.stats_dropped,
                "unsettled")
        # Keep per-position times across a held prefix. Missing timings have no zero substitute.
        serving = [r for r in self.observations.rows if r.service_ms is not None]
        require(len(serving) == self.gate.dispatched and len(serving) <= self.count, "dispatch_measurement")
        timings = [[round(t * 1000) if t is not None else None
                    for t in (r.wait_ms, r.service_ms, r.settled_ms)] for r in serving]
        if self.waves:
            self.waves.finish(self._drained, stop=True)
        return dict(**({"waves": self.waves.rows} if self.waves else {}),
                    intervals=timings, engine_us=[[round(v["first_ns"] / 1000), round(v["total_ns"] / 1000)]
                                                 for v in observed],
                    transport={k: comparison[k] for k in comparison_record.CLOSE} if comparison else None,
                    token_mismatches=self.token_mismatches, invalid_inputs=self.backend.invalid_inputs, invalid_outputs=self.backend.invalid_outputs,
                    unavailable=self.backend.unavailable, measured=len(observed), dispatches=self.gate.dispatched,
                    validated=len(self.validated), matches=sum(self.validated), health=len(self.keys),
                    positions=list(self.validated), active=self.gate.active, queued=self.gate.depth,
                    queue_ms=counts["queue_ms"], service_ms=counts["service_ms"],
                    settlement_ms=counts["local_settlement_ms"], engine=metrics.engine(observed),
                    tokens=[[v["input_tokens"], v["output_tokens"]] for v in observed])


def settings(trial):
    require(trial in ("K25", "K32", "K36", "HUMAN", "DYNAMIC", "PERSONAL"), "comparison_scope")
    if trial in ("HUMAN", "DYNAMIC", "PERSONAL"):
        pilot_gates.human()
    else:
        pilot_gates.check(trial)
    return private_endpoint.configured(model=True, trial=trial)


def authority(service):
    service.verify()
    # No client leaf exists before the first successful TLS authentication.
    # The gateway still requires a bound profile on every request and before every reply.
    if service.client_scope is not None and (service.keys or service.client_scope.leaf is not None):
        service.client_scope.check()
    require(not service.peaks.pressure and not service.peaks.fault, "sampling_held")


async def await_comparison(service, channel):
    """Drain the final exchange before releasing any comparison. Missing replies carry no credit."""
    deadline = service.window.end
    receive = asyncio.create_task(channel.receipts(deadline))
    heartbeat = monotonic() + 4

    async def tick():
        nonlocal heartbeat
        authority(service)
        require(monotonic() < deadline, "comparison_deadline")
        if monotonic() >= heartbeat and not service.gate.active:
            await service.backend.check()
            heartbeat = monotonic() + 4
        await asyncio.wait((receive,), timeout=.04)

    try:
        config = service.window.settings
        async with service._listen(config.tls, config.address, config.port, config.source):
            authority(service)
            sampler = dynamic_plan.MASK if service.dynamic else runtime_worker.ANNUAL_MASK
            channel.emit(wire.frame(dict(ready=True, run_id=private_record.external_id(service.run),
                                         sampler_sha256=sampler)))
            while not receive.done():
                cutoff = service.human and not service.human.available()
                if not service.connections and (service.stopped or service.accepted >= 2 * service.count or cutoff):
                    break
                await tick()
        while not receive.done():
            await tick()
        authority(service)
        return receive.result()
    finally:
        if not receive.done():
            receive.cancel()
        await asyncio.gather(receive, return_exceptions=True)


async def paired(service, channel):
    raw = await await_comparison(service, channel)
    matched = False
    comparison = close = None
    try:
        if raw is not None:
            comparison, close = comparison_record.compare(service, service.run, raw)
    finally:
        if service.journal is not None:
            service.journal.reconcile(service, comparison, eligible=close is not None)
    observed = service.summary(comparison)
    authority(service)
    if close is not None:
        # The independent transport receipt has no authority to upgrade the analytical score.
        channel.emit(close)
        receipt = await channel.settlement(min(service.window.end, monotonic() + 95))
        matched = receipt is True
    else:
        channel.emit(wire.frame(dict(held=True)))
    await service.backend.check()
    authority(service)
    complete = comparison is not None and comparison["transport_complete"]
    return dict(observed, closed=matched, held=not (matched and complete))


async def run(channel, *, trial="K25"):
    """Entry only from an independent restricted operator. Neither CLI nor provisioner."""
    config = settings(trial)
    if trial in ("HUMAN", "DYNAMIC", "PERSONAL"):
        raw = None
    elif trial in ("K32", "K36"):
        raw = fixture.encode(qualification_case.read()) + b"\n"
    else:
        raw = cases.read()
    watch = model_service.Watch()
    async with (live_endpoint.watch_authority(config, watch) as permission,
                metrics.monitor(required=True, active=watch.withdraw) as peaks):
        permission.verify()
        options = {"dynamic": True} if trial in ("DYNAMIC", "PERSONAL") else {}
        async with resident.resident(watch, **options) as backend:
            permission.verify()
            require(not watch.held and watch.worker is backend, "authority_changed")
            _, folder, stamps = await asyncio.to_thread(settings, trial)
            require((folder, stamps) == config[1:], "configuration_changed")
            await backend.check()
            duration, reserve = (450, 490) if trial in ("K36", "HUMAN", "DYNAMIC", "PERSONAL") else (300, 365)
            window = live_endpoint.Window(*config, monotonic() + duration)
            require((window.settings.expires_at - datetime.now(UTC)).total_seconds() > reserve,
                    "insufficient_listener_time")
            service = Comparison(window, backend, peaks, raw, trial=trial)
            private_record.runtime(window, backend.run_id)
            result = await paired(service, channel)
            result.update(startup_ms=round(backend.startup_ns / 1e6, 3), load_ms=round(backend.load_ns / 1e6, 3))
            exiting = monotonic_ns()
        watch.worker = None
        result.update(shutdown_ms=round((monotonic_ns() - exiting) / 1e6, 3))
        permission.verify()
    require(not watch.held and not peaks.fault and not peaks.pressure and peaks.samples >= 2, "sampling_held")
    return dict(result, retired=True, resources=peaks.public())
