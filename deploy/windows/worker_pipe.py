"""Bounded host side of the single-resident vLLM pipe. No worker-supplied diagnostics."""
import asyncio
from collections import deque
from time import monotonic_ns
from uuid import uuid4

from . import context_limit, fixture, guest_memory, proposal, runtime_worker
from .admission import Uncertain
from .runtime_worker import require


class Backend:
    """One client for the lifetime of one isolated child. Never reconnect an uncertain request."""
    start_op = "start"
    request_op = "generate"
    refusals = runtime_worker.INVALID
    ready_fields = {}
    model = proposal.MODEL
    revision = runtime_worker.PIN["revision"]

    def __init__(self, process):
        self.process = process
        self.lock = asyncio.Lock()
        self.started = False
        self.retired = False
        self.run_id = None
        self.load_ns = None
        self.memory = None
        self.stats = deque(maxlen=4096)
        self.stats_dropped = 0
        self.invalid_inputs = 0
        self.invalid_outputs = 0
        self.last_refusal = None
        self.unavailable = 0
        self.last_ok = 0
        self._binding = None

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
        return await self.receive()

    async def receive(self):
        raw = await self.process.stdout.readline()
        require(not self.retired and self.process.returncode is None
                and raw.endswith(b"\n") and len(raw) <= runtime_worker.OUT_CAP)
        return fixture.decode(raw, runtime_worker.OUT_CAP)

    async def start(self):
        require(not self.started and not self.retired)
        try:
            async with self.lock, asyncio.timeout(600):
                wire = await self.exchange({"op": self.start_op})
                elapsed = wire.pop("load_ns")
                require(type(elapsed) is int and 0 < elapsed <= 600 * 10**9 and wire == {
                    **self.ready_fields, "status": "ready", "model": self.model, "revision": self.revision,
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
        return {"model": self.model, "synthetic": False, "ready": True}

    async def check(self):
        if self.lock.locked():
            return
        try:
            require(self.started)
            async with self.lock, asyncio.timeout(4):
                key = uuid4().hex
                reply = await self.exchange({"op": "health", "id": key})
                memory = guest_memory.checked(reply.pop("memory", None), self.memory)
                require(reply == {"status": "ready", "id": key, "revision": self.revision})
                self.memory = memory
                self.last_ok = monotonic_ns()
        except BaseException:
            self.withdraw()
            raise

    def prepare(self, payload):
        if self._binding is not None:
            raise fixture.Rejected("unavailable", 503)
        self.health()
        proposal.servable(payload)

        async def generate():
            return await self._one(payload)

        return generate

    def dedicate(self, binding):
        """Irreversible for this worker. Keep diagnostic health commands available."""
        self.health()
        require(binding is not None and self._binding is None and self.run_id and not self.lock.locked()
                and not (self.stats or self.stats_dropped or self.invalid_inputs
                         or self.invalid_outputs or self.unavailable))
        self._binding = binding

    def bound(self, binding, payload, request, deadline, check):
        require(self._binding is binding and binding is not None)
        self.health()
        binding.match(self.run_id, request, payload)

        async def generate():
            return await self._one(payload, claim=(request, deadline, check))

        return generate

    async def interrupt(self, binding, payload, request, deadline, check, admitted):
        """Single operator-owned K24 exercise. A response can only be an interruption witness."""
        async with self.lock:
            try:
                self.health()
                require(self._binding is binding and binding is not None)
                key = await binding.consume(self.run_id, request, payload)
                check(request)
                require(asyncio.get_running_loop().time() < deadline and not self.retired)
                admitted(key)
                start = monotonic_ns()
                row = await self.exchange({"id": key, "op": "interrupt", "payload": payload})
                elapsed = monotonic_ns() - start
                require(type(row) is dict and set(row) == {"id", "status", "input_tokens", "first_ns", "settled_ns"}
                        and row["id"] == key and row["status"] == "interrupted"
                        and type(row["input_tokens"]) is int and row["input_tokens"] == 400
                        and type(row["first_ns"]) is type(row["settled_ns"]) is int
                        and 0 < row["first_ns"] <= row["settled_ns"] <= elapsed <= 15 * 10**9)
                check(request)
                require(asyncio.get_running_loop().time() < deadline and not self.retired)
                # The guest waits only for EOF. Do not accept health, resume or generation.
                self.started = False
                return row["first_ns"], row["settled_ns"]
            except (Exception, asyncio.CancelledError):
                self.withdraw()
                self.unavailable += 1
                raise Uncertain("unconfirmed_interruption") from None

    def validate(self, payload, result):
        return proposal.approved(payload, result) is True

    def validate_metered(self, payload, result, stats):
        return self.validate(payload, result)

    def _invalid_reply(self, payload, status, stats):
        return fixture.Rejected("unavailable", 503)

    def _record(self, stats, valid):
        if len(self.stats) == self.stats.maxlen:
            self.stats_dropped += 1
        self.stats.append({**stats, "valid": valid})

    async def boundary(self, payload):
        """One host-only synthetic control, separate from the gateway path."""
        context_limit.control(payload)
        require(self._binding is None and not self.lock.locked())
        return await self._one(payload, boundary=True)

    async def _one(self, payload, *, boundary=False, claim=None, progress=None):
        async with self.lock:
            try:
                self.health()
                if self._binding is None:
                    require(claim is None)
                    key = uuid4().hex
                else:
                    require(not boundary and claim is not None)
                    request, deadline, check = claim
                    key = await self._binding.consume(self.run_id, request, payload)
                    check(request)
                    require(asyncio.get_running_loop().time() < deadline and not self.retired)
                packet = {"id": key, "op": "boundary" if boundary else self.request_op, "payload": payload}
                if progress is None:
                    result = await self.exchange(packet)
                else:
                    require(not boundary and self._binding is None and self.request_op == "plan")
                    result = await self._observed(packet, *progress)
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
                        require(self.validate_metered(payload, reply, stats) is True)
                        self._record(stats, True)
                        return reply
                    require(type(status) is str and status in self.refusals and not result)
                    self._record(stats, False)
            except (Exception, asyncio.CancelledError):
                self.withdraw()
                self.unavailable += 1
                raise Uncertain("worker_retired") from None
            if status == "invalid_input":
                self.invalid_inputs += 1
                raise fixture.Rejected("input_budget")
            if status in self.refusals:
                self.last_refusal = status
                self.invalid_outputs += 1
                raise self._invalid_reply(payload, status, stats)
            self.unavailable += 1
            raise fixture.Rejected("unavailable", 503)


class InvalidPlan(fixture.Rejected):
    """Internal signal after a matched, measured and settled negative reply. Default HTTP stays 503."""

    def __init__(self, category, stats):
        super().__init__("unavailable", 503)
        self.category = category
        self.prompt = stats["input_tokens"]
        self.generated = stats["output_tokens"]


class Interactive(Backend):
    """No trial, repair, benchmark or direct HTTP path into the dynamic worker."""
    start_op = "dynamic"
    request_op = "plan"
    refusals = runtime_worker.PLAN_ERRORS | {"invalid_output"}

    def __init__(self, process):
        super().__init__(process)
        self.generating = False

    @property
    def ready_fields(self):
        from . import dynamic_plan
        return {"mask": dynamic_plan.MASK}

    async def _observed(self, packet, on_first, budget):
        # This frame is progress only. The operation retains the pipe and
        # its original deadline until a matching terminal response or EOF.
        key = packet["id"]
        row = await self.exchange(packet | {"op": "observed_plan"})
        if row.get("status") in ("invalid_input", "unsupported"):
            return row  # Rejection before tokenization or generation.
        require(set(row) == {"id", "status", "input_tokens", "first_ns"}
                and row["id"] == key and row["status"] == "first_token"
                and type(row["input_tokens"]) is int and 0 < row["input_tokens"] <= budget["input"]
                and type(row["first_ns"]) is int and 0 < row["first_ns"] <= 120 * 10**9)
        on_first(input_tokens=row["input_tokens"], first_ns=row["first_ns"])
        reply = await self.receive()
        require(all(reply["stats"][field] == row[field] for field in ("input_tokens", "first_ns")))
        return reply

    def prepare(self, payload, *, on_first=None):
        from . import dynamic_plan
        self.health()
        budget = dynamic_plan.parse(payload)["budget"]
        admitted = fixture.encode(payload)
        used = False

        progress = (on_first, budget) if on_first is not None else None

        async def generate():
            nonlocal used
            # A bounded internal health check also occupies the pipe. Serialize behind it,
            # while rejecting any concurrent generation or replay of this admission.
            if used or self.generating or admitted != fixture.encode(payload):
                raise fixture.Rejected("unavailable", 503)
            used = self.generating = True
            try:
                return await self._one(fixture.decode(admitted), progress=progress)
            finally:
                self.generating = False

        return generate

    def _invalid_reply(self, payload, status, stats):
        from . import dynamic_plan
        budget = dynamic_plan.parse(payload)["budget"]
        if (len(self.stats) != 1 or self.stats_dropped or self.stats[-1] != {**stats, "valid": False}
                or stats["input_tokens"] > budget["input"] or stats["output_tokens"] > budget["output"]):
            return super()._invalid_reply(payload, status, stats)
        return InvalidPlan(status, stats)

    def validate_metered(self, payload, result, stats):
        from . import dynamic_plan
        dynamic_plan.verify(payload, result, stats)
        return True

    def validate(self, payload, result):
        require(bool(self.stats) and self.stats[-1]["valid"] is True and not self.stats_dropped)
        return self.validate_metered(payload, result, self.stats[-1])

    def dedicate(self, binding):
        raise fixture.Rejected("unavailable", 503)

    async def boundary(self, payload):
        raise fixture.Rejected("unavailable", 503)
