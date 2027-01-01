"""CPU-only K33/K36 outage rehearsal. Kill only a child spawned by this isolated exercise."""
import asyncio
from contextlib import asynccontextmanager
import json
import secrets
import sys
from time import monotonic_ns
from uuid import uuid4

from . import admission, fixture, gateway, loopback_client, metrics, observations, r08_probe
from .gpu_kit import require

LOADS = (1, 5, 10, 20)
FAULTS = ("shutdown", "worker_exit", "pressure")
CHILD = """
import sys
sys.stdout.buffer.write(b"ready\\n")
sys.stdout.buffer.flush()
if sys.stdin.buffer.readline(16) == b"hold\\n":
    sys.stdout.buffer.write(b"held\\n")
    sys.stdout.buffer.flush()
    if sys.stdin.buffer.read(1):
        raise SystemExit(3)
"""


class Stalled(gateway.Synthetic):
    """The test pipe receives just a hold instruction. It cannot return an answer or call a tool."""
    def __init__(self, child):
        self.child = child
        self.entered = asyncio.Event()
        self.starts = 0

    def health(self):
        if self.child.returncode is not None or self.child.stdin.is_closing():
            raise fixture.Rejected("unavailable", 503)
        return super().health()

    def prepare(self, payload):
        super().prepare(payload)

        async def hold():
            self.starts += 1
            self.child.stdin.write(b"hold\n")
            await self.child.stdin.drain()
            require(await self.child.stdout.readline() == b"held\n", "missing_job")
            self.entered.set()
            try:
                await self.child.wait()
            except asyncio.CancelledError:
                self.child.stdin.close()
                await self.child.wait()
                raise
            raise admission.Uncertain("child_exited")

        return hold


@asynccontextmanager
async def worker():
    child = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-B", "-S", "-c", CHILD, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=128)
    try:
        require(await asyncio.wait_for(child.stdout.readline(), 3) == b"ready\n", "startup")
        yield Stalled(child)
    finally:
        child.stdin.close()
        if child.returncode is None:
            try:
                await asyncio.wait_for(child.wait(), 2)
            except TimeoutError:
                child.kill()
                await child.wait()
                raise


def reconcile(rows, keys, extra):
    """Reconcile only the local test IDs. Never infer an external effect from a failed response."""
    require(len(rows) == len(keys) + 1 and len(set(keys) | {extra}) == len(rows), "incomplete_ids")
    observations = {row["correlation_id"]: row["outcome"] for row in rows}
    expected = {k: "unavailable" for k in keys} | {extra: "capacity"}
    require(observations == expected and all(row["stage"] == "execute" for row in rows), "unaccounted")


async def replace(contexts, old):
    """Separate fresh identity, service and child. Probe only. The old client must fail."""
    server, tls = contexts
    token = secrets.token_hex(32)
    async with worker() as backend:
        service = gateway.Gateway(gateway.ServiceIdentity(token), backend)
        async with service.loopback(server) as address:
            wrong = await loopback_client.exchange(address, tls, old, ready=True)
            good = await loopback_client.exchange(address, tls, token, ready=True)
            require(wrong.status == 401 and good.status == 200 and good.echoed
                    and fixture.decode(good.body) == backend.health() and service.gate.dispatched == 0
                    and backend.starts == 0, "replacement")
            return monotonic_ns()


async def stage(users, fault, contexts):
    require(type(users) is int and users in LOADS and fault in FAULTS, "unknown_stage")
    token = secrets.token_hex(32)
    server, tls = contexts
    keys = [str(uuid4()) for _ in range(users)]
    overflow = str(uuid4())
    payload = fixture.request()
    pending = []
    uncertain = verified = False
    async with asyncio.timeout(10), worker() as backend:
        service = gateway.Gateway(gateway.ServiceIdentity(token), backend, waiting=users - 1)
        gate = service.gate
        events = observations.Window(service, users + 3)
        try:
            async with service.loopback(server) as address:
                try:
                    for key in keys:
                        pending.append(asyncio.create_task(
                            loopback_client.exchange(address, tls, token, payload, key=key)))
                    async with asyncio.timeout(2):
                        await backend.entered.wait()
                        while gate.depth != users - 1:
                            await asyncio.sleep(0.001)
                    refused = await loopback_client.exchange(address, tls, token, payload, key=overflow)
                    require(refused.status == 429 and refused.echoed and gate.dispatched == gate.active == 1
                            and gate.depth == gate.peak_waiting == users - 1, "saturation")
                    probe = str(uuid4())
                    busy = await loopback_client.exchange(address, tls, token, ready=True, key=probe)
                    require(busy.status == 503 and busy.echoed and not gate.has_capacity
                            and metrics.incidents(gate)["queue_alert"], "missing_queue_alert")
                    before = monotonic_ns()
                    if fault == "worker_exit":
                        backend.child.kill()
                    elif fault == "pressure":
                        gate.available(False)
                        backend.child.stdin.close()
                    else:
                        gate.stop()
                    replies = await asyncio.gather(*pending)
                    require(all(r.echoed and r.status == 503 for r in replies), "unsafe_reply")
                    code = await asyncio.wait_for(backend.child.wait(), 2)
                    require((code != 0) == (fault == "worker_exit"), "wrong_exit")
                    require(not gate.ready and not gate.active and not gate.depth, "not_drained")
                    rows = service.traces.export()
                    health = [r for r in rows if r["stage"] == "health"]
                    require(len(health) == 1 and health[0]["correlation_id"] == probe
                            and health[0]["outcome"] == "unavailable", "missing_pressure_probe")
                    reconcile([r for r in rows if r["stage"] != "health"], keys, overflow)
                    down_key = str(uuid4())
                    down = await loopback_client.exchange(address, tls, token, ready=True, key=down_key)
                    require(down.status == 503 and down.echoed, "unverified_health")
                    verified = True
                finally:
                    for task in pending:
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
        except admission.Uncertain:
            uncertain = True
        require(verified and uncertain == (fault != "shutdown") and not service.connections and not service.responses
                and backend.starts == gate.dispatched == 1 and service.accepted == users + 3
                and not service.traces.evicted and len(service.traces.export()) == users + 3, "unresolved")
        expected = {key: [("execute", "unavailable")] for key in keys}
        expected[overflow] = [("execute", "capacity")]
        expected[probe] = expected[down_key] = [("ready", "unavailable")]
        report = events.report(service)
        require(events.matches(expected) and report["covered"] and report["reconciliation_required"] == uncertain
                and report["busy_ready"] == report["down_ready"] == report["refused_before_queue"] == 1
                and report["failed_wait"] == users - 1 and report["failed_dispatch"] == 1, "outage_observations")
        observed = metrics.incidents(gate)
        require(observed["failed_wait_ms"]["n"] == users and observed["failed_service_ms"]["n"] == 1
                and observed["overflows"] == 1 and not observed["timing_drops"], "unmeasured_outage")
        stopped = monotonic_ns()
    recovered = await replace(contexts, token)
    return dict(users=users, fault=fault, held=users, peak_waiting=gate.peak_waiting, dispatches=gate.dispatched,
                queue_alert=observed["queue_alert"], busy_503=1, failed_wait_ms=observed["failed_wait_ms"],
                failed_service_ms=observed["failed_service_ms"],
                overflow_429=1, unavailable_503=len(replies), accounted=users + 1, visible=service.responses,
                old_exit_confirmed=True, quarantined=uncertain, replacement_probe=True, retry_count=0,
                failed_ms=metrics.quantiles(r.duration_ms for r in replies),
                withdrawal_us=(stopped - before) // 1000, recovery_us=(recovered - before) // 1000)


async def exercise():
    contexts = r08_probe.credentials()
    rows = [await stage(users, fault, contexts) for users in LOADS for fault in FAULTS]
    return dict(kind="cpu_outage", synthetic=True, full_chat=False, generation_limit=1, stages=rows)


if __name__ == "__main__":
    from .container_checks import isolated

    try:
        isolated()
        print(json.dumps(asyncio.run(exercise()), sort_keys=True, allow_nan=False))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Isolated outage control failed. No external settlement.") from None
