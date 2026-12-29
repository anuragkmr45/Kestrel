"""Local K24 command binding. No operator authority, network configuration or settlement API."""
import asyncio
from dataclasses import asdict, dataclass
from pathlib import Path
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
            run = backend.run_id
            rec = reservation.bind(run, binding.command)
            private_record.record(folder, "binding", UUID(reservation.attempt).hex, rec)
            private_record.record(folder, "reserved", run, rec)
        except BaseException:
            backend.withdraw()
            raise
        return binding

    def match(self, run, request, payload):
        context_limit.control(payload)
        if (type(request) is not gateway.Request or request.route != "POST /v1/chat/completions"
                or request.length != len(fixture.encode(payload))
                or request.key != self.reservation.correlation or external_id(run) != self.reservation.worker):
            raise fixture.Rejected("unavailable", 503)

    def records(self, run, raw, *, dispatched=False):
        names = [("binding", UUID(self.reservation.attempt).hex), ("reserved", run)]
        if dispatched:
            names.append(("dispatch", run))
        stamps = []
        for kind, key in names:
            path = self.folder / (kind + "-" + key + ".json")
            stamp, observed = private_endpoint._read(path)
            require(observed == raw, "binding_changed")
            stamps.append(stamp)
        return stamps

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


class ProbeOnly(live_endpoint.Qualification):
    """A distinct, newly observed replacement may receive only an authenticated probe."""
    def __init__(self, window, backend, peaks, control, original):
        require(external_id(backend.run_id) != trace.correlation(original), "replacement_required")
        super().__init__(window, backend, peaks, control)
        backend.dedicate(object())

    def decode(self, raw):
        raise fixture.Rejected("unavailable", 503)
