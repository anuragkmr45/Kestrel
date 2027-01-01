"""Windows K36 CPU rehearsal. Interrupt only disposable, verified, no-device Compose children."""
import argparse
import asyncio
import json
from pathlib import Path
import secrets
import tempfile
from time import monotonic_ns
from uuid import uuid4

from deploy.windows import (admission, fixture, gateway, gpu_kit, loopback_client, metrics, model_service,
                            observations, outage, period_cases, qualification_case, r08_probe, resident)
from deploy.windows.gpu_kit import require
from tests.windows import probe_worker_pipe as sdk

PLAN = ((1, "cpu_eof", 4), (5, "cpu_stop", 6), (10, "cpu_eof", 8), (20, "cpu_stop", 10))


async def fresh(backend, contexts, previous, control):
    """Use a distinct operator control, never any of the interrupted positions."""
    server, tls = contexts
    token = secrets.token_hex(32)
    require(previous != token and not backend.stats, "fresh_identity")
    service = gateway.Gateway(gateway.ServiceIdentity(token), backend, timeout_ms=15000)
    events = observations.Window(service, 3)
    ready, good = str(uuid4()), str(uuid4())
    async with service.loopback(server) as address:
        denied = await loopback_client.exchange(address, tls, previous, control)
        require(denied.status == 401 and not denied.echoed and not service.gate.dispatched, "old_identity")
        response = await loopback_client.exchange(address, tls, token, ready=True, key=ready)
        require(response.status == 200 and response.echoed and fixture.decode(response.body) == backend.health()
                and backend.health()["synthetic"] is True, "replacement_identity")
        reply = await loopback_client.exchange(address, tls, token, control, remaining=18, key=good)
        require(reply.status == 200 and reply.echoed, "probe_failed")
        model_service.checked(control, reply.body)
    await backend.check()
    evidence = events.report(service)
    require(evidence["covered"] and not evidence["reconciliation_required"]
            and events.matches({ready: [("ready", "ok")], good: [("execute", "ok")]}, unattributed=1)
            and evidence["outcomes"] == {"denied": 1, "ok": 2} and service.gate.dispatched == 1
            and len(backend.stats) == 1 and backend.stats[0]["valid"] is True
            and backend.stats[0]["input_tokens"] == model_service.CONTROL_TOKENS, "probe_evidence")


async def stop(backend, cid, label):
    """Only the named test fixture belonging to this process may receive a Docker stop."""
    require(type(backend) is sdk.FixturePipe and backend.opcode in ("cpu_eof", "cpu_stop")
            and backend.process.returncode is None and backend.lock.locked()
            and resident.NAME.startswith("kestrel-sdk-check-")
            and resident.CID.fullmatch(cid) and not resident.pending(resident.store()), "wrong_target")
    require(await asyncio.to_thread(resident.existing) == cid, "instance_changed")
    await asyncio.to_thread(resident.identity, cid, label)
    if backend.opcode == "cpu_eof":
        backend.withdraw()
    else:
        await asyncio.to_thread(resident.retire, label, cid)


async def interrupt(users, backend, cid, label, contexts, token, payload):
    require(type(users) is int and users in outage.LOADS, "stage")
    server, tls = contexts
    target = gateway.Gateway(gateway.ServiceIdentity(token), backend, waiting=users - 1, timeout_ms=45000)
    gate = target.gate
    events = observations.Window(target, users + 3)
    keys = [str(uuid4()) for _ in range(users)]
    overflow, busy, down = (str(uuid4()) for _ in range(3))
    require(len(set(keys + [overflow, busy, down])) == users + 3, "duplicate_id")
    expected = {key: [("execute", "unavailable")] for key in keys}
    expected[overflow] = [("execute", "capacity")]
    expected[busy] = expected[down] = [("ready", "unavailable")]
    complete = False
    try:
        async with target.loopback(server) as address:
            pending = [asyncio.create_task(loopback_client.exchange(
                address, tls, token, payload, remaining=50, key=key)) for key in keys]
            try:
                await sdk.lifecycle.observe(cid, "unhealthy")
                async with asyncio.timeout(3):
                    while gate.depth != users - 1 or gate.running != 1:
                        await asyncio.sleep(0.01)
                refused = await loopback_client.exchange(address, tls, token, payload, key=overflow)
                full = await loopback_client.exchange(address, tls, token, ready=True, key=busy)
                require(refused.status == 429 and refused.echoed and full.status == 503 and full.echoed
                        and gate.dispatched == gate.active == 1 and gate.depth == users - 1
                        and not any(f.done() for f in pending), "not_saturated")
                start = monotonic_ns()
                await stop(backend, cid, label)
                replies = await asyncio.gather(*pending)
                require(all(r.status == 503 and r.echoed and fixture.decode(r.body) == {"error": "unavailable"}
                            for r in replies), "response_after_loss")
                probe = await loopback_client.exchange(address, tls, token, ready=True, key=down)
                require(probe.status == 503 and probe.echoed and backend.retired and backend.unavailable == 1
                        and len(backend.stats) == 1 and gate.uncertain and not gate.ready, "not_withdrawn")
                complete = True
            finally:
                for task in pending:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
    except admission.Uncertain as error:
        require(complete and str(error) == "unconfirmed_shutdown" and error.__context__ is None, "unresolved")
    else:
        raise ValueError("missing_hold")
    evidence = events.report(target)
    require(evidence["covered"] and evidence["reconciliation_required"] and events.matches(expected)
            and evidence["failed_wait"] == gate.peak_waiting == users - 1
            and evidence["failed_dispatch"] == gate.peak_running == gate.finished == gate.dispatched == 1
            and evidence["refused_before_queue"] == evidence["busy_ready"] == evidence["down_ready"] == 1
            and not target.responses and not gate.timeouts and metrics.incidents(gate)["queue_alert"],
            "incomplete_outage")
    return start, dict(users=users, fault=backend.opcode, peak_waiting=gate.peak_waiting,
                       dispatches=gate.dispatched, overflow_429=gate.overflows, unavailable_503=len(replies),
                       queue_ms=evidence["queue_ms"], service_ms=evidence["service_ms"],
                       failed_ms=metrics.quantiles(r.duration_ms for r in replies), retries=0)


async def exercise(control):
    frames = period_cases.frozen(control)
    contexts = r08_probe.credentials()
    previous = secrets.token_hex(32)
    rows = []
    old = None
    for users, mode, position in (*PLAN, (0, "cpu_recovered", 0)):
        with tempfile.TemporaryDirectory(prefix="kestrel-recovery-") as tmp:
            async with sdk.fixture_worker(Path(tmp).resolve(), mode) as (backend, cid, label):
                require(cid != old, "replacement_required")
                await fresh(backend, contexts, previous, control)
                if rows:
                    rows[-1].update(recovery_ms=round((monotonic_ns() - start) / 1e6, 3),
                                    old_denied=True, fresh_verified=True)
                if not users:
                    break
                previous = secrets.token_hex(32)
                old = cid
                async with asyncio.timeout(65):
                    start, row = await interrupt(users, backend, cid, label, contexts, previous,
                                                 frames[position - 2].payload)
            row.update(exit_code=backend.process.returncode, withdrawal_ms=round((monotonic_ns() - start) / 1e6, 3))
            rows.append(row)
    require(len(rows) == 4 and all(0 < r["withdrawal_ms"] < r["recovery_ms"] for r in rows)
            and not resident.pending(resident.store()) and not resident.existing(), "retirement")
    return dict(kind="cpu_sdk_outage", synthetic=True, model_loaded=False, paired=False, full_chat=False,
                stages=rows, generation_limit=1, retired=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--from-kit", action="store_true")
    args = cli.parse_args()
    control = qualification_case.cpu_control() if args.from_kit else qualification_case.read()
    gpu_kit.inspect_local()
    print(json.dumps(asyncio.run(exercise(control)), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        raise SystemExit("CPU outage held. Check local lease, labeled test container and exit status.") from None
