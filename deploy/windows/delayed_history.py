"""R09 local delivery checks. The synthetic authority is a test input, never an application permission."""
import argparse
import asyncio
from dataclasses import dataclass, field, replace
import json
import secrets
from time import monotonic_ns
from uuid import uuid4

from . import (fixture, gateway, history_budget, loopback_client, metrics, model_service, observations,
               pilot_gates, proposal, qualification_case, r08_probe, resident, runtime_log, worker_pipe)
from .gpu_kit import require


@dataclass(frozen=True)
class Ticket:
    """Simulate the receiver's version fence. No tenant, catalogue or grant leaves the application."""
    branch: int
    version: int
    epoch: int = 1
    current: bool = True
    lease: int = 1
    principal: int = 1
    scope: int = 1
    snapshot: int = 1
    deadline_ns: int = field(default_factory=lambda: monotonic_ns() + model_service.TIMEOUT * 10**9)

    def __post_init__(self):
        require(type(self.current) is bool and type(self.version) is int and self.version >= 0
                and all(type(n) is int and n > 0 for n in (self.epoch, self.branch, self.principal, self.scope,
                                                            self.snapshot, self.lease, self.deadline_ns)), "ticket")

    def valid(self):
        return self.current and monotonic_ns() < self.deadline_ns


# The first two use the identical year correction under the two MAC-R09-004 outcomes.
# The remaining three reuse the independently tokenized MAC-R09-003 schedule.
CASES = (("fork", None, 400, True), ("regrant", None, 400, False),
         ("advance", "saved", 470, False), ("receipt_lost", "recalled", 470, False),
         ("fresh", "withdrawn", 389, True))


def packet(control, name):
    base = proposal.servable(control)
    require(base["state"]["excluded"] == ["e8"] and base["state"]["year"] == 2025
            and base["editable"] == ["period"], "seed")
    if name is None:
        return control, 1
    head, saved = history_budget.SCHEDULE[name]
    cues = [dict(source=n, topic="annual") for n in history_budget.cited(head, saved)]
    data = dict(base, summary=fixture.encode(cues).decode() if cues else "")
    payload = proposal.request(data)
    require(proposal.servable(payload) == data and proposal.summary(data["summary"]) == cues, "changed_state")
    return payload, head


class Delivery:
    """Pause a real validated response before the gateway can release it, with no concurrent generation."""
    def __init__(self, backend):
        self.backend = backend
        self.pending = None
        self.sent = self.held = self.refused = self.child_denials = 0

    def expect(self, payload, ticket):
        require(self.pending is None and type(ticket) is Ticket and ticket.valid(), "prior_turn")
        self.pending = fixture.encode(payload)
        self.admitted = self.current = ticket
        self.produced = asyncio.Event()
        self.release = asyncio.Event()
        self.validated = False

    def prepare(self, payload):
        if self.pending is None:
            try:
                self.backend.prepare(payload)
            except fixture.Rejected:
                self.refused += 1
                raise
            raise ValueError("unexpected_restoration")
        require(fixture.encode(payload) == self.pending and self.live(self.current), "wrong_admission")
        action = self.backend.prepare(payload)

        async def deferred():
            value = await action()
            try:
                model_service.checked(payload, fixture.encode(value))
            except ValueError:
                # A completed but wrong delta is a refusal. Never convert an engine failure to this path.
                raise fixture.Rejected("unavailable", 503) from None
            self.produced.set()
            await self.release.wait()
            return value

        return deferred

    def live(self, recipient):
        return self.pending is not None and recipient == self.admitted and recipient.valid()

    def validate(self, payload, result):
        require(not self.validated and self.produced.is_set() and self.release.is_set()
                and fixture.encode(payload) == self.pending
                and self.backend.validate(payload, result) is True, "invalid_review")
        self.validated = True
        allowed = self.live(self.current)
        self.pending = None
        if not allowed:
            self.held += 1
            return False
        self.sent += 1
        return True

    def change(self, action):
        require(self.produced.is_set() and not self.release.is_set(), "out_of_order")
        previous = self.admitted
        if action in ("fork", "regrant"):
            child = replace(previous, branch=2, version=0)
            require(not self.live(child), "wrong_child")
            self.child_denials += 1
            if action == "regrant":
                self.current = replace(previous, current=False, epoch=previous.epoch + 1)
                require(not self.live(self.current), "still_current")
                self.current = replace(self.current, current=True, epoch=self.current.epoch + 1)
        elif action == "advance":
            self.current = replace(previous, version=previous.version + 1)
        elif action == "receipt_lost":
            self.current = replace(previous, current=False)
        else:
            require(action == "fresh", "unknown_step")


async def delayed(review, action, exchange):
    """Use an event barrier, not sleep or timing guesses. A lost result never triggers another call."""
    request = asyncio.create_task(exchange)
    produced = asyncio.create_task(review.produced.wait())
    try:
        done, _ = await asyncio.wait((request, produced), timeout=model_service.TIMEOUT,
                                     return_when=asyncio.FIRST_COMPLETED)
        require(request not in done and produced in done and review.pending is not None, "premature_result")
        review.change(action)
        review.release.set()
        return await request
    finally:
        review.release.set()
        for task in (request, produced):
            if not task.done():
                task.cancel()
        await asyncio.gather(request, produced, return_exceptions=True)


async def evaluate(backend, peaks, contexts, control):
    require(type(backend) is worker_pipe.Backend and not backend.stats and not backend.stats_dropped,
            "fresh_worker")
    review = Delivery(backend)
    key = secrets.token_hex(32)
    service = gateway.Gateway(gateway.ServiceIdentity(key), review, waiting=0, timeout_ms=1000 * model_service.TIMEOUT)
    events = observations.Window(service, len(CASES) + 2)
    server, tls = contexts
    expected, counts = {}, []
    async with service.loopback(server) as address:
        def send(body, status):
            identifier = str(uuid4())
            require(identifier not in expected, "reused_turn")
            outcome = {200: "ok", 422: "invalid", 503: "unavailable"}[status]
            expected[identifier] = [("execute", outcome)]
            return loopback_client.exchange(address, tls, key, body, remaining=model_service.TIMEOUT, key=identifier)

        base = proposal.servable(control)
        for change in (dict(aliases=[a for a in base["aliases"] if a != "e8"]),
                       dict(summary=fixture.encode([dict(source=1, topic="reverse_exclusion")]).decode())):
            reply = await send(proposal.request(base | change), 422)
            require(reply.status == 422 and reply.echoed and not service.gate.dispatched
                    and fixture.decode(reply.body) == {"error": "invalid_fields"}, "bad_reload")
        for index, (action, name, tokens, release) in enumerate(CASES, 1):
            model_service.healthy(backend, peaks)
            body, version = packet(control, name)
            review.expect(body, Ticket(1, version))
            status = 200 if release else 503
            reply = await delayed(review, action, send(body, status))
            require(reply.status == status and reply.echoed and review.validated and review.pending is None
                    and service.gate.dispatched == index and not service.gate.uncertain, "delivery")
            if release:
                model_service.checked(body, reply.body)
            else:
                require(fixture.decode(reply.body) == {"error": "unavailable"}, "stale_disclosure")
            model_service.last_stat(backend, index, tokens)
            counts.append(backend.stats[-1]["input_tokens"])
            await backend.check()
    evidence = events.report(service)
    require(evidence["covered"] and events.matches(expected) and not evidence["reconciliation_required"]
            and [x.turn for x in events.rows] == list(expected) and service.gate.peak_running == 1
            and evidence["refused_before_queue"] == review.refused == review.child_denials == 2
            and evidence["failed_dispatch"] == review.held == 3 and review.sent == service.responses == 2
            and len(backend.stats) == service.gate.dispatched == len(CASES)
            and not (backend.invalid_inputs or backend.invalid_outputs or backend.unavailable), "coverage")
    return dict(deliveries=review.sent, stale_held=review.held, secondary_branch_held=review.child_denials,
                invalid_before_admission=review.refused, dispatches=service.gate.dispatched,
                inputs=counts, engine=metrics.engine(backend.stats), service_ms=evidence["service_ms"],
                protected_mismatches=0, authorization="synthetic_local", persisted_state=False, paired=False)


async def run():
    pilot_gates.check("R09")
    control = qualification_case.read()
    contexts = r08_probe.credentials()
    watch = model_service.Watch()
    async with metrics.monitor(required=True, active=watch.withdraw) as peaks:
        async with resident.resident(watch) as backend:
            await asyncio.to_thread(pilot_gates.check, "R09")
            require(not watch.held and backend is watch.worker, "worker")
            result = await evaluate(backend, peaks, contexts, control)
            model_service.healthy(backend, peaks)
            result.update(startup_ms=round(backend.startup_ns / 1e6, 3), load_ms=round(backend.load_ns / 1e6, 3))
            closing = monotonic_ns()
        watch.worker = None
        shutdown = (monotonic_ns() - closing) / 1e6
    require(not watch.held and not peaks.fault and not peaks.pressure and peaks.samples >= 2, "resources")
    return dict(result, shutdown_ms=round(shutdown, 3), retired=True, resources=peaks.public())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-delay", action="store_true", required=True)
    parser.parse_args()
    try:
        with runtime_log.measure("model_delay"):
            print(json.dumps(asyncio.run(run()), sort_keys=True, allow_nan=False))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("History held. Check gates, withdrawal and worker retirement.") from None
