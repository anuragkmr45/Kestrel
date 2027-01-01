"""One-shot installer for the separate Compose synthetic stores. Accept no connection arguments."""

import os
import re
import sys
from contextlib import contextmanager
from hashlib import sha256

import psycopg
from psycopg import sql

from checks.catalogue import refresh, upgrade_sales
from checks.identities import seed
from checks.install import CONTROL, MIGRATIONS, OWNERS, ROOT, WAREHOUSE, migrate
from src.kestrel.deployment import PORT, volume

META = "kestrel_bi_meta"
DATABASE = {"control": CONTROL, "warehouse": WAREHOUSE, "bi": META}
OWNER = {**OWNERS, META: "k_bi_meta"}
# Zero means a non-login object owner, publisher or API-compatibility role.
ROLES = {
    "control": {"k_control_owner": 0, "k_catalogue": 0, "k_api": 4, "k_worker": 4},
    "warehouse": {
        "k_warehouse_owner": 0,
        "k_reader": 0,
        "k_results": 1,
        "k_executor": 1,
        "k_bi_reader": 1,
    },
    "bi": {"k_bi_meta": 5, "k_bi_review": 1},
}
READERS = {"k_results", "k_bi_reader", "k_bi_review"}


def expect(ok, reason):
    if not ok:
        raise RuntimeError(reason)


@contextmanager
def admin(service, dbname):
    expect(dbname in ("postgres", DATABASE[service]), "Database mismatch")
    with psycopg.connect(
        user="postgres",
        host=str(volume(service, 11003)),
        dbname=dbname,
        port=PORT,
        connect_timeout=4,
        autocommit=True,
        application_name="kestrel-setup",
    ) as db:
        expect(
            db.info.server_version // 10000 == 17
            and db.execute(
                """SELECT inet_server_addr(), current_setting('listen_addresses'),
               current_setting('kestrel.instance'), current_setting('data_checksums'),current_user"""
            ).fetchone()
            == (None, "", service, "on", "postgres"),
            "Wrong synthetic database cluster",
        )
        db.execute("SET statement_timeout='60s';SET lock_timeout='5s'")
        yield db


def roles(c, service):
    schema = {"control": "kestrel", "warehouse": "certified", "bi": "public"}[service]
    for name, limit in ROLES[service].items():
        role = sql.Identifier(name)
        row = c.execute(
            """SELECT rolcanlogin,rolconnlimit,
           rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolinherit OR rolreplication
           OR EXISTS (SELECT FROM pg_auth_members m WHERE m.member=r.oid)
           FROM pg_roles r WHERE rolname=%s""",
            (name,),
        ).fetchone()
        if row:
            expect(row == (bool(limit), limit or -1, False), "Unexpected role privileges")
        else:
            mode = (
                sql.SQL("LOGIN CONNECTION LIMIT {}").format(sql.Literal(limit))
                if limit
                else sql.SQL("NOLOGIN")
            )
            c.execute(sql.SQL("CREATE ROLE {} NOINHERIT NOSUPERUSER NOBYPASSRLS {}").format(role, mode))
        if limit and service != "bi":
            c.execute(
                sql.SQL("ALTER ROLE {} SET search_path=pg_catalog,{}").format(
                    role, sql.Identifier(schema)
                )
            )
        if name in READERS:
            c.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only=on").format(role))
        if name == "k_bi_reader":
            c.execute(
                "ALTER ROLE k_bi_reader SET statement_timeout='3s'; ALTER ROLE k_bi_reader SET lock_timeout='1s'"
            )


def create_database(c, service):
    name = DATABASE[service]
    db, owner = sql.Identifier(name), sql.Identifier(OWNER[name])
    with c.transaction():
        roles(c, service)
        c.execute("REVOKE ALL ON DATABASE postgres FROM PUBLIC")
    row = c.execute(
        "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=%s", (name,)
    ).fetchone()
    if not row:
        c.execute(
            sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0 ENCODING 'UTF8'").format(db, owner)
        )
    else:
        expect(row == (OWNER[name],), "Database owner changed")
    with c.transaction():
        c.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(db))
        grantees = [sql.Identifier(role) for role, limit in ROLES[service].items() if limit]
        c.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, sql.SQL(",").join(grantees)))
        if service == "warehouse":
            c.execute("ALTER DATABASE kestrel_warehouse CONNECTION LIMIT 2")


def manifest(paths):
    return [(p, sha256((ROOT / p).read_bytes()).hexdigest()) for p in paths]


def install_schema(db, service):
    name = DATABASE[service]
    db.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    if service == "bi":
        # Superset's own schema migrations run once under its unprivileged owner.
        return
    db.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(OWNER[name])))
    with db.transaction():
        db.execute("CREATE SCHEMA IF NOT EXISTS installation")
        db.execute("""CREATE TABLE IF NOT EXISTS installation.ledger (
            version text PRIMARY KEY, path text NOT NULL UNIQUE,digest text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT clock_timestamp())""")
        db.execute("CREATE TABLE IF NOT EXISTS installation.seeds (id text PRIMARY KEY)")
    paths = MIGRATIONS[name]
    installed = db.execute(
        "SELECT path,digest FROM installation.ledger ORDER BY version LIMIT %s", (len(paths) + 1,)
    ).fetchall()
    expect(
        installed == manifest(paths)[: len(installed)],
        "Unrecognized, newer or modified migration history",
    )
    for path in paths:
        migrate(db, path)
    if name == CONTROL:
        with db.transaction():
            first = db.execute("""INSERT INTO installation.seeds VALUES ('synthetic-v1')
                ON CONFLICT DO NOTHING RETURNING id""").fetchone()
            if first:
                seed(db)
                db.execute("RESET ROLE")
                refresh(db)
            else:
                db.execute("RESET ROLE")
                upgrade_sales(db)
    db.execute("RESET ROLE")


def prepare(service):
    with admin(service, "postgres") as c:
        c.execute("SELECT pg_advisory_lock(196023,6)")
        create_database(c, service)
        with admin(service, DATABASE[service]) as db:
            install_schema(db, service)
    print("READY", service, flush=True)


def prepare_empty(service):
    """Create roles and one empty restore target. Refuse any in-place restore."""
    expect(
        service in DATABASE
        and re.fullmatch(r"kestrel-qa-[0-9a-f]{16}", os.environ.get("KESTREL_QA_PROJECT", "")),
        "Isolated restore project required",
    )
    with admin(service, "postgres") as c:
        c.execute("SELECT pg_advisory_lock(196023,6)")
        expect(
            c.execute(
                """SELECT NOT EXISTS(SELECT FROM pg_database WHERE datname NOT IN
                   ('postgres','template0','template1')) AND NOT EXISTS(
                   SELECT FROM pg_roles WHERE rolname<>'postgres' AND left(rolname,3)<>'pg_')"""
            ).fetchone()
            == (True,),
            "Fresh PostgreSQL instance required",
        )
        create_database(c, service)
    print("EMPTY", service, flush=True)


def main(scope):
    if scope in ("restore-control", "restore-warehouse", "restore-bi"):
        prepare_empty(scope.removeprefix("restore-"))
    elif scope == "core":
        for service in ("control", "warehouse"):
            prepare(service)
    elif scope == "bi":
        prepare("bi")
        with admin("warehouse", WAREHOUSE) as db:
            db.execute("SELECT pg_advisory_lock(196023,27)")
            source = (ROOT / "apps/bi/fixture.sql").read_text()
            key = "bi-visibility-" + sha256(source.encode()).hexdigest()
            exists = db.execute("SELECT to_regclass('bi_fixture.sales') IS NOT NULL").fetchone()[0]
            if not exists:
                # Couple the marker to the initial, expiring projection in the same transaction.
                before, commit = source.rsplit("COMMIT;", 1)
                expect(not commit.strip(), "Unexpected fixture transaction")
                db.execute(before)
                db.execute("INSERT INTO installation.seeds VALUES(%s)", (key,))
                db.execute("COMMIT")
            expect(
                db.execute("SELECT FROM installation.seeds WHERE id=%s", (key,)).fetchone() is not None,
                "Unrecognized BI fixture",
            )
    elif scope == "bi-review":
        with admin("bi", META) as db:
            db.execute((ROOT / "apps/bi/operator.sql").read_text())
    else:
        raise ValueError("Unknown migration scope")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception as exc:
        print("Migration refused", type(exc).__name__, getattr(exc, "sqlstate", None), file=sys.stderr)
        raise SystemExit(1) from None
