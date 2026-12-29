"""Synthetic-only, loopback development service. Launch with python -m apps.mock_inference."""

import os
import secrets
from uuid import UUID

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from src.kestrel.adapters.inference.fixture import ALIAS, FIXTURES, Chat, complete
from src.kestrel.http.body import body
from src.kestrel.http.contract import InvalidWire


def authorized_app(secret: str, *, require_correlation=False) -> FastAPI:
    if len(secret) < 32 or not secret.isascii() or not secret.isalnum():
        raise ValueError("Provide an isolated alphanumeric development secret of at least 32 characters")
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def authorize(request: Request, call_next):
        auth = request.headers.getlist("authorization")
        identifiers = request.headers.getlist("x-correlation-id")
        if (
            request.query_params
            or len(auth) != 1
            or not auth[0].isascii()
            or not secrets.compare_digest(auth[0], "Bearer " + secret)
        ):
            response = JSONResponse(
                {"error": "unauthenticated"}, status_code=401, headers={"WWW-Authenticate": "Bearer"}
            )
        else:
            try:
                if (identifiers or require_correlation) and (
                    len(identifiers) != 1 or str(UUID(identifiers[0], version=4)) != identifiers[0]
                ):
                    raise ValueError
            except ValueError:
                response = JSONResponse({"error": "invalid_correlation"}, status_code=400)
            else:
                response = await call_next(request)
                if identifiers:
                    response.headers["X-Correlation-ID"] = identifiers[0]
        response.headers["Cache-Control"] = "private, no-store"
        return response

    return app


def create_mock(secret: str) -> FastAPI:
    app = authorized_app(secret)

    @app.get("/health")
    async def health():
        return {"model": ALIAS, "fixtures": len(FIXTURES), "synthetic": True}

    @app.post("/v1/chat/completions")
    async def completions(request: Request):
        try:
            chat = Chat.model_validate(await body(request, required=True))
            return complete(chat)
        except ValidationError:
            return JSONResponse({"error": "invalid_fields"}, status_code=422)
        except InvalidWire as exc:
            code = str(exc)
            status = {
                "media_type": 415,
                "payload_too_large": 413,
                "duplicate_key": 400,
                "malformed_json": 400,
            }.get(code, 422)
            return JSONResponse({"error": code}, status_code=status)

    return app


if __name__ == "__main__":
    uvicorn.run(
        create_mock(os.environ.get("KESTREL_MOCK_TOKEN", "")),
        host="127.0.0.1",
        port=8711,
        access_log=False,
        proxy_headers=False,
    )
