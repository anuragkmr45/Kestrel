"""K33 synthetic loopback only. Distinguish caller timeout, occupied slot and local retirement."""
import asyncio
import json
import secrets
from uuid import uuid4

from deploy.windows import fixture, gateway, loopback_client, observations, r08_probe
from deploy.windows.gpu_kit import require


class SlowRetirement(gateway.Synthetic):
    def __init__(self):
        self.dispatched = asyncio.Event()
        self.stopping = asyncio.Event()
        self.release = asyncio.Event()

    def prepare(self, payload):
        super().prepare(payload)

        async def hold():
            self.dispatched.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.stopping.set()
                await self.release.wait()
                raise

        return hold


async def observe(contexts):
    server, tls = contexts
    token = secrets.token_hex(32)
    backend = SlowRetirement()
    instance = gateway.Gateway(gateway.ServiceIdentity(token), backend, waiting=0, timeout_ms=250)
    window = observations.Window(instance, 7)
    first, second = str(uuid4()), str(uuid4())

    async with asyncio.timeout(8), instance.loopback(server) as address:
        async def check(status, key, data=None, *, ready=False, valid=True):
            bearer = token if valid else secrets.token_hex(32)
            response = await loopback_client.exchange(address, tls, bearer, data, key=key, ready=ready)
            require(response.status == status and response.echoed is valid, "observation_reply")

        try:
            # The untrusted input uses a real turn's ID. It cannot contribute to that turn.
            await check(401, first, valid=False)
            await check(200, first)
            await check(504, first, fixture.request())
            await backend.stopping.wait()
            require(backend.dispatched.is_set() and instance.gate.active, "early_release")
            pending = window.report(instance)
            require(not pending["covered"] and not pending["local_idle"], "premature_coverage")
            await check(503, first, ready=True)
            await check(429, second, fixture.request())
            await asyncio.sleep(0.04)
        finally:
            backend.release.set()
        while instance.gate.active:
            await asyncio.sleep(0.001)
        await check(200, first, ready=True)
        instance.gate.available(False)
        await check(503, first, ready=True)

    expected = {first: [("health", "ok"), ("execute", "timeout"), ("ready", "unavailable"),
                        ("ready", "ok"), ("ready", "unavailable")], second: [("execute", "capacity")]}
    report = window.report(instance)
    require(report["covered"] and report["local_idle"] and not report["reconciliation_required"]
            and window.matches(expected, unattributed=1) and not window.matches(expected)
            and not window.matches({first: expected[first][:-1], second: expected[second]}, unattributed=1)
            and report["outcomes"] == {"ok": 2, "denied": 1, "timeout": 1, "unavailable": 2, "capacity": 1}
            and report["busy_ready"] == report["down_ready"] == report["failed_dispatch"] == 1
            and report["refused_before_queue"] == report["queue_ms"]["n"] == 1
            and report["service_ms"]["n"] == report["local_settlement_ms"]["n"] == 1
            and report["local_settlement_ms"]["max"] > report["service_ms"]["max"]
            and instance.gate.dispatched == instance.gate.finished == 1, "incomplete_observations")
    result = dict(kind="cpu_loopback", paired=False, model=False, visible_generations=0, observations=report)
    raw = json.dumps(result, sort_keys=True)
    require(all(marker not in raw for marker in (token, first, second, "fixture:", "correlation_id")),
            "unexpected_identifier")
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(observe(r08_probe.credentials())), sort_keys=True))
    except (ValueError, RuntimeError, TimeoutError, OSError):
        raise SystemExit("Observation check held. Reconcile the local attempts.") from None
