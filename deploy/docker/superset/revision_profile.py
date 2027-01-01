"""Synthetic receiver. A private operator permit and the authenticated actor must agree."""

import io
import json
import os
import re
import runpy
import socket
import stat
import struct
from hashlib import sha256
from pathlib import Path
from time import time
from uuid import UUID

WIRE = runpy.run_path("/opt/kestrel/write_profile.py")
BASE = WIRE["BASE"]
prepare = BASE["prepare"]
refuse = WIRE["refuse"]
PERMIT = Path("/run/kestrel/bi-approvals/current")


def application_grant(action):
    target = PERMIT.with_name("access.sock")
    try:
        info = target.lstat()
        if (
            info.st_uid != 11001
            or info.st_gid != 1000
            or not stat.S_ISSOCK(info.st_mode)
            or info.st_mode & 7
        ):
            return False
        with socket.socket(socket.AF_UNIX) as remote:
            remote.settimeout(1)
            remote.connect(str(target))
            _, uid, _ = struct.unpack("3i", remote.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != 11001:
                return False
            remote.sendall(action)
            remote.shutdown(socket.SHUT_WR)
            with remote.makefile("rb") as stream:
                return stream.read(4) == b"ok\n"
    except OSError:
        return False


def metadata_connection():
    import psycopg2

    return psycopg2.connect(
        host="/run/kestrel/bi",
        port=54717,
        user="k_bi_meta",
        dbname="kestrel_bi_meta",
        connect_timeout=2,
        options="-c statement_timeout=1000",
    )


def readable(calibration):
    """Fail shut on drift or observer failure, even for an existing native session."""
    from contextlib import closing

    try:
        with closing(metadata_connection()) as db, db, db.cursor() as c:
            c.execute("SET TRANSACTION READ ONLY")
            if calibration:
                c.execute("SELECT to_regnamespace('qa_write') IS NULL")
                if c.fetchone() == (True,):
                    # Initial K27 verification uses one baseline chart. No drafts or data yet.
                    c.execute(
                        "SELECT NOT EXISTS(SELECT FROM public.dashboards) "
                        "AND (SELECT count(*) FROM (SELECT 1 FROM public.slices LIMIT 2) s)=1"
                    )
                    return c.fetchone() == (True,)
            c.execute("SELECT qa_write.read_allowed()")
            if c.fetchone() != (True,):
                return False
        return application_grant(b"read\n")
    except Exception:
        return False


def approved(app, env, body, dataset):
    from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request

    try:
        with app.request_context(env):
            verify_jwt_in_request(locations=["headers"])
            uid = int(get_jwt_identity())
        with open(PERMIT, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW)) as f:
            info = os.fstat(f.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != 11001
                or info.st_mode & 0o027
                or info.st_size > 1024
            ):
                return False
            grant = json.loads(f.read(1024))
        path, verb = env["PATH_INFO"], env["REQUEST_METHOD"]
        digest = sha256((verb + " " + path + "\n").encode() + body).hexdigest()
        if (
            grant["wire"] != digest
            or grant["actor"] != uid
            or not 0 < grant["expires"] - time() <= 10
            or grant["project"] != os.environ["KESTREL_DRAFT_PROJECT"]
        ):
            return False
        raw = json.loads(body)
        if type(raw) is not dict or raw.get("owners") != [uid]:
            return False
        marker = UUID(grant["marker"])
        target = UUID(grant["target"])
        step = grant["step"]
        native = None
        if path == "/api/v1/chart/":
            if (
                step not in ("chart_bar", "chart_table")
                or not WIRE["private_chart"](body, dataset)
                or raw.get("uuid") != str(marker)
            ):
                return False
        else:
            common = {"owners", "dashboard_title", "roles", "published"}
            if raw.get("published") is not False or raw.get("roles") != []:
                return False
            if verb == "POST":
                if (
                    step != "draft"
                    or set(raw) != common | {"uuid", "slug"}
                    or raw["uuid"] != str(marker)
                    or raw["slug"] != "kestrel-" + marker.hex
                ):
                    return False
            else:
                if step != "layout" or set(raw) != common | {"json_metadata"} or marker == target:
                    return False
                native = int(path.split("/")[-1])
                metadata = json.loads(raw["json_metadata"])
                if set(metadata) != {"positions"} or "ROW-" + marker.hex not in metadata["positions"]:
                    return False
        db = metadata_connection()
        try:
            with db, db.cursor() as c:
                c.execute("SET LOCAL statement_timeout='1s'")
                c.execute(
                    "SELECT qa_write.authorize(%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        uid,
                        grant["source"],
                        str(marker),
                        step,
                        digest,
                        str(target),
                        native,
                        grant["previous"],
                    ),
                )
                return c.fetchone() == (True,)
        finally:
            db.close()
    except Exception:
        return False


def limited(app, dataset, chart, *, local):
    read = WIRE["limited"](app, dataset, chart, local=local)
    baseline = {
        "/api/v1/chart/",
        f"/api/v1/chart/{chart}",
        "/api/v1/dataset/",
        f"/api/v1/dataset/{dataset}",
    }

    def serve(env, respond):
        path = env.get("PATH_INFO", "")
        verb = env.get("REQUEST_METHOD")
        if (
            (
                verb == "GET"
                and path.startswith(("/api/v1/chart/", "/api/v1/dataset/", "/api/v1/dashboard/"))
            )
            or (verb == "POST" and path == "/api/v1/chart/data")
        ) and not readable(path in baseline):
            return refuse(respond, "403 Forbidden")
        get = verb == "GET" and re.fullmatch(r"/api/v1/dashboard/(?:[1-9][0-9]{0,9}(?:/charts)?)?", path)
        post = verb == "POST" and path in ("/api/v1/dashboard/", "/api/v1/chart/")
        update = verb == "PUT" and re.fullmatch(r"/api/v1/dashboard/[1-9][0-9]{0,9}", path)
        if not (get or post or update):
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
        if not get:
            length = env.get("CONTENT_LENGTH", "")
            if (
                not PERMIT.exists()
                or env.get("CONTENT_TYPE") != "application/json"
                or not re.fullmatch("[1-9][0-9]{0,3}", length)
                or int(length) > 8192
            ):
                return refuse(respond)
            body = env["wsgi.input"].read(int(length))
            if (
                len(body) != int(length)
                or not application_grant(b"write\n")
                or not approved(app, env, body, dataset)
            ):
                return refuse(respond, "403 Forbidden")
            env["wsgi.input"] = io.BytesIO(body)
        return BASE["private_response"](app, env, respond, code="201 " if post else "200 ")

    return serve
