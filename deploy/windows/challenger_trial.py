"""K26 synthetic comparison on an isolated local pipe. No application route or model switch."""
import argparse
import asyncio
import json
from time import monotonic_ns

from . import (challenger_profile as profile, context_limit, fixture, gpu_kit, metrics, model_service,
               period_cases, pilot_gates, positive_cases as cases, proposal, qualification_case, resident,
               runtime_log, worker_pipe)
from .gpu_kit import require


def review(payload, answer):
    """Validate actual model identity before applying the shared schema to a private copy."""
    require(type(answer) is dict and answer.get("model") == profile.NAME, "candidate_identity")
    canonical = answer | {"model": proposal.MODEL}
    return proposal.verify(payload, canonical)


class Candidate(worker_pipe.Backend):
    start_op = "k26"
    model = profile.NAME
    revision = profile.REVISION

    def __init__(self, process):
        super().__init__(process)
        self.series = profile.Series()

    def prepare(self, payload):
        raise fixture.Rejected("unavailable", 503)

    def dedicate(self, binding):
        raise fixture.Rejected("unavailable", 503)

    async def boundary(self, payload):
        raise fixture.Rejected("unavailable", 503)

    def validate(self, payload, result):
        review(payload, result)
        return True

    async def compare(self, payload, *, boundary=False):
        require(not self.lock.locked() and self._binding is None and not self.retired, "busy_or_retired")
        self.series.claim("boundary" if boundary else "generate", payload)
        return await self._one(payload, boundary=boundary)


def aligned(raw):
    packets = cases.packets(raw)
    require(len(packets) == len(profile.INPUTS) == cases.COUNT == 10, "candidate_positions")
    check = profile.Series()
    for packet in packets:
        proposal.servable(packet)
        check.claim("generate", packet)
    return packets


def correct(payload, decision, boundary):
    if boundary:
        return qualification_case.assess(decision)
    context = proposal.servable(payload)
    return (decision["period"] == period_cases.calendar(cases.year(context["request"]))
            and not decision["changes"] and not decision["dimensions"])


async def measure(backend, peaks, payload, count, expected, *, boundary=False):
    await backend.check()
    require(not peaks.pressure and not peaks.fault and backend.health() == {
        "model": profile.NAME, "ready": True, "synthetic": False}, "candidate_health")
    start = monotonic_ns()
    try:
        async with asyncio.timeout(model_service.TIMEOUT):
            answer = await backend.compare(payload, boundary=boundary)
        matched = correct(payload, review(payload, answer), boundary)
    except fixture.Rejected:
        # Only an observed refusal with actual engine counters may count as a known miss.
        require(backend.invalid_outputs == 1 and not backend.invalid_inputs and not backend.unavailable
                and len(backend.stats) == count and backend.stats[-1]["valid"] is False, "candidate_uncertain")
        matched = False
    elapsed = monotonic_ns() - start
    require(len(backend.stats) == count and not backend.stats_dropped and not backend.unavailable
            and not backend.invalid_inputs and not backend.retired, "candidate_uncertain")
    stat = backend.stats[-1]
    metrics.engine([stat])
    require(stat["input_tokens"] == expected and stat["total_ns"] <= elapsed <= model_service.TIMEOUT * 10**9,
            "candidate_measurement")
    return dict(input_tokens=stat["input_tokens"], output_tokens=stat["output_tokens"],
                valid=stat["valid"], match=matched, first_us=round(stat["first_ns"] / 1000),
                sdk_us=round(stat["total_ns"] / 1000), host_us=round(elapsed / 1000))


async def evaluate(backend, peaks, raw, control, observations):
    context_limit.control(control)
    packets = aligned(raw)
    require(type(backend) is Candidate and backend.series.position == 0 and not observations
            and not (backend.stats or backend.stats_dropped or backend.invalid_inputs
                     or backend.invalid_outputs or backend.unavailable), "candidate_fresh")
    for i, (packet, expected) in enumerate(zip(packets, cases.RENDERED, strict=True), 1):
        row = await measure(backend, peaks, packet, i, expected)
        observations.append(row)
        if not row["match"]:
            # The next projected request presumes the preceding state transition succeeded.
            break
    stats = metrics.engine(backend.stats)
    matched = sum(item["match"] for item in observations)
    pressure_control = None
    if matched == cases.COUNT:
        pressure_control = await measure(backend, peaks, control, cases.COUNT + 1, context_limit.CAP, boundary=True)
    await backend.check()
    require(not backend.retired and backend.series.position == len(backend.stats)
            and len(backend.stats) == len(observations) + int(pressure_control is not None)
            and not backend.stats_dropped, "candidate_retirement")
    return dict(scope="synthetic_validation_pipe", positions=observations, accepted=stats["validated"],
                matched=matched, omitted=cases.COUNT - len(observations), family=stats, window=pressure_control,
                reserved=context_limit.OUTPUT, guest_memory=backend.memory, model=profile.NAME,
                model_revision=profile.REVISION, engine_image=gpu_kit.DIGEST)


def stopped(backend, observations, peaks):
    """A missing row is never a zero-latency success. Do not infer retirement from pipe closure."""
    count = len(observations)
    attempted = 0 if backend is None else backend.series.position
    require(0 <= count <= min(attempted, cases.COUNT) and attempted <= cases.COUNT + 1, "candidate_count")
    return dict(held=True, measured_prefix=observations, omitted=cases.COUNT - min(attempted, cases.COUNT),
                held_positions=min(attempted, cases.COUNT) - count, boundary_attempted=attempted > cases.COUNT,
                worker_ready=bool(backend and backend.load_ns), resources=peaks.public() if peaks else None)


async def run(observations, progress):
    pilot_gates.check("K26")
    raw, control = cases.read(), qualification_case.read()
    aligned(raw)
    context_limit.control(control)
    watch = model_service.Watch()
    peaks = backend = None
    try:
        async with metrics.monitor(required=True, active=watch.withdraw) as peaks:
            async with resident.resident(watch, challenger=True) as backend:
                await asyncio.to_thread(pilot_gates.check, "K26")
                require(not watch.held and watch.worker is backend, "launch_pressure")
                report = await evaluate(backend, peaks, raw, control, observations)
                report.update(startup_ms=round(backend.startup_ns / 1e6, 3),
                              worker_load_ms=round(backend.load_ns / 1e6, 3))
                closing = monotonic_ns()
            watch.worker = None
            stopped_ns = monotonic_ns()
    finally:
        progress.update(stopped(backend or watch.worker, observations, peaks))
    require(not watch.held and not peaks.pressure and not peaks.fault and peaks.samples >= 2,
            "missing_or_unsafe_measurements")
    pilot_gates.check("K26")
    return dict(report, resources=peaks.public(), retired=True, shutdown_ms=round((stopped_ns - closing) / 1e6, 3))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compare", action="store_true", required=True)
    cli.parse_args()
    rows, progress = [], {}
    try:
        with runtime_log.measure("model_compare"):
            print(json.dumps(asyncio.run(run(rows, progress)), allow_nan=False, sort_keys=True))
    except (Exception, KeyboardInterrupt) as error:
        print(json.dumps(dict(progress, held=True, outcome=runtime_log.outcome(error))))
        raise SystemExit("K26 held. Reconcile the worker before restoring the primary. Do not replay.") from None
