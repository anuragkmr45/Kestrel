"""Local K24 command binding. No operator authority, network configuration or settlement API."""
import asyncio
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from uuid import UUID, uuid4

from . import (context_limit, fixture, gateway, live_endpoint, private_endpoint, private_record, stage_model,
               trace, worker_pipe)
from .gpu_kit import require
from .private_record import external_id


@dataclass(frozen=True, repr=False)
class Reservation:
    """From the independent operator channel only. No lease, tenant, body or credentials here."""
    attempt: str
    correlation: str
    ordinal: int
    worker: str
    revision: str

    @classmethod
    def from_operator(cls, raw):
        require(type(raw) is bytes and 0 < len(raw) <= 512, "reservation_size")
        data = fixture.decode(raw, 512)
        require(set(data) == {"attempt", "correlation", "ordinal", "worker", "revision"}
                and type(data["ordinal"]) is int and data["ordinal"] == 2, "reservation_shape")
        reservation = cls(**data)
        require(fixture.encode(asdict(reservation)) == raw, "reservation_order")
        return reservation

    def bind(self, current_run, command):
        for key in (self.attempt, self.correlation, self.worker):
            trace.correlation(key)
        require(type(self.ordinal) is int and 1 <= self.ordinal <= 6
                and self.worker == external_id(current_run) and self.revision == stage_model.PIN["revision"]
                and len({self.attempt, self.correlation, self.worker, external_id(command)}) == 4,
                "unbound_admission")
        return dict(asdict(self), command=external_id(command))


@dataclass(frozen=True, repr=False)
class Binding:
    """Durably reserve the challenge and the run separately. Partial records are holds."""
    folder: Path
    reservation: Reservation
    command: str

    @classmethod
    def dedicate(cls, folder, backend, reservation):
        require(type(backend) is worker_pipe.Backend and type(reservation) is Reservation, "invalid_binding")
        binding = cls(folder, reservation, uuid4().hex)
        backend.dedicate(binding)
        try:
            binding.persist(backend.run_id)
        except BaseException:
            backend.withdraw()
            raise
        return binding

    def persist(self, run):
        rec = self.reservation.bind(run, self.command)
        private_record.record(self.folder, "binding", UUID(self.reservation.attempt).hex, rec)
        private_record.record(self.folder, "reserved", run, rec)

    def match(self, run, request, payload):
        context_limit.control(payload)
        if (type(request) is not gateway.Request or request.route != "POST /v1/chat/completions"
                or request.length != len(fixture.encode(payload))
                or request.key != self.reservation.correlation or external_id(run) != self.reservation.worker):
            raise fixture.Rejected("unavailable", 503)

    def observations(self, run, raw, *, dispatched=False):
        names = [("binding", UUID(self.reservation.attempt).hex), ("reserved", run)]
        if dispatched:
            names.append(("dispatch", run))
        observations = []
        for kind, key in names:
            path = self.folder / (kind + "-" + key + ".json")
            stamp, observed = private_endpoint._read(path)
            require(observed == raw, "binding_changed")
            observations.append((stamp, observed))
        return observations

    def records(self, run, raw, *, dispatched=False):
        return [stamp for stamp, _ in self.observations(run, raw, dispatched=dispatched)]

    def commit(self, run):
        record = self.reservation.bind(run, self.command)
        before = self.records(run, fixture.encode(record))
        # This means possibly dispatched, never proof of execution or retirement.
        private_record.record(self.folder, "dispatch", run, record)
        return before

    async def consume(self, run, request, payload):
        self.match(run, request, payload)
        before = await asyncio.to_thread(self.commit, run)
        self.match(run, request, payload)
        # The durable write can block. Check both original reservations and the
        # marker after resumption, before the final identity and deadline checks.
        raw = fixture.encode(self.reservation.bind(run, self.command))
        after = self.records(run, raw, dispatched=True)
        require(before == after[:2], "binding_replaced")
        return self.command


class OneCommand(live_endpoint.Qualification):
    """Operator-only construction after independent prebinding. No reservation over HTTP."""
    def __init__(self, window, backend, peaks, control, binding):
        require(type(binding) is Binding and binding.folder == window.folder, "binding_required")
        binding.reservation.bind(backend.run_id, binding.command)
        context_limit.control(control)
        super().__init__(window, backend, peaks, control)
        self.binding = binding

    def operation(self, request, payload, deadline):
        return self.backend.bound(self.binding, payload, request, deadline, self.current)


class ProbeFirst(live_endpoint.Qualification):
    """MAC-K24-007. Only the operator can bind and confirm after the original health exchange."""
    def __init__(self, window, backend, peaks, control):
        context_limit.control(control)
        super().__init__(window, backend, peaks, control)
        self.run = backend.run_id
        external_id(self.run)
        self.binding = self.stamps = self.cutoff = None
        self.claimed = self.confirmed = False
        backend.dedicate(self)  # Disable every unbound command before listening.

    def _probe(self):
        self.check()
        if self.client_scope is not None:
            self.client_scope.check()
        rows = self.observations.rows
        require(self.accepted == self._drained == self.responses == len(rows) == 1 and not self.connections
                and not self.gate.active and not self.gate.dispatched and not self.consumed
                and self.backend.run_id == self.run and rows[0].valid()
                and rows[0].route == "health" and rows[0].span.outcome == "ok"
                and rows[0].turn == self._health_turn, "probe_required")
        return trace.correlation(self._health_turn)

    def _held(self):
        self.confirmed = False
        self.gate.available(False)
        self.backend.withdraw()

    def _claims(self):
        require(self.binding is not None and self.backend.run_id == self.run
                and monotonic() < self.cutoff, "reservation_expired")
        raw = fixture.encode(self.binding.reservation.bind(self.run, self.binding.command))
        observed = self.binding.observations(self.run, raw)
        stamps = [stamp for stamp, _ in observed]
        if self.stamps is None:
            self.stamps = stamps
        require(self.stamps == stamps, "binding_replaced")
        return tuple(data for _, data in observed)

    async def prebind(self, raw, cutoff):
        """Operator call only. Return both exact observations. A lost result keeps all claims."""
        try:
            require(not self.claimed, "already_claimed")
            self.claimed = True
            turn = self._probe()
            require(type(cutoff) in (float, int) and monotonic() < cutoff <= self.window.end, "bad_deadline")
            self.cutoff = cutoff
            reservation = Reservation.from_operator(raw)
            require(reservation.correlation == turn, "probe_changed")
            self.binding = Binding(self.window.folder, reservation, uuid4().hex)
            await asyncio.to_thread(self.binding.persist, self.run)
            self._probe()
            return self._claims()
        except BaseException:
            self._held()
            raise

    def confirm(self, witnessed):
        """A separate authenticated operator must compare both records and recheck the original lease first."""
        try:
            self._probe()
            require(not self.confirmed and self.stamps is not None, "confirmation")
            self._claims()
            require(trace.correlation(witnessed) == external_id(self.binding.command), "wrong_command")
            self.confirmed = True
        except BaseException:
            self._held()
            raise

    def current(self, request):
        super().current(request)
        if self.accepted == 1 and request.route == "GET /health" and not self.claimed:
            return
        if (self.confirmed and self.accepted == 2 and self._drained == 1
                and request.route == "POST /v1/chat/completions" and request.key == self._health_turn
                and self.backend.run_id == self.run and monotonic() < self.cutoff):
            return
        self.gate.available(False)
        raise fixture.Rejected("unavailable", 503)

    def operation(self, request, payload, deadline):
        return self.backend.bound(self, payload, request, min(deadline, self.cutoff), self.current)

    def match(self, run, request, payload):
        try:
            self.current(request)
            require(self.confirmed and run == self.run, "unconfirmed_command")
            self._claims()
            self.binding.match(run, request, payload)
        except (OSError, ValueError):
            self._held()
            raise fixture.Rejected("unavailable", 503) from None

    async def consume(self, run, request, payload):
        self.match(run, request, payload)
        command = await self.binding.consume(run, request, payload)
        self.match(run, request, payload)
        return command


class InterruptedTrial(ProbeFirst):
    """A single prebound interrupted execution. No data or normal reply can reach the caller."""

    def __init__(self, window, backend, peaks, control):
        super().__init__(window, backend, peaks, control)
        self.admitted_at = self.withdrawn_at = self.timing = self.dispatch = None

    async def consume(self, run, request, payload):
        key = await super().consume(run, request, payload)
        raw = fixture.encode(self.binding.reservation.bind(run, key))
        self.dispatch = self.binding.records(run, raw, dispatched=True)
        require(self.dispatch[:2] == self.stamps, "binding_replaced")
        return key

    def _admitted(self, key):
        require(self.admitted_at is None and self.binding.command == key
                and self.gate.running == self.gate.dispatched == 1, "admission_changed")
        self.admitted_at = datetime.now(UTC)

    def operation(self, request, payload, deadline):
        self.match(self.run, request, payload)

        async def interrupt():
            try:
                self.timing = await self.backend.interrupt(
                    self, payload, request, min(deadline, self.cutoff), self.current, self._admitted)
            finally:
                self.gate.available(False)
                self.withdrawn_at = datetime.now(UTC)
            # Gate cancellation closes this single HTTP exchange without an answer.
            # The Mac must keep its original admission until independent settlement.
            raise asyncio.CancelledError

        return interrupt

    def drained(self):
        """Only after the original listener has closed. No authority to settle the Mac slot."""
        self.window.verify()
        if self.client_scope is not None:
            self.client_scope.check()
        seen = self.observations.report(self)
        require(self.timing is not None and self.admitted_at is not None
                and self.admitted_at <= self.withdrawn_at <= datetime.now(UTC)
                and not self.gate.ready and not self.backend.started and not self.backend.stats
                and self.backend.run_id == self.run and not self.validated and self.confirmed and self.consumed
                and self.generation_key == self._health_turn == self.binding.reservation.correlation
                and seen["covered"] and not seen["reconciliation_required"] and seen["local_idle"]
                and self.responses == self._drained == self.gate.dispatched == self.gate.cancelled == 1
                and self.accepted == 2 and seen["failed_dispatch"] == 1
                and self.observations.matches({self._health_turn: [("health", "ok"), ("execute", "cancelled")]}),
                "interruption_unconfirmed")
        canonical = fixture.encode(self.binding.reservation.bind(self.run, self.binding.command))
        stamps = self.binding.records(self.run, canonical, dispatched=True)
        require(stamps == self.dispatch and stamps[:2] == self.stamps, "binding_replaced")
        return seen


class ProbeOnly(live_endpoint.Qualification):
    """A distinct, newly observed replacement may receive only an authenticated probe."""
    def __init__(self, window, backend, peaks, control, original):
        require(external_id(backend.run_id) != trace.correlation(original), "replacement_required")
        super().__init__(window, backend, peaks, control)
        backend.dedicate(object())

    def current(self, request):
        super().current(request)
        if self.accepted != 1 or request.route != "GET /health":
            self.gate.available(False)
            raise fixture.Rejected("unavailable", 503)

    def decode(self, raw):
        raise fixture.Rejected("unavailable", 503)
