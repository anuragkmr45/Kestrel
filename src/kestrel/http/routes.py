"""OpenAPI v1 route bindings. Inject identity and resource handlers at startup."""

import asyncio
import re
from collections.abc import AsyncIterable, Awaitable, Callable, Mapping
from dataclasses import dataclass
from threading import BoundedSemaphore
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.exceptions import HTTPException

from ..domain.identity import Principal
from ..telemetry import TraceHTTP, Tracer
from .body import body
from .contract import MAX_PAGE, OPERATIONS, SPEC, InvalidWire, Operation, encode, validate


@dataclass(frozen=True, slots=True)
class Call:
    operation: str
    args: dict
    principal: Principal
    request_id: UUID


@dataclass(frozen=True, slots=True)
class DashboardPresentation:
    """Optional internal viewer context. Keep the public v1 JSON unchanged."""

    document: dict
    source_turn: UUID
    orientation: str

    def headers(self):
        if type(self.source_turn) is not UUID or self.orientation not in ("horizontal", "vertical"):
            raise InvalidWire("invalid_dashboard_context")
        return {
            "Link": f'</v1/turns/{self.source_turn}>; rel="via"',
            "Kestrel-Chart-Orientation": self.orientation,
        }


class Problem(Exception):
    """Only code and version counters may cross the display boundary."""

    def __init__(
        self,
        status: int,
        code: str,
        *,
        current_version: int | None = None,
        current_revision: int | None = None,
        retry_after: int = 1,
    ):
        super().__init__(code)
        self.status = status
        self.code = code
        self.retry_after = retry_after
        self.versions = {
            name: v
            for name, v in (("current_version", current_version), ("current_revision", current_revision))
            if v is not None
        }


Resolver = Callable[[str, str], Awaitable[Principal]]
Handler = Callable[[Call], Awaitable[dict | DashboardPresentation | AsyncIterable[dict | None] | None]]
PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
DETAIL = {
    400: "Check the request and its command key.",
    401: "Sign in again to continue.",
    403: "This action is unavailable.",
    404: "The requested item is unavailable.",
    409: "Refresh the current state before changing it.",
    410: "This reference has expired.",
    413: "Shorten the request.",
    415: "Send uncompressed UTF-8 JSON.",
    422: "Check the fields and try a narrower request.",
    429: "The queue is full. Try again later.",
    503: "The service is temporarily unavailable.",
}


def problem_response(error: Problem, request_id: UUID) -> JSONResponse:
    headers = dict(PRIVATE)
    if error.status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if error.status in (429, 503):
        headers["Retry-After"] = str(max(1, error.retry_after))
    doc = {
        "code": error.code,
        "detail": DETAIL[error.status],
        "request_id": str(request_id),
        **error.versions,
    }
    validate("Problem", doc)
    return JSONResponse(doc, status_code=error.status, headers=headers)


def _token(request: Request) -> str:
    values = request.headers.getlist("authorization")
    if len(values) == 1 and len(values[0]) <= 8192:
        scheme, _, token = values[0].partition(" ")
        if scheme.lower() == "bearer" and re.fullmatch(r"[a-zA-Z0-9._~+/=-]+", token):
            return token
    raise Problem(401, "unauthenticated")


async def arguments(op: Operation, request: Request) -> dict:
    if len(request.scope.get("query_string", b"")) > 8192:
        raise Problem(400, "invalid_cursor")
    allowed = {field for _, field, where in op.params if where == "query"}
    if not set(request.query_params) <= allowed:
        raise Problem(400, "unknown_parameter")
    args = {}
    for arg, field, where in op.params:
        if where == "path":
            args[arg] = request.path_params[field]
            continue
        values = (request.headers if where == "header" else request.query_params).getlist(field)
        if len(values) > 1:
            raise Problem(400, "duplicate_parameter")
        if not values:
            if field == "Idempotency-Key":
                raise Problem(400, "missing_key")
            continue
        value = values[0]
        if arg in ("limit", "last_event_id"):
            if not re.fullmatch("[0-9]{1,16}", value):
                raise Problem(400, "invalid_cursor")
            value = int(value)
        args[arg] = value
    needed = "body" in op.request["required"]
    try:
        payload = await body(request, required=needed)
        if needed:
            args["body"] = payload
        validate(op.name, args)
    except InvalidWire as exc:
        code = str(exc)
        raise Problem(
            {
                "payload_too_large": 413,
                "media_type": 415,
                "invalid_fields": 422,
                "invalid_text": 422,
            }.get(code, 400),
            code,
        ) from None
    return args


async def frames(source: AsyncIterable[dict | None], turn_id: str, last: int):
    async for event in source:
        if event is None:
            yield b": keep-alive\n\n"
            continue
        validate("TurnEvent", event)
        if event["turn_id"] != turn_id or event["event_id"] != last + 1:
            raise InvalidWire("invalid_sequence")
        last += 1
        yield f"id: {last}\nevent: turn\ndata: ".encode() + encode(event) + b"\n\n"


class EventResponse(StreamingResponse):
    """Stop a stalled transport without collecting an in-memory backlog."""

    def __init__(self, source, turn_id, last):
        self.source = source
        super().__init__(
            frames(source, turn_id, last),
            media_type="text/event-stream",
            headers=PRIVATE | {"X-Accel-Buffering": "no"},
        )

    async def stream_response(self, send):
        async def bounded(message):
            async with asyncio.timeout(5):
                await send(message)

        try:
            await super().stream_response(bounded)
        finally:
            await self.body_iterator.aclose()
            if hasattr(self.source, "aclose"):
                await self.source.aclose()


def endpoint(
    op: Operation, authorize: Resolver, handler: Handler | None, slots: BoundedSemaphore, tracer: Tracer
):
    async def serve(request: Request) -> Response:
        request_id = request.state.request_id
        if not slots.acquire(blocking=False):
            return problem_response(Problem(429, "admission_limited"), request_id)
        try:
            with tracer.authorizing(request_id):
                principal = await authorize(_token(request), op.name)
                if not isinstance(principal, Principal):
                    raise Problem(401, "unauthenticated")
            args = await arguments(op, request)
            if handler is None:
                raise Problem(503, "dependency_offline")
            result = await handler(Call(op.name, args, principal, request_id))
            if op.response == "stream":
                if result is None:
                    return Response(status_code=204, headers=PRIVATE)
                if not isinstance(result, AsyncIterable):
                    raise InvalidWire("invalid_stream")
                return EventResponse(result, args["turn_id"], args.get("last_event_id", 0))
            headers = PRIVATE
            if isinstance(result, DashboardPresentation):
                if op.name != "getDashboard":
                    raise InvalidWire("unexpected_dashboard_context")
                headers = PRIVATE | result.headers()
                result = result.document
            validate(op.response, result)
            return Response(
                encode(result, MAX_PAGE),
                status_code=op.status,
                headers=headers,
                media_type="application/json",
            )
        except Problem as error:
            if error.status in op.errors:
                return problem_response(error, request_id)
        except Exception:
            # A broken dependency must never expose a stack, payload or a false success.
            return problem_response(Problem(503, "dependency_offline"), request_id)
        finally:
            slots.release()
        return problem_response(Problem(503, "dependency_offline"), request_id)

    serve.__name__ = re.sub(r"(?<!^)([A-Z])", r"_\1", op.name).lower()
    return serve


def create_api(
    authorize: Resolver, handlers: Mapping[str, Handler], *, tracer: Tracer | None = None
) -> FastAPI:
    if set(handlers) - OPERATIONS.keys():
        raise ValueError("Unknown handler")
    api = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)
    tracer = tracer or Tracer()
    api.add_middleware(TraceHTTP, tracer=tracer)
    api.openapi = lambda: SPEC

    @api.exception_handler(HTTPException)
    async def unavailable(_request, _error):
        return problem_response(Problem(404, "not_found"), _request.state.request_id)

    slots = BoundedSemaphore(20)
    for name, op in OPERATIONS.items():
        api.add_api_route(
            op.path,
            endpoint(op, authorize, handlers.get(name), slots, tracer),
            methods=[op.method],
            name=name,
            operation_id=name,
            response_model=None,
        )
    return api
