"""Opt-in K27 integration against a real, ephemeral, Mac-only Superset process."""

import argparse
import json
import os
import secrets
import select
import ssl
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import httpx
from psycopg.errors import InsufficientPrivilege

from checks.bi_grants import review
from checks.bi_visibility import BINDINGS, INDIA, VIEWER, Fixture, Unverified, check, distinct, require
from checks.install import ROOT, WAREHOUSE, connect, install
from checks.isolated_pg import disposable
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.store import service_pool
from tests.integration.test_private_inference import issue

BI = ROOT / "apps/bi"
META = "kestrel_bi_meta"
DENY_OUTBOUND = '(version 1)(allow default)(deny network-outbound (remote ip "*:*"))'


def provision():
    with connect("postgres") as admin:
        admin.execute("CREATE ROLE k_bi_meta LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS CONNECTION LIMIT 4")
        admin.execute("CREATE DATABASE kestrel_bi_meta OWNER k_bi_meta TEMPLATE template0")
        admin.execute("REVOKE ALL ON DATABASE kestrel_bi_meta FROM PUBLIC")
        admin.execute(
            "CREATE ROLE k_bi_reader LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS CONNECTION LIMIT 1"
        )
        admin.execute("ALTER ROLE k_bi_reader SET default_transaction_read_only=on")
        admin.execute("ALTER ROLE k_bi_reader SET statement_timeout='3s'")
        admin.execute("ALTER ROLE k_bi_reader SET lock_timeout='1s'")
        admin.execute("GRANT CONNECT ON DATABASE kestrel_warehouse TO k_bi_reader")
    with connect(WAREHOUSE) as admin:
        admin.execute((BI / "fixture.sql").read_text())
    with connect(WAREHOUSE, "k_bi_reader") as reader:
        require(reader.execute("SHOW transaction_read_only").fetchone() == ("on",), "reader_mode")
        require(
            reader.execute("SELECT * FROM bi_fixture.sales LIMIT 3").fetchall() == [(2025, 400)],
            "projection",
        )
        for statement in (
            "SELECT * FROM sales_source.daily LIMIT 0",
            "SELECT * FROM bi_fixture.projection LIMIT 0",
            "SELECT * FROM kestrel_jobs.receipts LIMIT 0",
            "UPDATE bi_fixture.projection SET inr=0 WHERE false",
        ):
            with reader.transaction(force_rollback=True):
                reader.execute("SET TRANSACTION READ WRITE")
                try:
                    reader.execute(statement)
                except InsufficientPrivilege:
                    continue
                raise Unverified("warehouse_permissions")
        require(
            reader.execute(
                "SELECT has_table_privilege(current_user,'bi_fixture.sales','UPDATE,INSERT,DELETE')"
            ).fetchone()
            == (False,),
            "view_privileges",
        )


@contextmanager
def server(python):
    root = Path(os.environ["PGHOST"])
    issue(root)
    env = {
        "KESTREL_BI": "disposable",
        "PGHOST": str(root),
        "PGPORT": "54717",
        "LANG": "en_US.UTF-8",
        "HOME": str(root),
        "TMPDIR": str(root),
        "PATH": "/usr/bin:/bin",
        "SUPERSET_HOME": str(root),
        "SUPERSET_CONFIG_PATH": str(BI / "lab_config.py"),
    }
    passwords = {who: secrets.token_urlsafe(48) for who in (INDIA, VIEWER)}
    ctx = ssl.create_default_context(cafile=root / "issuer.crt")
    ctx.load_cert_chain(root / "worker.crt", root / "worker.key")
    with subprocess.Popen(
        ["/usr/bin/sandbox-exec", "-p", DENY_OUTBOUND, python.absolute(), "-IB", BI / "lab.py"],
        cwd=root,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as child:
        try:
            child.stdin.write(json.dumps(list(passwords.values())).encode() + b"\n")
            child.stdin.close()
            require(bool(select.select([child.stdout], [], [], 100)[0]), "startup_timeout")
            info = json.loads(child.stdout.readline(512))
            if info.get("refused"):
                raise Unverified("server_start")
            port, database, dataset, chart = info["ready"]
            require(type(port) is int and 1024 <= port <= 65535, "server_binding")
            fixture = Fixture(
                f"https://127.0.0.1:{port}",
                database,
                dataset,
                chart,
                "sales",
                "bi_fixture",
                "superset-6.1.0-" + secrets.token_hex(16),
                "KestrelRead",
            )
            yield fixture, passwords, ctx
        finally:
            child.terminate()
            try:
                child.wait(5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(5)


def login(fixture, ctx, who, password):
    with httpx.Client(
        base_url=fixture.origin,
        verify=ctx,
        trust_env=False,
        timeout=5,
        headers={"Accept-Encoding": "identity"},
    ) as client:
        with client.stream(
            "POST",
            "/api/v1/security/login",
            json={
                "username": BINDINGS[who][2],
                "password": password,
                "provider": "db",
                "refresh": False,
            },
        ) as response:
            require(
                response.status_code == 200
                and response.headers.get("content-encoding", "identity") == "identity",
                "session",
            )
            body = bytearray()
            for chunk in response.iter_bytes(4096):
                require(len(body) + len(chunk) <= 8192, "token_limit")
                body.extend(chunk)
            token = json.loads(body, object_pairs_hook=distinct)["access_token"]
            require(type(token) is str and token.isascii() and 32 <= len(token) <= 4096, "token")
            return token


def changed_grants(meta, operator):
    # Change independent facts in the fresh lab only. Never modify a running site.
    def refused(who, code):
        try:
            operator(who)
        except Unverified as exc:
            if str(exc) == code:
                return
            raise
        raise Unverified("review_stale")

    meta.execute("""WITH g AS (INSERT INTO ab_group (id,name) VALUES (-1,'hidden') RETURNING id)
        INSERT INTO ab_user_group(id,group_id,user_id) SELECT -1, g.id, u.id FROM g,ab_user u WHERE u.username='kestrel_viewer'""")
    refused(VIEWER, "operator_accounts")
    meta.execute(
        "DELETE FROM ab_user_group WHERE group_id=(SELECT id FROM ab_group WHERE name='hidden')"
    )
    meta.execute("""INSERT INTO ab_permission_view_role (id,role_id,permission_view_id)
        SELECT -1,v.id,p.permission_view_id FROM ab_role v,ab_role o JOIN ab_permission_view_role p ON p.role_id=o.id
        WHERE v.name='KestrelViewer' AND o.name='KestrelIndia'""")
    refused(VIEWER, "operator_permissions")
    meta.execute(
        "DELETE FROM ab_permission_view_role WHERE role_id=(SELECT id FROM ab_role WHERE name='KestrelViewer')"
    )
    operator(VIEWER)
    meta.execute("UPDATE ab_user SET active=false WHERE username='kestrel_india'")
    refused(INDIA, "operator_accounts")


def exercise(python):
    install()
    provision()
    with (
        server(python) as (fixture, passwords, ctx),
        connect(META) as meta,
        service_pool("k_api") as pool,
    ):
        issuer = SyntheticIssuer(environment="development")
        resolver = Identity(issuer, pool)
        local = {INDIA: issuer.issue("synthetic-india"), VIEWER: issuer.issue("synthetic-viewer")}

        def resolve(who):
            return resolver.resolve(local[who], "getDashboard")

        revisions = {who: resolve(who).policy_revision for who in local}
        tokens = {who: login(fixture, ctx, who, passwords.pop(who)) for who in local}

        def operator(who):
            return review(meta, who, fixture, revisions[who], os.environ["PGHOST"], 54717)

        denials = check(
            fixture,
            resolve,
            revisions,
            tokens,
            operator_review=operator,
            transport=httpx.HTTPTransport(verify=ctx, trust_env=False),
        )
        with httpx.Client(base_url=fixture.origin, verify=ctx, trust_env=False) as client:
            client.headers["Authorization"] = "Bearer " + tokens[INDIA]
            for path in ("chart/", "dashboard/", "sqllab/execute/"):
                require(client.post("/api/v1/" + path, json={}).status_code == 405, "route_open")
        changed_grants(meta, operator)
        with connect(WAREHOUSE) as db:
            db.execute(
                "UPDATE sales_source.grants SET revoked_at=clock_timestamp() WHERE principal_id=%s",
                (INDIA,),
            )
        with connect(WAREHOUSE, "k_bi_reader") as reader:
            require(
                reader.execute("SELECT 1 FROM bi_fixture.sales LIMIT 1").fetchone() is None,
                "stale_projection",
            )
        print("PASS K27 active sessions, role and discovery checks, owner repeat. Viewer", *denials)
        print(
            "PASS hidden group, unexpected grant, disabled owner, write isolation and source revocation"
        )


def run(python):
    os.umask(0o077)
    with disposable(ROOT / ".private/pg17/bin", bi=True) as (_, invoke):
        invoke(sys.executable, "-B", "-m", "checks.bi_lab", "--child", "--python", str(python))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, default=ROOT / ".private/k27/.venv/bin/python")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    (exercise if args.child else run)(args.python)
