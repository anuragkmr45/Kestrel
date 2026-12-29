"""Bounded host side of the single-resident vLLM pipe. No worker-supplied diagnostics."""
import asyncio
from collections import deque
from time import monotonic_ns
from uuid import uuid4

from . import context_limit, fixture, proposal, runtime_worker
from .admission import Uncertain
from .runtime_worker import require


class Backend:
    """One client for the lifetime of one isolated child. Never reconnect an uncertain request."""
    def __init__(self, process):
        self.process = process
        self.lock = asyncio.Lock()
        self.started = False
        self.retired = False
        self.run_id = None
        self.load_ns = None
        self.stats = deque(maxlen=4096)
        self.stats_dropped = 0
        self.invalid_inputs = 0
        self.invalid_outputs = 0
        self.unavailable = 0
        self.last_ok = 0

    def withdraw(self):
        self.retired = True
        if not self.process.stdin.is_closing():
            self.process.stdin.close()

    async def exchange(self, packet):
        require(not self.retired and self.process.returncode is None)
        data = fixture.encode(packet) + b"\n"
        require(len(data) <= runtime_worker.MAX_LINE)
        self.process.stdin.write(data)
        await self.process.stdin.drain()
        raw = await self.process.stdout.readline()
        require(raw.endswith(b"\n") and len(raw) <= runtime_worker.OUT_CAP)
        return fixture.decode(raw, runtime_worker.OUT_CAP)

    async def start(self):
        require(not self.started and not self.retired)
        try:
            async with self.lock, asyncio.timeout(600):
                wire = await self.exchange({"op": "start"})
                elapsed = wire.pop("load_ns")
                require(type(elapsed) is int and 0 < elapsed <= 600 * 10**9 and wire == {
                    "status": "ready", "model": proposal.MODEL, "revision": runtime_worker.PIN["revision"],
                    "vllm": runtime_worker.VERSIONS["vllm"]})
                self.started, self.load_ns = True, elapsed
                self.last_ok = monotonic_ns()
        except BaseException:
            self.withdraw()
            raise

    def health(self):
        if not self.started or self.retired or self.process.returncode is not None:
            raise fixture.Rejected("unavailable", 503)
        if monotonic_ns() - self.last_ok > 15 * 10**9 and not self.lock.locked():
            raise fixture.Rejected("unavailable", 503)
        return {"model": proposal.MODEL, "synthetic": False, "ready": True}

    async def check(self):
        if self.lock.locked():
            return
        try:
            require(self.started)
            async with self.lock, asyncio.timeout(4):
                key = uuid4().hex
                reply = await self.exchange({"op": "health", "id": key})
                require(reply == {"status": "ready", "id": key, "revision": runtime_worker.PIN["revision"]})
                self.last_ok = monotonic_ns()
        except BaseException:
            self.withdraw()
            raise

    def prepare(self, payload):
        self.health()
        proposal.servable(payload)

        async def generate():
            return await self._one(payload)

        return generate

    def validate(self, payload, result):
        proposal.verify(payload, result)

    def _record(self, stats, valid):
        if len(self.stats) == self.stats.maxlen:
            self.stats_dropped += 1
        self.stats.append({**stats, "valid": valid})

    async def boundary(self, payload):
        """One host-only synthetic control, separate from the gateway path."""
        context_limit.control(payload)
        require(not self.lock.locked())
        return await self._one(payload, boundary=True)

    async def _one(self, payload, *, boundary=False):
        async with self.lock:
            key = uuid4().hex
            try:
                self.health()
                packet = {"id": key, "op": "boundary" if boundary else "generate", "payload": payload}
                result = await self.exchange(packet)
                require(result.pop("id", None) == key)
                status = result.pop("status", None)
                self.last_ok = monotonic_ns()
                if status in ("invalid_input", "unsupported"):
                    require(not result)
                else:
                    stats = runtime_worker.stats_valid(result.pop("stats"))
                    require(stats["output_tokens"] <= payload["max_tokens"])
                    require(not boundary or stats["input_tokens"] == context_limit.CAP)
                    if status == "ok":
                        reply = result.pop("completion")
                        require(not result and reply["id"] == "chatcmpl-" + key)
                        proposal.verify(payload, reply)
                        self._record(stats, True)
                        return reply
                    require(status == "invalid_output" and not result)
                    self._record(stats, False)
            except (Exception, asyncio.CancelledError):
                self.withdraw()
                self.unavailable += 1
                raise Uncertain("worker_retired") from None
            if status == "invalid_input":
                self.invalid_inputs += 1
                raise fixture.Rejected("input_budget")
            if status == "invalid_output":
                self.invalid_outputs += 1
            else:
                self.unavailable += 1
            raise fixture.Rejected("unavailable", 503)
