"""Gate the first local 4B requests behind real K19, R05 and paired R08 evidence."""
import argparse
import asyncio
import json
import secrets
from time import monotonic_ns
from uuid import uuid4

from . import (context_limit, fixture, gateway, loopback_client as client, metrics, observations, pilot_gates,
               proposal, qualification_case, r08_probe, resident, runtime_log, worker_pipe)
from .gpu_kit import require

HEALTH = {"model": proposal.MODEL, "synthetic": False, "ready": True}
TIMEOUT = 15
CONTROL_TOKENS = 400


def checked(payload, raw):
    value = proposal.verify(payload, fixture.decode(raw))
    require(qualification_case.assess(value), "period_mismatch")


def last_stat(backend, count, expected):
    require(len(backend.stats) == count and not backend.stats_dropped, "missing_observation")
    stat = backend.stats[-1]
    require(stat["valid"] is True and stat["input_tokens"] == expected, "token_or_schema_mismatch")
    return metrics.engine([stat])


def live_health(value):
    """A CPU fixture or a JSON number cannot identify the qualified model service."""
    return (type(value) is dict and value.keys() == HEALTH.keys() and value["model"] == proposal.MODEL
            and value["synthetic"] is False and value["ready"] is True)


def healthy(backend, peaks):
    require(not peaks.pressure and not peaks.fault and live_health(backend.health()), "resource_or_engine")


async def check_local(backend, control, contexts, peaks):
    """Verify the actual service boundary, then a separate private full-context control."""
    context = context_limit.control(control)
    require(not backend.stats and not backend.invalid_inputs and not backend.invalid_outputs
            and not backend.unavailable, "fresh_worker")
    healthy(backend, peaks)
    token = secrets.token_hex(32)
    server, tls = contexts
    instance = gateway.Gateway(gateway.ServiceIdentity(token), backend, waiting=0,
                               timeout_ms=TIMEOUT * 1000)
    events = observations.Window(instance, 6)
    key = str(uuid4())
    async with instance.loopback(server) as address:
        wrong = await client.exchange(address, tls, secrets.token_hex(32), control)
        require(wrong.status == 401 and not instance.gate.dispatched, "identity_denial")
        for ready in (False, True):
            response = await client.exchange(address, tls, token, ready=ready)
            require(response.status == 200 and response.echoed and live_health(fixture.decode(response.body)),
                    "authenticated_health")
        # First reject on the host, then on the worker's actual section tokenizer.
        for text, expected in (("x" * 4097, 0), (" x" * 900, 1)):
            oversized = proposal.request(dict(context, request=text))
            response = await client.exchange(address, tls, token, oversized)
            require(response.status == 422 and response.echoed
                    and fixture.decode(response.body) == {"error": "input_budget"}
                    and instance.gate.dispatched == backend.invalid_inputs == expected and not backend.stats,
                    "input_refusal")
        healthy(backend, peaks)
        response = await client.exchange(address, tls, token, control, remaining=TIMEOUT, key=key)
        require(response.status == 200 and response.echoed, "period_response")
        checked(control, response.body)
        first = last_stat(backend, 1, CONTROL_TOKENS)
    spans = instance.traces.export()
    evidence = events.report(instance)
    require(len(spans) == instance.accepted == 6 and not instance.traces.evicted
            and evidence["covered"] and not evidence["reconciliation_required"]
            and evidence["unattributed"] == evidence["failed_dispatch"] == evidence["refused_before_queue"] == 1
            and instance.responses == 3 and len(instance.completed_ms) == 1
            and not instance.connections and not instance.gate.depth and not instance.gate.active
            and [s["outcome"] for s in spans] == ["denied", "ok", "ok", "invalid", "invalid", "ok"]
            and spans[-1]["stage"] == "execute" and spans[-1]["correlation_id"] == key,
            "incomplete_trace")
    await backend.check()
    healthy(backend, peaks)
    start = monotonic_ns()
    async with asyncio.timeout(TIMEOUT):
        reply = await backend.boundary(control)
        checked(control, fixture.encode(reply))
    duration = monotonic_ns() - start
    require(duration < TIMEOUT * 10**9, "late_window")
    window = last_stat(backend, 2, context_limit.CAP)
    await backend.check()
    healthy(backend, peaks)
    require(not backend.unavailable and not backend.invalid_outputs, "engine_status")
    queue, service = instance.completed_ms[0]
    return {"http_calls": instance.accepted, "identity_refusals": 1, "input_refusals": 2,
            "guest_memory": backend.memory,
            "admission": metrics.incidents(instance.gate),
            "trace_echo_verified": True, "http_generations": 1, "operator_generations": 1,
            "control": first, "window": window, "reserved": context_limit.OUTPUT,
            "control_ms": round(response.duration_ms, 3), "control_queue_ms": round(queue, 3),
            "control_service_ms": round(service, 3), "window_ms": round(duration / 1e6, 3)}


class Watch:
    """A pressure event latches withdrawal until full retirement and another preflight."""
    def __init__(self):
        self.worker = None
        self.held = False
        self.starting = None

    def withdraw(self):
        self.held = True
        if self.starting is not None and not self.starting.done():
            self.starting.cancel()
        if self.worker is not None:
            self.worker.withdraw()

    async def start(self, backend):
        """Watch from before the first load frame, including a blocked acknowledgement."""
        require(not self.held and self.worker is None, "launch_pressure")
        self.worker = backend
        self.starting = asyncio.create_task(backend.start())
        try:
            await self.starting
            require(not self.held, "launch_pressure")
        except asyncio.CancelledError:
            if self.held and not asyncio.current_task().cancelling():
                raise ValueError("launch_pressure") from None
            raise
        finally:
            self.starting = None


async def smoke():
    pilot_gates.check("K21")
    control = qualification_case.read()
    contexts = r08_probe.credentials()
    watch = Watch()
    start = monotonic_ns()
    async with metrics.monitor(required=True, active=watch.withdraw) as peaks:
        async with resident.resident(watch) as backend:
            require(isinstance(backend, worker_pipe.Backend) and not watch.held, "launch_pressure")
            result = await check_local(backend, control, contexts, peaks)
            result.update(startup_ms=round(backend.startup_ns / 1e6, 3),
                          worker_load_ms=round(backend.load_ns / 1e6, 3))
            closing = monotonic_ns()
        watch.worker = None
        stopped = monotonic_ns()
    require(not watch.held and not peaks.pressure and not peaks.fault and peaks.samples >= 2,
            "missing_or_unsafe_measurements")
    result.update(resources=peaks.public(), retired=True, shutdown_ms=round((stopped - closing) / 1e6, 3),
                  total_ms=round((stopped - start) / 1e6, 3))
    return result


async def restart():
    """R11 exercise. The first run must retire cleanly before the second can even preflight."""
    pilot_gates.check("R11")
    initial = await smoke()
    pilot_gates.check("R11")
    second = await smoke()
    return {"initial": initial, "replacement": second, "same_pins": True, "generation_limit": 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("smoke", "restart"))
    args = parser.parse_args()
    with runtime_log.measure("model_" + args.action):
        result = asyncio.run(smoke() if args.action == "smoke" else restart())
    print(json.dumps(result, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Model check held. Review gates, resources and local retirement before any retry.") from None
