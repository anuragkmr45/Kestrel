"""Bound the byte stream before parsing JSON or validating request fields."""

from fastapi import Request

from .contract import MAX_BODY, InvalidWire, decode


async def body(request: Request, *, required: bool) -> dict | None:
    if "content-encoding" in request.headers:
        raise InvalidWire("media_type")
    if required:
        types = request.headers.getlist("content-type")
        if len(types) != 1 or types[0].lower().replace(" ", "") not in {
            "application/json",
            "application/json;charset=utf-8",
        }:
            raise InvalidWire("media_type")
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > MAX_BODY:
            raise InvalidWire("payload_too_large")
        chunks.extend(chunk)
    if not required:
        if chunks:
            raise InvalidWire("unexpected_body")
        return None
    result = decode(bytes(chunks))
    if not isinstance(result, dict):
        raise InvalidWire("invalid_fields")
    return result
