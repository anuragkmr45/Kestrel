"""Exercise the Windows loopback to Docker pipe with CPU token events. No model startup frame."""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import secrets
import tempfile
from time import monotonic_ns
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import (admission, catalogue_tokens, compose, context_limit, fixture, gateway, gpu_kit, guard_replay,
                            loopback_client, model_service, observations, proposal, qualification_case,
                            r08_probe, resident, runtime_worker, stage_model, worker_pipe)
from deploy.windows.gpu_kit import require
from tests.windows import probe_compose_lifecycle as lifecycle


class FixturePipe(worker_pipe.Backend):
    """Neither end accepts the live startup exchange. Never expose a live health assertion."""
    opcode = "cpu_fixture"

    async def start(self):
        try:
            async with self.lock, asyncio.timeout(90):
                require(not self.started and not self.retired, "fixture_handshake")
                reply = await self.exchange({"op": self.opcode})
                require(reply == {"op": self.opcode, "synthetic": True}
                        and reply["synthetic"] is True, "fixture_handshake")
                self.started, self.last_ok = True, monotonic_ns()
        except BaseException:
            self.withdraw()
            raise

    def health(self):
        return dict(super().health(), synthetic=True)


async def exercise(backend, control, cid, contexts, *, deadline):
    token = secrets.token_hex(32)
    target = gateway.Gateway(gateway.ServiceIdentity(token), backend, timeout_ms=20_000)
    events = observations.Window(target, 10)
    server, tls = contexts

    async def send(packet=None, *, denied=False, ready=False, status=200):
        credential = secrets.token_hex(32) if denied else token
        reply = await loopback_client.exchange(address, tls, credential, packet, ready=ready, remaining=22)
        require(reply.status == status and reply.echoed == (not denied), "unexpected_reply")
        return fixture.decode(reply.body)

    try:
        async with target.loopback(server) as address:
            await send(control, denied=True, status=401)
            health = await send(ready=True)
            require(health == backend.health() and not model_service.live_health(health)
                    and target.gate.dispatched == 0, "identity_check")
            context = context_limit.control(control)
            for text, count in (("x" * 4097, 0), (" x" * 900, 1)):
                packet = proposal.request(dict(context, request=text))
                error = await send(packet, status=422)
                require(error == {"error": "input_budget"} and backend.invalid_inputs == count
                        and target.gate.dispatched == count, "refusal")
            model_service.checked(control, fixture.encode(await send(control)))
            async with asyncio.timeout(20):
                model_service.checked(control, fixture.encode(await backend.boundary(control)))
            error = await send(control, status=503)
            require(error == {"error": "unavailable"} and backend.invalid_outputs == 1, "hidden_id")
            await backend.check()
            require([(r["input_tokens"], r["output_tokens"], r["valid"]) for r in backend.stats]
                    == [(400, 66, True), (6144, 66, True), (400, 67, False)], "event_accounting")
            # Wait for independent Docker evidence that the last command reached the guest.
            if deadline:
                target.timeout = 5  # This isolated control must expire before the loopback client.
            stalled = asyncio.create_task(send(control, status=504 if deadline else 200))
            try:
                await lifecycle.observe(cid, "unhealthy")
                require(target.gate.active and not stalled.done(), "missing_outage")
                await send(control, status=429)
                await send(ready=True, status=503)
                if deadline:
                    require(await stalled == {"error": "deadline"}, "deadline")
            finally:
                if not stalled.done():
                    stalled.cancel()
                await asyncio.gather(stalled, return_exceptions=True)
            require(stalled.cancelled() != deadline, "unexpected_result")
            async with asyncio.timeout(5):
                while target.gate.active or target.connections:
                    await asyncio.sleep(0.01)
            require(backend.retired and target.gate.uncertain, "uncertain_required")
            await send(ready=True, status=503)
    except admission.Uncertain as exc:
        require(str(exc) == "unconfirmed_shutdown" and exc.__context__ is None, "shutdown")
    else:
        raise ValueError("missing_retirement_hold")
    report = events.report(target)
    final = "timeout" if deadline else "cancelled"
    require(report["covered"] and report["reconciliation_required"] and report["local_idle"]
            and report["seen"] == 10 and report["busy_ready"] == report["down_ready"] == 1
            and report["outcomes"] == {"denied": 1, "ok": 2, "invalid": 2, "unavailable": 3,
                                       "capacity": 1, final: 1}
            and target.gate.finished == target.gate.dispatched == 4 and target.gate.peak_running == 1
            and backend.unavailable == 1, "settlement")
    return dict(kind="cpu_fixture", synthetic=True, paired=False, model_loaded=False, calls=report["seen"],
                outcomes=report["outcomes"], guest=backend.memory, dispatches=target.gate.dispatched,
                hold=report["reconciliation_required"], inputs=[400, 6144], output_with_stop=66)


@asynccontextmanager
async def fixture_worker(folder, opcode):
    require(opcode in ("cpu_fixture", "cpu_guard", "cpu_eof", "cpu_stop", "cpu_recovered", "cpu_positive",
                       "cpu_wave", "cpu_series", "cpu_interrupted"),
            "fixture_mode")
    require(not resident.pending(resident.store()) and not resident.existing(), "slot_busy")
    require(not folder.is_relative_to(fixture.ROOT), "external_scratch")
    name, label = "kestrel-sdk-check-" + uuid4().hex, uuid4().hex
    work = folder / "work"
    modules = resident.MODULES + ("checks_image", "gpu_kit", "qualification_case", "readiness", "stream_probe")
    if opcode in ("cpu_positive", "cpu_interrupted"):
        modules += ("positive_cases", "period_cases", "history_budget", "development_cases", "template_probe")
    inputs = resident.INPUTS + ("deploy/windows/Dockerfile.checks", "deploy/windows/checks.lock")
    compose.kit.copy_inputs(work, inputs + tuple(f"deploy/windows/{m}.py" for m in modules))
    source = resident.store() / "models" / stage_model.PIN["revision"]
    catalogue_tokens.copy_checked(source, work / "tokenizer")
    cmd, env, service = lifecycle.setup(folder, name, label, protocol=True)
    with patch.object(resident, "NAME", name):
        require(not resident.existing(), "slot_busy")
        child = await asyncio.create_subprocess_exec(*cmd, env=env, stdin=asyncio.subprocess.PIPE,
                                                     stdout=asyncio.subprocess.PIPE,
                                                     stderr=asyncio.subprocess.DEVNULL,
                                                     limit=runtime_worker.OUT_CAP)
        backend = FixturePipe(child)
        cid = None
        try:
            cid = await resident.wait_for_worker(child, label)
            resident.identity(cid, label)
            data, = json.loads(resident.docker("container", "inspect", cid))
            compose.validate_running(data, service, name, label)
            backend.opcode = opcode
            await backend.start()
            await backend.check()
            await lifecycle.observe(cid, "healthy")
            yield backend, cid, label
        finally:
            backend.withdraw()
            try:
                await asyncio.wait_for(child.wait(), 15)
            except TimeoutError:
                await asyncio.to_thread(resident.retire, label, cid)
                await asyncio.wait_for(child.wait(), 20)
                raise RuntimeError("pipe_shutdown_timeout") from None
            finally:
                require(not resident.existing(), "test_worker_still_present")
        expected_exit = 143 if opcode == "cpu_stop" else 0
        require(child.returncode == expected_exit, "child_exit")
        require(await asyncio.wait_for(child.stdout.read(1), 1) == b"", "unexpected_frame")


async def run(folder, control, *, deadline, review=False):
    require(not (review and deadline), "fixture_mode")
    contexts = r08_probe.credentials()
    async with fixture_worker(folder, "cpu_guard" if review else "cpu_fixture") as (backend, cid, _):
        if review:
            result = await guard_replay.evaluate(backend, control, contexts)
            # Timing of injected SDK events must never be reported as model performance.
            for field in ("engine", "service_ms", "queue_ms"):
                result.pop(field)
            result.update(kind="cpu_fixture", synthetic=True, model_loaded=False, guest=backend.memory)
        else:
            result = await exercise(backend, control, cid, contexts, deadline=deadline)
    if not review:
        result["guest_abort_confirmed"] = True
    return dict(result, retired=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--from-kit", action="store_true")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--deadline", action="store_true", help="Expire the final synthetic request on the gateway")
    mode.add_argument("--review", action="store_true", help="Exercise misleading topics and lost review")
    args = cli.parse_args()
    control = qualification_case.cpu_control() if args.from_kit else qualification_case.read()
    context_limit.control(control)
    gpu_kit.inspect_local()
    require(not resident.pending(resident.store()) and not resident.existing(), "slot_busy")
    with tempfile.TemporaryDirectory(prefix="kestrel-sdk-") as tmp:
        result = asyncio.run(run(Path(tmp).resolve(), control, deadline=args.deadline, review=args.review))
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        raise SystemExit("CPU pipe check held. Inspect local slot, scope, inputs and retirement.") from None
