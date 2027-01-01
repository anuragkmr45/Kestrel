"""Four-field local spans. There is no passthrough for labels, exceptions or baggage."""

import asyncio
import json
import logging
from collections.abc import Callable
from contextlib import contextmanager, nullcontext
from time import monotonic_ns
from uuid import UUID, uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .http.contract import WORKFLOW

STAGES = frozenset(WORKFLOW["stages"])
OUTCOMES = frozenset({"ok", "error", "denied", "cancelled"})
MAX_DURATION_MS = 3_600_000
Sink = Callable[[str], None]
log = logging.getLogger("kestrel.spans")


def span_line(*, correlation_id: str, stage: str, outcome: str, duration_ms: int) -> str:
    try:
        if (
            type(correlation_id) is not str
            or len(correlation_id) != 36
            or str(UUID(correlation_id, version=4)) != correlation_id
            or type(stage) is not str
            or stage not in STAGES
            or type(outcome) is not str
            or outcome not in OUTCOMES
            or type(duration_ms) is not int
            or not 0 <= duration_ms <= MAX_DURATION_MS
        ):
            raise ValueError
    except ValueError:
        raise ValueError("invalid_span") from None
    return json.dumps(
        dict(correlation_id=correlation_id, stage=stage, outcome=outcome, duration_ms=duration_ms),
        separators=(",", ":"),
    )


class Tracer:
    def __init__(self, sink: Sink = log.info):
        self.sink = sink
        self.dropped = 0

    def emit(self, request_id: UUID, stage: str, outcome: str, start_ns: int) -> None:
        duration = min(MAX_DURATION_MS, max(0, (monotonic_ns() - start_ns) // 1_000_000))
        message = span_line(
            correlation_id=str(request_id), stage=stage, outcome=outcome, duration_ms=duration
        )
        try:
            self.sink(message)
        except Exception:
            # A telemetry outage cannot turn a committed operation into an uncertain retry.
            self.dropped += 1

    def http(self, request_id: UUID, operation: str | None, outcome: str, status: int, start_ns: int):
        # R03 remains a four-field span. The private observer may also count HTTP classes.
        self.emit(request_id, "accepted", outcome, start_ns)

    def queued(self, request_id: UUID, elapsed_ms: int) -> None:
        """Queue timing is local only. Do not introduce a new R03 stage."""

    def authorizing(self, request_id: UUID):
        # Optional private timings never expand the exported R03 vocabulary.
        return nullcontext()

    def component(self, name: str) -> "Tracer":
        # Component names are a local aggregation dimension only.
        return self

    @contextmanager
    def worker(self, request_id: UUID, stage: str):
        # Validate before any effect. The ID is loaded from the admitted job.
        span_line(correlation_id=str(request_id), stage=stage, outcome="ok", duration_ms=0)
        start = monotonic_ns()
        outcome = "error"
        try:
            yield
            outcome = "ok"
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        except PermissionError:
            outcome = "denied"
            raise
        finally:
            self.emit(request_id, stage, outcome, start)


class TraceHTTP:
    """ASGI middleware keeps identity scoped to one request including its stream."""

    def __init__(self, app: ASGIApp, tracer: Tracer):
        self.app = app
        self.tracer = tracer

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uuid4()
        scope.setdefault("state", {})["request_id"] = request_id
        start = monotonic_ns()
        status = 0
        outcome = "error"

        async def forward(message: Message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != b"x-request-id"
                ]
                headers.append((b"x-request-id", str(request_id).encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, forward)
            if 200 <= status < 300:
                outcome = "ok"
            elif status in (401, 403, 404):
                outcome = "denied"
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        except Exception:
            # Never propagate a driver exception with input data into the server logger.
            if status:
                try:
                    async with asyncio.timeout(1):
                        await send({"type": "http.response.body", "body": b"", "more_body": False})
                except (OSError, RuntimeError, TimeoutError):
                    pass
            else:
                from .http.routes import Problem, problem_response

                await problem_response(Problem(503, "dependency_offline"), request_id)(
                    scope, receive, forward
                )
        finally:
            operation = getattr(scope.get("route"), "operation_id", None)
            self.tracer.http(request_id, operation, outcome, status, start)
