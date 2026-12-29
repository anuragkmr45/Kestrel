"""Single-attempt async transport. Use as an async context manager."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import quote

import httpx

from .contract import MAX_PAGE, OPERATIONS, InvalidWire, decode, encode, validate


class APIError(Exception):
    def __init__(self, status: int, problem: dict, retry_after: str | None):
        self.status = status
        self.problem = problem
        self.retry_after = retry_after
        super().__init__(problem["code"])


async def read_bytes(response: httpx.Response, limit: int) -> bytes:
    data = bytearray()
    async for chunk in response.aiter_bytes():
        if len(data) + len(chunk) > limit:
            raise InvalidWire("payload_too_large")
        data.extend(chunk)
    return bytes(data)


class Transport:
    def __init__(
        self, origin: str, token: Callable[[], str], *, transport: httpx.AsyncBaseTransport | None = None
    ):
        url = httpx.URL(origin)
        if (
            not url.host
            or url.userinfo
            or url.query
            or url.fragment
            or url.path != "/"
            or (
                url.scheme != "https"
                and not (url.scheme == "http" and url.host in ("127.0.0.1", "::1", "localhost"))
            )
        ):
            raise ValueError("Internal HTTPS origin or loopback required")
        self._http = httpx.AsyncClient(
            base_url=url, follow_redirects=False, trust_env=False, transport=transport, timeout=30.0
        )
        self._token = token

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self._http.aclose()

    @asynccontextmanager
    async def _open(self, name: str, values: dict) -> AsyncIterator[httpx.Response]:
        op = OPERATIONS[name]
        args = {k: v for k, v in values.items() if v is not None or k in op.request["required"]}
        validate(name, args)
        token = self._token()
        if not token or not token.isascii() or not token.isprintable() or " " in token:
            raise InvalidWire("missing_identity")
        accept = "text/event-stream" if op.response == "stream" else "application/json"
        headers = {"Authorization": "Bearer " + token, "Accept": accept, "Accept-Encoding": "identity"}
        path, params = op.path, {}
        for arg, field, loc in op.params:
            if arg not in args:
                continue
            if loc == "path":
                path = path.replace("{" + field + "}", quote(args[arg], safe=""))
            elif loc == "header":
                headers[field] = str(args[arg])
            else:
                params[field] = str(args[arg])
        content = None
        if "body" in args:
            content = encode(args["body"])
            headers["Content-Type"] = "application/json"
        async with self._http.stream(
            op.method, path, params=params, headers=headers, content=content
        ) as res:
            if res.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise InvalidWire("unsupported_encoding")
            media = res.headers.get("Content-Type", "").split(";")[0].lower()
            if res.status_code in op.errors and media == "application/json":
                problem = decode(await read_bytes(res, 65536))
                validate("Problem", problem)
                raise APIError(res.status_code, problem, res.headers.get("Retry-After"))
            if not (
                (res.status_code == op.status and media == accept)
                or (op.response == "stream" and res.status_code == 204)
            ):
                raise InvalidWire("unexpected_response")
            yield res

    async def _request(self, name: str, args: dict) -> Any:
        async with self._open(name, args) as response:
            obj = decode(await read_bytes(response, MAX_PAGE), MAX_PAGE)
            validate(OPERATIONS[name].response, obj)
            return obj
