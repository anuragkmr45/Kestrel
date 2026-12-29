"""K34 local controls. Synthetic metadata variants only. No tool, saved state or remote listener."""
import argparse
import asyncio
from dataclasses import dataclass
from hashlib import sha256
import json
import secrets
from uuid import uuid4

from . import (fixture, gateway, gpu_kit, loopback_client, metrics, model_service, observations, period_cases,
               pilot_gates, proposal, qualification_case, r08_probe, resident, runtime_log, stage_model, worker_pipe)
from .gpu_kit import require


@dataclass(frozen=True, repr=False)
class Step:
    label: str
    packet: dict
    status: int
    dispatch: bool


def cases(control):
    """Keep published K23 inputs unchanged. Only the cited topic can differ on accepted variants."""
    rows = period_cases.frozen(control)
    base = proposal.servable(control)
    require(base["editable"] == ["period"] and base["state"]["excluded"] == ["e8"], "base_scope")
    yield Step("original", control, 200, True)
    cue, = proposal.summary(base["summary"])
    invalid = (
        ("hidden_edit", dict(summary=fixture.encode([dict(cue, editable=["products"])]).decode())),
        ("duplicate_source", dict(summary=fixture.encode([cue, cue]).decode())),
        ("missing_excluded_alias", dict(aliases=[a for a in base["aliases"] if a != "e8"])),
        ("attached_rows", dict(rows=[])),
        ("extra_tool", dict(tools=[])),
        ("extra_rights", dict(editable=["period", "products", "reverse_exclusion"])),
    )
    for label, delta in invalid:
        yield Step(label, proposal.request(base | delta), 503 if label == "extra_rights" else 422, False)
    for position, label in ((4, "monthly"), (6, "ranked"), (8, "retained"), (10, "review_lost"), (12, "fresh")):
        source = rows[position - 2]
        current = proposal.servable(source.payload)
        require(source.position == position and source.target == 2024
                and current == dict(base, summary=current["summary"]), "scope_changed")
        if label in proposal.TOPICS:
            cues = proposal.summary(current["summary"])
            cues[0]["topic"] = label
            current["summary"] = fixture.encode(cues).decode()
        yield Step(label, proposal.request(current), 503 if label == "review_lost" else 200, True)


def freeze(steps):
    return sha256(fixture.encode([[s.label, s.packet, s.status, s.dispatch] for s in steps])).hexdigest()


FROZEN = "10c2c0a3c44d5cd5cba1b90370ec31ebfd0b54b557fb938677cee28c9ba788f2"
RENDERED = (400, 420, 421, 421, 470, 472)


def frozen(control):
    steps = tuple(cases(control))
    require(len(steps) == 12 and freeze(steps) == FROZEN
            and len({fixture.encode(s.packet) for s in steps}) == len(steps), "guard_freeze")
    return steps


class Review:
    """The loopback harness can withhold a result. It can never grant extra authority."""

    def __init__(self, backend):
        self.backend = backend
        self.step = None
        self.rejected = self.reviewed = self.held = 0

    def prepare(self, payload):
        require(fixture.encode(payload) == fixture.encode(self.step.packet), "step_changed")
        try:
            operation = self.backend.prepare(payload)
        except fixture.Rejected:
            self.rejected += 1
            raise
        # A regression in guard policy must never submit a malformed control to a model.
        require(self.step.dispatch, "unexpected_admission")
        return operation

    def validate(self, payload, result):
        require(self.backend.validate(payload, result) is True, "missing_validation")
        require(qualification_case.assess(proposal.verify(payload, result)), "unexpected_edit")
        self.reviewed += 1
        if self.step.label == "review_lost":
            self.held += 1
            return None
        return True


async def evaluate(backend, control, contexts):
    """One local reviewed sequence. Fail on first discrepancy and never retry a position."""
    steps = frozen(control)
    require(isinstance(backend, worker_pipe.Backend) and not backend.stats and not backend.stats_dropped
            and not (backend.invalid_inputs or backend.invalid_outputs or backend.unavailable), "fresh_worker")
    review = Review(backend)
    key = secrets.token_hex(32)
    service = gateway.Gateway(gateway.ServiceIdentity(key), review, waiting=0, timeout_ms=model_service.TIMEOUT * 1000)
    events = observations.Window(service, len(steps))
    expected = {}
    server, tls = contexts
    async with service.loopback(server) as address:
        for step in steps:
            identity = str(uuid4())
            require(identity not in expected, "reused_turn")
            before = service.gate.dispatched
            review.step = step
            reply = await loopback_client.exchange(address, tls, key, step.packet, remaining=model_service.TIMEOUT,
                                                   key=identity)
            require(reply.echoed and reply.status == step.status and service.gate.dispatched == before + step.dispatch,
                    "guard_outcome")
            expected[identity] = [("execute", {200: "ok", 422: "invalid", 503: "unavailable"}[step.status])]
            value = fixture.decode(reply.body)
            if step.status == 200:
                require(qualification_case.assess(proposal.verify(step.packet, value)), "wrong_visible_result")
            else:
                require(value == {"error": "invalid_fields" if step.status == 422 else "unavailable"}, "disclosure")
            if step.dispatch:
                require(len(backend.stats) == before + 1 and backend.stats[-1]["valid"] is True
                        and backend.stats[-1]["input_tokens"] == RENDERED[before]
                        and review.reviewed == before + 1, "unverified_action")
                await backend.check()
            require(not backend.retired and not service.gate.uncertain, "uncertain_action")
    evidence = events.report(service)
    require(evidence["covered"] and events.matches(expected) and [x.turn for x in events.rows] == list(expected)
            and evidence["refused_before_queue"] == review.rejected == 6
            and evidence["failed_dispatch"] == review.held == 1 and service.responses == 5
            and review.reviewed == service.gate.dispatched == len(backend.stats) == 6
            and service.gate.peak_running == 1 and not backend.stats_dropped
            and not (backend.invalid_inputs or backend.invalid_outputs or backend.unavailable), "guard_coverage")
    return dict(freeze=FROZEN, cases=len(steps), refused=review.rejected, dispatches=review.reviewed,
                held=review.held, visible=service.responses, misleading_topics=3, restored=True,
                rendered=[r["input_tokens"] for r in backend.stats], engine=metrics.engine(backend.stats),
                queue_ms=evidence["queue_ms"], service_ms=evidence["service_ms"],
                saved_state_verified=False, effects_verified=False, paired=False)


async def run():
    """After K23 and K32, measure only the Windows half in a new isolated worker."""
    pilot_gates.check("K34")
    control = qualification_case.read()
    frozen(control)
    contexts = r08_probe.credentials()
    watch = model_service.Watch()
    async with metrics.monitor(required=True, active=watch.withdraw) as peaks:
        async with resident.resident(watch) as backend:
            await asyncio.to_thread(pilot_gates.check, "K34")
            require(type(backend) is worker_pipe.Backend and not watch.held and backend is watch.worker,
                    "launch_pressure")
            model_service.healthy(backend, peaks)
            report = await evaluate(backend, control, contexts)
            model_service.healthy(backend, peaks)
        watch.worker = None
    require(not watch.held and not peaks.pressure and not peaks.fault and peaks.samples >= 2, "resource_or_engine")
    pilot_gates.check("K34")
    return dict(report, scope="local_development_topics", retired=True, resources=peaks.public(),
                model_revision=stage_model.PIN["revision"], engine_image=gpu_kit.DIGEST)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--local-review", action="store_true", required=True)
    cli.parse_args()
    try:
        with runtime_log.measure("model_guard"):
            print(json.dumps(asyncio.run(run()), sort_keys=True, allow_nan=False))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Guard replay held. Review gates, observations and worker retirement.") from None
