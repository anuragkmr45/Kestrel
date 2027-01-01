"""MAC-R08-001 Windows stub. Only the gated CLI produces paired evidence."""
import asyncio
import json
from pathlib import Path
import secrets
import tempfile
from time import monotonic_ns
from uuid import uuid4

from . import fixture, gateway, loopback_client as client, observations, pilot_gates, runtime_log, trace, trace_probe


# Test-only substitutions after server validation. No wire option can select a fault.
CASES = {
    "R08-DENY": ("denied",),
    "R08-ROTATE": ("denied", "ok"),
    "R08-PARTIAL": ("partial",),
    "R08-TIME": ("deadline",),
    "R08-CANCEL": ("cancelled",),
    "R08-BUSY": ("capacity", "ok"),
    "R08-ID": ("correlation", "correlation", "framing"),
    "R08-SHAPE": ("shape", "shape", "shape", "shape"),
}


def credentials():
    if Path(tempfile.gettempdir()).resolve().is_relative_to(fixture.ROOT):
        raise RuntimeError("external_temp_required")
    with tempfile.TemporaryDirectory() as folder:
        return trace_probe.tls_pair(Path(folder))


class Controlled(gateway.Synthetic):
    def __init__(self):
        self.admitted, self.release = asyncio.Event(), asyncio.Event()
        self.interrupted = 0
        self.admissions = []
        self.finished = 0

    def prepare(self, payload):
        operation = super().prepare(payload)

        async def run():
            self.admissions.append(monotonic_ns())
            self.admitted.set()
            try:
                await self.release.wait()
                return await operation()
            except asyncio.CancelledError:
                self.interrupted += 1
                raise
            finally:
                self.finished += 1

        return run


class FaultStub(gateway.Gateway):
    fault = ""

    async def send(self, writer, status, data, key):
        if status != 200 or not self.fault:
            return await super().send(writer, status, data, key)
        if self.fault == "extra":
            data["choices"].append(data["choices"][0].copy())
        elif self.fault == "alias":
            data["model"] = "invalid"
        elif self.fault == "foreign":
            message = data["choices"][0]["message"]
            message["content"] = message["content"].replace('"e1"', '"e999"', 1)
        raw = gateway.response(status, data, key)
        if self.fault == "partial":
            raw = raw[:-1]
        elif self.fault == "stall":
            writer.write(raw.split(b"\r\n\r\n")[0] + b"\r\n\r\n")
            await writer.drain()
            await self.release_body.wait()
            raise ConnectionAbortedError
        elif self.fault == "missing":
            raw = raw.replace(f"{trace.HEADER}: {key}\r\n".encode(), b"")
        elif self.fault == "wrong":
            raw = raw.replace(key.encode(), str(uuid4()).encode(), 1)
        elif self.fault == "echo_twice":
            line = f"{trace.HEADER}: {key}\r\n".encode()
            raw = raw.replace(line, line + line, 1)
        elif self.fault == "duplicate":
            # A parser that silently keeps the last field would accept this reply.
            head, body = raw.split(b"\r\n\r\n")
            bad = b'{"model":null,' + body[1:]
            raw = head.replace(f"Content-Length: {len(body)}".encode(),
                               f"Content-Length: {len(bad)}".encode()) + b"\r\n\r\n" + bad
        writer.write(raw)
        await writer.drain()
        if self.fault == "partial":
            raise ConnectionAbortedError


async def exercise(case, contexts):
    """One fresh gate per condition. Each observation is a distinct call with no retry."""
    server, tls = contexts
    token = secrets.token_hex(32)
    model = Controlled()
    service = FaultStub(gateway.ServiceIdentity(token), model, waiting=0)
    events = observations.Window(service, len(CASES[case]))
    service.release_body = asyncio.Event()
    observed = []
    echoes = 0
    start = monotonic_ns()
    data = fixture.request()

    async def observe(bearer, *, seconds=3):
        nonlocal echoes
        try:
            reply = await client.exchange(address, tls, bearer, data, remaining=seconds)
            echoes += int(reply.echoed)
            if reply.status == 200:
                try:
                    fixture.verify(data, reply.body)
                except fixture.Rejected:
                    return "shape"
                return "ok"
            return {401: "denied", 429: "capacity"}.get(reply.status, "unexpected")
        except client.Discard as exc:
            return str(exc)

    async with asyncio.timeout(6), service.loopback(server) as address:
        if case not in ("R08-CANCEL", "R08-BUSY"):
            model.release.set()
        if case == "R08-DENY":
            observed.append(await observe(secrets.token_hex(32)))
        elif case == "R08-ROTATE":
            fresh = secrets.token_hex(32)
            service.identity.rotate(fresh)
            observed.extend((await observe(token), await observe(fresh)))
        elif case in ("R08-BUSY", "R08-CANCEL"):
            first = asyncio.create_task(observe(token))
            try:
                await model.admitted.wait()
                if case == "R08-BUSY":
                    observed.append(await observe(token))
                    model.release.set()
                    observed.append(await first)
                else:
                    first.cancel()
                    outcome, = await asyncio.gather(first, return_exceptions=True)
                    if isinstance(outcome, asyncio.CancelledError):
                        observed.append("cancelled")
            finally:
                if not first.done():
                    first.cancel()
                    await asyncio.gather(first, return_exceptions=True)
        elif case == "R08-TIME":
            service.fault = "stall"
            observed.append(await observe(token, seconds=0.4))
            service.release_body.set()
        else:
            for fault in {"R08-PARTIAL": ("partial",), "R08-ID": ("missing", "wrong", "echo_twice"),
                          "R08-SHAPE": ("duplicate", "extra", "alias", "foreign")}[case]:
                service.fault = fault
                observed.append(await observe(token))
        while service.connections or service.gate.active:
            await asyncio.sleep(0.001)

    expected = CASES[case]
    actual = service.gate.dispatched
    expected_dispatch = sum(item not in ("denied", "capacity") for item in expected)
    expected_echoes = sum(item in ("ok", "shape", "capacity") for item in expected)
    evidence = events.report(service)
    if (tuple(observed) != expected or service.accepted != len(expected)
            or not evidence["covered"] or evidence["unattributed"] != expected.count("denied")
            or evidence["reconciliation_required"]
            or actual != expected_dispatch or echoes != expected_echoes or service.gate.depth
            or actual != len(model.admissions) or actual != model.finished
            or service.gate.active or service.connections or len(service.traces.export()) != len(expected)
            or model.interrupted != int(case == "R08-CANCEL")
            or (case == "R08-CANCEL" and service.responses)):
        raise RuntimeError(case + "_mismatch")
    times = [(when - start) // 1_000_000 for when in model.admissions]
    return {"case": case, "observations": observed, "requests": service.accepted,
            "first_admission_ms": times[0] if times else None, "last_admission_ms": times[-1] if times else None,
            "finished": model.finished, "interrupted": model.interrupted,
            "elapsed_ms": (monotonic_ns() - start) // 1_000_000,
            "dispatches": actual, "verified_echoes": echoes, "visible": observed.count("ok"),
            "clean": True, "retries": 0}


async def paired():
    contexts = credentials()
    return [await exercise(case, contexts) for case in CASES]


def main():
    with runtime_log.measure("r08_loopback"):
        pilot_gates.check("R08")
        report = asyncio.run(paired())
    print(json.dumps(report, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, TimeoutError):
        raise SystemExit("R08 held. Check prerequisites and local synthetic test results.") from None
