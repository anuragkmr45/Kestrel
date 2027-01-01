"""Create a synthetic two-database deployment inside checks.isolated_pg only."""

import os
import re
from hashlib import sha256
from pathlib import Path

import psycopg
from psycopg import sql

from checks.catalogue import refresh
from checks.identities import seed
from src.kestrel.domain.sales import SyntheticSales

ROOT = Path(__file__).resolve().parents[1]
CONTROL = "kestrel_control"
WAREHOUSE = "kestrel_warehouse"
MIGRATIONS = {
    CONTROL: (
        "db/001_core.sql",
        "db/002_recovery.sql",
        "db/003_runtime.sql",
        "db/004_entitlements.sql",
        "db/005_admission.sql",
        "db/006_leases.sql",
        "db/007_catalogue.sql",
        "db/008_revocation.sql",
        "db/009_summaries.sql",
        "db/010_inference.sql",
        "db/011_dashboard.sql",
        "db/012_sales_evidence.sql",
        "db/013_draft_release.sql",
        "db/014_summary_work.sql",
        "db/015_turn_order.sql",
    ),
    WAREHOUSE: (
        "warehouse/001_receipts.sql",
        "warehouse/002_runtime.sql",
        "analytics/sales/source.sql",
        "analytics/sales/fixture.sql",
        "warehouse/005_sales.sql",
        "warehouse/006_visibility.sql",
        "warehouse/007_cohorts.sql",
        "warehouse/008_product_refs.sql",
        "warehouse/009_result_reader.sql",
    ),
}
OWNERS = {CONTROL: "k_control_owner", WAREHOUSE: "k_warehouse_owner"}
LOGINS = {CONTROL: ("k_api", "k_worker"), WAREHOUSE: ("k_reader", "k_executor", "k_results")}


def connect(name, role=None):
    """Guard against DDL and integration tests reaching a shared database."""
    socket = Path(os.environ.get("PGHOST", ""))
    if (
        not socket.is_absolute()
        or not socket.name.startswith("kestrel-pg-")
        or socket.is_symlink()
        or socket.stat().st_uid != os.getuid()
        or socket.stat().st_mode & 0o077
        or "PGHOSTADDR" in os.environ
        or "PGSERVICE" in os.environ
        or not __debug__
    ):
        raise RuntimeError("Use checks/isolated_pg.py")
    c = psycopg.connect(
        host=str(socket), dbname=name, port=54717, user=role, autocommit=True, connect_timeout=5
    )
    if (
        c.info.server_version // 10000 != 17
        or c.execute("SHOW listen_addresses").fetchone() != ("",)
        or c.execute("SELECT inet_server_addr()").fetchone() != (None,)
        or (
            role is None
            and Path(c.execute("SHOW data_directory").fetchone()[0]).resolve()
            != (socket / "cluster").resolve()
        )
    ):
        c.close()
        raise RuntimeError("Expected a private PostgreSQL 17 test cluster")
    return c


def migrate(conn, path):
    data = (ROOT / path).read_bytes()
    digest = sha256(data).hexdigest()
    version = {"analytics/sales/source.sql": "003", "analytics/sales/fixture.sql": "004"}.get(
        path, path.split("/")[-1].split("_")[0]
    )
    if not re.fullmatch("[0-9]{3}", version):
        raise ValueError("Migration number required")
    match = re.fullmatch(r"(?:--[^\n]*\n|\s)*BEGIN;\s*(.*)\s*COMMIT;\s*", data.decode(), flags=re.S)
    if not match:
        raise ValueError("Expected one reviewed transactional script")
    with conn.transaction():
        row = conn.execute(
            "SELECT digest FROM installation.ledger WHERE version=%s", (version,)
        ).fetchone()
        if row:
            if row != (digest,):
                raise RuntimeError("Migration digest drift")
            return
        conn.execute(match[1])
        conn.execute(
            "INSERT INTO installation.ledger(version,path,digest) VALUES (%s,%s,%s)",
            (version, path, digest),
        )
    print(f"APPLIED {conn.info.dbname} {path} {digest}", flush=True)


def install(*, dataset="synthetic_only", environment="development"):
    SyntheticSales.require_scope(dataset=dataset, environment=environment, metric=SyntheticSales.metric)
    with connect("postgres") as admin:
        # CREATE (no IF NOT EXISTS) aborts before grant changes on any pre-existing names.
        for owner in (*OWNERS.values(), "k_catalogue"):
            admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(owner)))
        for name, roles in LOGINS.items():
            for role in roles:
                admin.execute(
                    sql.SQL(
                        "CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS CONNECTION LIMIT {}"
                    ).format(sql.Identifier(role), sql.Literal(2 if name == WAREHOUSE else 4))
                )
                admin.execute(
                    sql.SQL("ALTER ROLE {} SET search_path = pg_catalog, {}").format(
                        sql.Identifier(role),
                        sql.Identifier("kestrel" if name == CONTROL else "certified"),
                    )
                )
            db = sql.Identifier(name)
            admin.execute(
                sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0 ENCODING 'UTF8'").format(
                    db, sql.Identifier(OWNERS[name])
                )
            )
            admin.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(db))
            admin.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    db, sql.SQL(",").join(map(sql.Identifier, roles))
                )
            )
        admin.execute("ALTER ROLE k_reader SET default_transaction_read_only = on")
        admin.execute("ALTER ROLE k_results SET default_transaction_read_only = on")
        admin.execute("ALTER DATABASE kestrel_warehouse CONNECTION LIMIT 2")
    for name, paths in MIGRATIONS.items():
        with connect(name) as c:
            c.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(OWNERS[name])))
            c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            c.execute("CREATE SCHEMA installation")
            c.execute("""CREATE TABLE installation.ledger (
                 version text PRIMARY KEY, path text NOT NULL, digest text NOT NULL,
                 applied_at timestamptz NOT NULL DEFAULT clock_timestamp())""")
            for path in paths:
                migrate(c, path)
            if name == CONTROL:
                c.execute((ROOT / "db/smoke.sql").read_text())
                print("PASS K06 rollback-only owner smoke", flush=True)
                seed(c)
                c.execute("RESET ROLE")
                refresh(c)


if __name__ == "__main__":
    install()
