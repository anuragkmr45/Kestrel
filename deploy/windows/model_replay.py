"""K23 development projections only. No persistent state, holdout, peer endpoint or SQL."""
import argparse
import asyncio
from collections import Counter
import json
import secrets
from time import monotonic_ns
from uuid import uuid4

from . import (fixture, gateway, gpu_kit, loopback_client, metrics, model_service, period_cases as cases,
               pilot_gates, proposal, qualification_case, r08_probe, resident, runtime_log, schema_probe,
               stage_model, worker_pipe)
from .gpu_kit import require


def summary(frames, outcomes):
    """Times and counts only. Keep missing positions in their original denominator."""
    require(len(frames) == 109 and len(outcomes) <= len(frames), "frame_count")
    histories = outcomes[:99]
    translated = outcomes[99:]
    misses = Counter(name for result in outcomes for name in result if name in cases.FIELDS)
    by_language = {}
    for name in ("en", "hi_en", "hi"):
        scores = [row for language, row in zip(cases.MIX, translated) if language == name]
        by_language[name] = dict(planned=cases.MIX.count(name), observed=len(scores), matched=scores.count(()))
    failures = Counter(r[0] for r in outcomes if r and r[0] not in cases.FIELDS)
    require(failures.keys() <= {"invalid_output", "refused", "renderer_drift", "unavailable", "timeout"},
            "unknown_outcome")
    return dict(freeze=cases.FROZEN, planned=len(frames), observed=len(outcomes),
                omitted=len(frames) - len(outcomes), matched=outcomes.count(()), failures=dict(failures),
                missed_positions={group: [case.position for case, outcome in zip(frames, outcomes)
                                          if case.group == group and outcome] for group in ("history", "languages")},
                field_misses={name: misses[name] for name in cases.FIELDS},
                history=dict(planned=99, observed=len(histories), matched=histories.count(()),
                             checkpoints={str(n): (not histories[n - 2] if n - 2 < len(histories) else None)
                                          for n in cases.CHECKPOINTS}),
                languages=by_language, all_matched=outcomes.count(()) == len(frames))


async def evaluate(backend, peaks, contexts, control, reference):
    """Run one single-use, host-only TLS session over a frozen set of individually protected bases."""
    frames = cases.frozen(control)
    counts = cases.report(reference)["rendered"]
    require(type(backend) is worker_pipe.Backend and not backend.stats and not backend.stats_dropped
            and not backend.invalid_outputs and not backend.invalid_inputs and not backend.unavailable,
            "fresh_worker")
    key = secrets.token_hex(32)
    service = gateway.Gateway(gateway.ServiceIdentity(key), backend, waiting=0,
                              timeout_ms=1000 * model_service.TIMEOUT)
    server, tls = contexts
    outcomes, durations, identifiers = [], [], []
    async with service.loopback(server) as address:
        probe = await loopback_client.exchange(address, tls, key, ready=True)
        require(probe.status == 200 and probe.echoed and model_service.live_health(fixture.decode(probe.body)),
                "worker_unavailable")
        for i, (case, count) in enumerate(zip(frames, counts, strict=True)):
            model_service.healthy(backend, peaks)
            identifier = str(uuid4())
            identifiers.append(identifier)
            reply = await loopback_client.exchange(address, tls, key, case.payload,
                                                   remaining=model_service.TIMEOUT, key=identifier)
            require(reply.echoed, "trace_mismatch")
            durations.append(reply.duration_ms)
            if reply.status != 200:
                label = ("invalid_output" if backend.invalid_outputs else "timeout" if reply.status == 504
                         else "refused" if reply.status in (413, 422) else "unavailable")
                outcomes.append((label,))
                break
            require(len(backend.stats) == i + 1 and not backend.stats_dropped and backend.stats[-1]["valid"],
                    "missing_observation")
            if backend.stats[-1]["input_tokens"] != count:
                outcomes.append(("renderer_drift",))
                break
            value = proposal.verify(case.payload, fixture.decode(reply.body))
            outcomes.append(cases.misses(case, value))
            if case.group == "history" and case.position in cases.CHECKPOINTS:
                await backend.check()
    spans = service.traces.export()
    require(not service.traces.evicted and len(spans) == service.accepted == len(identifiers) + 1
            and spans[0]["stage"] == "health" and spans[0]["outcome"] == "ok"
            and [s["correlation_id"] for s in spans[1:]] == identifiers
            and all(s["stage"] == "execute" for s in spans[1:])
            and len(set(identifiers)) == len(identifiers)
            and not service.connections and not service.gate.active and not service.gate.depth,
            "trace_mismatch")
    result = summary(frames, outcomes)
    if result["all_matched"]:
        require(service.gate.dispatched == len(service.completed_ms) == len(frames)
                and service.responses == service.accepted and all(s["outcome"] == "ok" for s in spans)
                and not (backend.invalid_inputs or backend.invalid_outputs or backend.unavailable),
                "dispatch_mismatch")
    if not backend.retired:
        await backend.check()
    result.update(admission=metrics.incidents(service.gate), guest_memory=backend.memory,
                  dispatches=service.gate.dispatched, engine=metrics.engine(backend.stats),
                  end_to_end_ms=metrics.quantiles(durations),
                  queue_ms=metrics.quantiles(q for q, _ in service.completed_ms),
                  service_ms=metrics.quantiles(t for _, t in service.completed_ms))
    return result


async def run():
    pilot_gates.check("K23")
    control = qualification_case.read()
    cases.frozen(control)
    reference = await asyncio.to_thread(schema_probe.run, history=True)
    cases.report(reference)
    pilot_gates.check("K23")
    contexts = r08_probe.credentials()
    watch = model_service.Watch()
    async with metrics.monitor(required=True, active=watch.withdraw) as peaks:
        async with resident.resident(watch) as backend:
            await asyncio.to_thread(pilot_gates.check, "K23")
            require(not watch.held and backend is watch.worker, "launch_pressure")
            report = await evaluate(backend, peaks, contexts, control, reference)
            report.update(startup_ms=round(backend.startup_ns / 1e6, 3),
                          load_ms=round(backend.load_ns / 1e6, 3))
            closing = monotonic_ns()
        watch.worker = None
        shutdown_ms = (monotonic_ns() - closing) / 1e6
    require(not watch.held and not peaks.pressure and not peaks.fault and peaks.samples >= 2,
            "resource_or_engine")
    files = stage_model.expected_files()
    report.update(scope="development_period_deltas", saved_state_verified=False, business_scored=False,
                  model_revision=stage_model.PIN["revision"], engine_image=gpu_kit.DIGEST,
                  tokenizer_sha256=files["tokenizer.json"]["sha256"],
                  template_blob=files["chat_template.jinja"]["git_blob"], rendered_digest=cases.TOKEN_COUNTS,
                  shutdown_ms=round(shutdown_ms, 3), retired=True, resources=peaks.public())
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--local-history", action="store_true", required=True)
    cli.parse_args()
    try:
        with runtime_log.measure("model_history"):
            result = asyncio.run(run())
            print(json.dumps(result, sort_keys=True, allow_nan=False))
            require(result["all_matched"], "period_mismatch")
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Replay held. Review gates, withdrawal, counts and independent retirement.") from None
