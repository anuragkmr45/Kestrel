"""Docker K28 override for a fresh local QA project. Keep the K27 receiver immutable."""

import io
import os
import re
import runpy
from pathlib import Path

BASE = Path("/opt/kestrel")
READER = runpy.run_path(str(BASE / "reader.py"))
QUERY = runpy.run_path(str(BASE / "bi_query.py"))["query"]


def require_qa():
    if os.environ.get("KESTREL_BI") != "compose_synthetic" or not re.fullmatch(
        r"kestrel-qa-[0-9a-f]{16}", os.environ.get("KESTREL_DRAFT_PROJECT", "")
    ):
        raise RuntimeError("Isolated dashboard QA project required")


def prepare(app, passwords):
    require_qa()
    return READER["prepare"](app, passwords, draft=True)


def limited(app, dataset, chart, *, local):
    require_qa()
    if local != "<local>":
        raise RuntimeError("Unix socket required")
    read = READER["limited"](app, dataset, chart, local=local)
    allowed = {QUERY(dataset, k) for k in ("bar", "table")}

    def serve(environ, respond):
        if environ.get("PATH_INFO") != "/api/v1/chart/data":
            return read(environ, respond)
        length = environ.get("CONTENT_LENGTH", "")
        if (
            environ.get("REQUEST_METHOD") != "POST"
            or environ.get("REMOTE_ADDR") != local
            or environ.get("wsgi.url_scheme") != "https"
            or environ.get("QUERY_STRING")
            or "HTTP_X_HTTP_METHOD_OVERRIDE" in environ
            or "HTTP_TRANSFER_ENCODING" in environ
            or "HTTP_CONTENT_ENCODING" in environ
            or "CONTENT_ENCODING" in environ
            or environ.get("CONTENT_TYPE") != "application/json"
            or length not in {str(len(q)) for q in allowed}
            or (body := environ["wsgi.input"].read(int(length))) not in allowed
            or len(body) != int(length)
        ):
            respond(
                "405 Method Not Allowed",
                [("Content-Length", "0"), ("Cache-Control", "private, no-store")],
            )
            return [b""]
        environ["wsgi.input"] = io.BytesIO(body)
        return private_response(app, environ, respond)

    return serve


def private_response(app, environ, respond, code="200 ", *, session=False):
    # Framework errors may describe a private dataset. No detail may cross this boundary.
    accepted = False

    def private(status, headers, exc_info=None):
        nonlocal accepted
        accepted = status.startswith(code)
        allowed = {"content-length", "content-type"}
        if session:
            allowed.add("set-cookie")
        safe = (
            [(key, value) for key, value in headers if key.lower() in allowed]
            if accepted
            else [("Content-Length", "0")]
        )
        safe.extend([("Cache-Control", "private, no-store"), ("X-Content-Type-Options", "nosniff")])
        return respond(status, safe, exc_info)

    source = app(environ, private)

    def scrub():
        try:
            for chunk in source:
                if accepted:
                    yield chunk
        finally:
            if hasattr(source, "close"):
                source.close()

    return scrub()
