"""Operator setup and HTTP boundary shared by the two synthetic Superset checks."""

import json
import logging
import os
import ssl
import sys
import traceback
from importlib.metadata import version
from pathlib import Path


def prepare(app, passwords, *, draft=False):
    from flask_migrate import upgrade
    from superset import appbuilder, db
    from superset import security_manager as sm
    from superset.connectors.sqla.models import SqlaTable
    from superset.models.core import Database
    from superset.models.slice import Slice

    with app.app_context():
        upgrade(directory=str(Path(app.root_path) / "migrations"))
        appbuilder.add_permissions(update_perms=True)
        sm.sync_role_definitions()
        db.session.commit()
        if sm.builtin_roles or sm.find_role("Public").permissions:
            raise RuntimeError("Unexpected base roles")
        if sm.find_user(username="kestrel_india") or sm.find_user(username="kestrel_viewer"):
            # Never reset an existing identity, grant or password, even on a partial first start.
            database = db.session.query(Database).filter_by(database_name="KestrelSynthetic").one()
            dataset = (
                db.session.query(SqlaTable)
                .filter_by(table_name="sales", schema="bi_fixture", database_id=database.id)
                .one()
            )
            chart = (
                db.session.query(Slice)
                .filter_by(
                    slice_name="Private synthetic chart",
                    datasource_id=dataset.id,
                    datasource_type="table",
                )
                .one()
            )
            return database.id, dataset.id, chart.id
        # Stock Gamma includes chart, dashboard and sharing actions. Leave it intact and unused.
        reader = sm.add_role("KestrelRead")
        for resource in ("Chart", "Dataset", "CurrentUserRestApi"):
            permission = sm.find_permission_view_menu("can_read", resource)
            if not permission:
                raise RuntimeError("Missing read permission")
            sm.add_permission_role(reader, permission)
        users = []
        for (name, role), password in zip(
            (("kestrel_india", "KestrelIndia"), ("kestrel_viewer", "KestrelViewer")),
            passwords,
            strict=True,
        ):
            if type(password) is not str or not 40 <= len(password) <= 100:
                raise RuntimeError("Ephemeral identity required")
            account = sm.add_user(
                name,
                "Synthetic",
                "Lab",
                name + "@example.invalid",
                [reader, sm.add_role(role)],
                password=password,
            )
            if not account:
                raise RuntimeError("Cannot create fixture user")
            users.append(account)
        owner, _ = users
        database = Database(
            database_name="KestrelSynthetic",
            expose_in_sqllab=False,
            allow_dml=False,
            allow_ctas=False,
            allow_cvas=False,
            allow_file_upload=False,
        )
        database.set_sqlalchemy_uri(app.config["KESTREL_SOURCE"])
        db.session.add(database)
        db.session.commit()
        dataset = SqlaTable(
            table_name="sales",
            schema="bi_fixture",
            database=database,
            owners=[owner],
        )
        db.session.add(dataset)
        db.session.commit()
        dataset.fetch_metadata()
        db.session.commit()
        fields = (
            ["product_id", "inr_2025", "inr_2024", "rank_order"] if draft else ["report_year", "inr"]
        )
        if {col.column_name for col in dataset.columns} != set(fields):
            raise RuntimeError("Unexpected physical fields")
        view = sm.find_permission_view_menu("datasource_access", dataset.get_perm())
        if not view:
            raise RuntimeError("Missing permission")
        sm.add_permission_role(sm.find_role("KestrelIndia"), view)
        chart = Slice(
            slice_name="Private synthetic chart",
            viz_type="table",
            datasource_id=dataset.id,
            datasource_type="table",
            owners=[owner],
            params=json.dumps(
                {
                    "datasource": f"{dataset.id}__table",
                    "viz_type": "table",
                    "query_mode": "raw",
                    "all_columns": fields,
                    "row_limit": 5 if draft else 2,
                }
            ),
        )
        db.session.add(chart)
        db.session.commit()
        return database.id, dataset.id, chart.id


def _discovery(app, environ, respond):
    """Superset list metadata can include UI fields even with zero authorized items."""
    status = None
    media = None

    def capture(value, headers, exc_info=None):
        nonlocal status, media
        status = value
        media = {k.lower(): v for k, v in headers}.get("content-type", "").split(";")[0]

    body = bytearray()
    source = app(environ, capture)
    try:
        for part in source:
            if len(body) + len(part) > 256 * 1024:
                status = None
                break
            body.extend(part)
    finally:
        if hasattr(source, "close"):
            source.close()
    headers = [("Cache-Control", "private, no-store"), ("X-Content-Type-Options", "nosniff")]
    if status and status.startswith("200 ") and media == "application/json":
        try:
            value = json.loads(body)
            rows = value["result"]
            ids = [row["id"] for row in rows]
            if (
                type(rows) is list
                and len(rows) <= 100
                and type(value["count"]) is int
                and value["count"] == len(ids)
                and all(type(i) is int and i > 0 for i in ids)
                and len(set(ids)) == len(ids)
                and value.get("ids", ids) == ids
            ):
                clean = json.dumps(
                    {"count": len(ids), "ids": ids, "result": [{"id": i} for i in ids]},
                    separators=(",", ":"),
                ).encode()
                respond(
                    "200 OK",
                    headers
                    + [("Content-Type", "application/json"), ("Content-Length", str(len(clean)))],
                )
                return [clean]
        except (ValueError, TypeError, KeyError, RecursionError):
            pass
    denied = {"401": "401 Unauthorized", "403": "403 Forbidden", "404": "404 Not Found"}
    respond(
        denied.get((status or "")[:3], "503 Service Unavailable"), headers + [("Content-Length", "0")]
    )
    return [b""]


def private_response(app, environ, respond, code="200 ", *, session=False):
    if environ.get("REQUEST_METHOD") == "GET" and environ.get("PATH_INFO") in (
        "/api/v1/chart/",
        "/api/v1/dataset/",
        "/api/v1/dashboard/",
    ):
        return _discovery(app, environ, respond)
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


def limited(app, dataset, chart, *, local="127.0.0.1", draft=False):
    paths = {
        "/api/v1/security/login": "POST",
        "/api/v1/me/": "GET",
        "/api/v1/me/roles/": "GET",
        "/api/v1/chart/": "GET",
        "/api/v1/dataset/": "GET",
        f"/api/v1/chart/{chart}": "GET",
        f"/api/v1/dataset/{dataset}": "GET",
    }

    if draft:
        import io
        import runpy

        if os.environ.get("KESTREL_BI") != "disposable" or local != "127.0.0.1":
            raise RuntimeError("Draft lab only")
        query = runpy.run_path(
            str(Path(__file__).resolve().parents[2] / "src/kestrel/adapters/bi_query.py")
        )["query"]
        allowed = {query(dataset, kind) for kind in ("bar", "table")}
        paths["/api/v1/chart/data"] = "POST"

    def serve(environ, respond):
        if (
            environ.get("REMOTE_ADDR") != local
            or environ.get("wsgi.url_scheme") != "https"
            or environ.get("QUERY_STRING")
            or paths.get(environ.get("PATH_INFO")) != environ["REQUEST_METHOD"]
            or "HTTP_X_HTTP_METHOD_OVERRIDE" in environ
        ):
            respond(
                "405 Method Not Allowed",
                [("Content-Length", "0"), ("Cache-Control", "private, no-store")],
            )
            return [b""]
        if draft and environ["PATH_INFO"] == "/api/v1/chart/data":
            length = environ.get("CONTENT_LENGTH", "")
            if (
                environ.get("CONTENT_TYPE") != "application/json"
                or "HTTP_TRANSFER_ENCODING" in environ
                or length not in {str(len(b)) for b in allowed}
                or (body := environ["wsgi.input"].read(int(length))) not in allowed
            ):
                respond(
                    "405 Method Not Allowed",
                    [("Content-Length", "0"), ("Cache-Control", "private, no-store")],
                )
                return [b""]
            environ["wsgi.input"] = io.BytesIO(body)
        return private_response(app, environ, respond)

    return serve


def run():
    if not sys.flags.isolated or version("apache-superset") != "6.1.0":
        raise RuntimeError("Isolated pinned interpreter required")
    from superset.app import create_app
    from werkzeug.serving import make_server

    app = create_app()
    draft = os.environ.get("KESTREL_BI_DRAFT") == "1"
    database, dataset, chart = prepare(app, json.loads(sys.stdin.buffer.readline(512)), draft=draft)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations("issuer.crt")
    ctx.load_cert_chain("peer.crt", "peer.key")
    with make_server(
        "127.0.0.1", 0, limited(app, dataset, chart, draft=draft), ssl_context=ctx
    ) as server:
        signal({"ready": [server.server_port, database, dataset, chart]})
        server.serve_forever()


if __name__ == "__main__":
    # The private pipe transports only the numeric binding or a sanitized startup diagnostic.
    pipe = os.fdopen(os.dup(1), "w")

    def signal(value):
        print(json.dumps(value), file=pipe, flush=True)

    with open(os.devnull, "w") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    logging.disable(logging.CRITICAL)
    try:
        run()
    except BaseException as exc:  # noqa: BLE001 - emit only sanitized startup diagnostics
        frames = traceback.extract_tb(exc.__traceback__)[-5:]
        signal(
            {
                "refused": type(exc).__name__,
                "frames": [[Path(f.filename).name, f.lineno] for f in frames],
            }
        )
        sys.exit(1)
