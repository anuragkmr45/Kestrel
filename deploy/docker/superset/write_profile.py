"""R12 laboratory. Consuming a trusted single-use permit is required even for an owner."""

import io
import json
import os
import re
import runpy
from hashlib import sha256

BASE = runpy.run_path("/opt/kestrel/read_profile.py")
prepare = BASE["prepare"]


def private_chart(body, dataset):
    try:
        doc = json.loads(body)
    except (UnicodeError, ValueError, RecursionError):
        return False
    return (
        type(doc) is dict
        and set(doc)
        == {
            "uuid",
            "slice_name",
            "description",
            "viz_type",
            "datasource_id",
            "datasource_type",
            "owners",
            "params",
            "query_context",
            "dashboards",
        }
        and doc["datasource_type"] == "table"
        and type(doc["datasource_id"]) is int
        and doc["datasource_id"] == dataset
        and doc["dashboards"] == []
        and type(doc["owners"]) is list
        and len(doc["owners"]) == 1
    )


def refuse(respond, code="405 Method Not Allowed"):
    respond(code, [("Content-Length", "0"), ("Cache-Control", "private, no-store")])
    return [b""]


def allowed(app, env, body):
    import psycopg2
    from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request

    try:
        # Require both the native token here and the normal framework security check at POST.
        with app.request_context(env):
            verify_jwt_in_request(locations=["headers"])
            uid = get_jwt_identity()
            if not re.fullmatch("[1-9][0-9]{0,9}", str(uid)):
                return False
        db = psycopg2.connect(
            host="/run/kestrel/bi",
            port=54717,
            user="k_bi_meta",
            dbname="kestrel_bi_meta",
            connect_timeout=2,
        )
        try:
            with db, db.cursor() as c:
                c.execute("SET LOCAL statement_timeout='1s'")
                c.execute(
                    "SELECT qa_write.consume(%s,%s,%s)",
                    (os.environ["KESTREL_DRAFT_PROJECT"], int(uid), sha256(body).hexdigest()),
                )
                return c.fetchone() == (True,)
        finally:
            db.close()
    except Exception:
        return False


def limited(app, dataset, chart, *, local):
    read = BASE["limited"](app, dataset, chart, local=local)

    def serve(env, respond):
        path = env.get("PATH_INFO", "")
        write = path == "/api/v1/chart/" and env.get("REQUEST_METHOD") == "POST"
        csrf = path == "/api/v1/security/csrf_token/" and env.get("REQUEST_METHOD") == "GET"
        if (
            not csrf
            and not write
            and not (
                env.get("REQUEST_METHOD") == "GET"
                and re.fullmatch(r"/api/v1/chart/[1-9][0-9]{0,9}", path)
            )
        ):
            return read(env, respond)
        if (
            local != "<local>"
            or env.get("REMOTE_ADDR") != local
            or env.get("wsgi.url_scheme") != "https"
            or not env.get("HTTP_AUTHORIZATION", "").startswith("Bearer ")
            or env.get("QUERY_STRING")
            or "HTTP_X_HTTP_METHOD_OVERRIDE" in env
            or "HTTP_TRANSFER_ENCODING" in env
            or "HTTP_CONTENT_ENCODING" in env
            or "CONTENT_ENCODING" in env
        ):
            return refuse(respond)
        if write:
            length = env.get("CONTENT_LENGTH", "")
            if (
                env.get("CONTENT_TYPE") != "application/json"
                or not re.fullmatch("[1-9][0-9]{0,3}", length)
                or int(length) > 8192
            ):
                return refuse(respond)
            body = env["wsgi.input"].read(int(length))
            if len(body) != int(length) or not private_chart(body, dataset):
                return refuse(respond)
            if not allowed(app, env, body):
                return refuse(respond, "403 Forbidden")
            env["wsgi.input"] = io.BytesIO(body)
        return BASE["private_response"](
            app, env, respond, code="201 " if write else "200 ", session=csrf
        )

    return serve
