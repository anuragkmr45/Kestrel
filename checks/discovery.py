"""K02. Run only from isolated_pg.py against an empty private database."""
from datetime import date
from decimal import Decimal
import os
from pathlib import Path
from unittest import TestCase

import psycopg

ROOT = Path(__file__).resolve().parents[1]
TENANT = "10000000-0000-4000-8000-000000000001"
FIRST = "20000000-0000-4000-8000-000000000001"
LATE = "20000000-0000-4000-8000-000000000002"
INDIA = "30000000-0000-4000-8000-000000000001"
REGIONAL = "30000000-0000-4000-8000-000000000002"


def run():
    test = TestCase()
    socket = Path(os.environ["PGHOST"])
    if not socket.is_absolute() or not socket.name.startswith("kestrel-pg-"):
        raise RuntimeError("Use checks/isolated_pg.py")
    with psycopg.connect(dbname="kestrel_discovery", autocommit=True) as conn:
        test.assertEqual(conn.info.server_version // 10000, 17)
        test.assertEqual(conn.execute("SHOW listen_addresses").fetchone(), ("",))
        test.assertIsNone(conn.execute("SELECT inet_server_addr()").fetchone()[0])
        for name in ("source", "fixture"):
            conn.execute((ROOT / f"analytics/sales/{name}.sql").read_text())
        # R01 independent owner-side reconciliation. Use raw debit/credit legs,
        # explicit UTC boundaries and the original snapshot, without the discovery view.
        expected = conn.execute("""
            WITH sales AS (
                SELECT tenant_id, snapshot_id, line_id, gross
                FROM sales_source.lines
                WHERE tenant_id=%s AND snapshot_id=%s AND country='India' AND currency='INR'
                  AND invoiced_at >= '2024-12-31T18:30Z' AND invoiced_at < '2025-12-31T18:30Z'
            ), ledger AS (
                SELECT gross AS amount FROM sales
                UNION ALL
                SELECT -a.amount FROM sales JOIN sales_source.adjustments a
                USING (tenant_id,snapshot_id,line_id) WHERE a.eligible
            ) SELECT sum(amount) FROM ledger
        """, (TENANT, FIRST)).fetchone()[0]
        test.assertEqual(expected, Decimal("400.00"))
        conn.execute("""CREATE ROLE discovery_reader NOLOGIN;
                        GRANT USAGE ON SCHEMA sales_source TO discovery_reader;
                        GRANT SELECT ON sales_source.visible_lines TO discovery_reader""")

        def visible(actor, scope, tenant=TENANT):
            with conn.transaction():
                conn.execute("SET LOCAL ROLE discovery_reader")
                for field, value in (("tenant_id", tenant), ("principal_id", actor), ("scope_ref", scope)):
                    conn.execute("SELECT set_config(%s,%s,true)", ("kestrel." + field, value))
                return conn.execute("""
                    SELECT snapshot_id::text, country, sum(gross - discounts - refunds)
                    FROM sales_source.visible_lines
                    WHERE business_day >= '2025-01-01' AND business_day < '2026-01-01'
                    GROUP BY snapshot_id, country ORDER BY snapshot_id, country LIMIT 5
                """).fetchall()

        test.assertEqual(visible(INDIA, "india:v1"),
                         [(FIRST, "India", expected), (LATE, "India", Decimal("395.00"))])
        print("PASS R01 2025 independent ledger and scoped view both INR 400")
        test.assertEqual(visible(REGIONAL, "regional:v1"),
                         [(FIRST, "Germany", 999), (FIRST, "India", 400),
                          (LATE, "Germany", 999), (LATE, "India", 395)])
        test.assertEqual(visible(INDIA, "regional:v1"), [])
        test.assertEqual(visible(INDIA, "india:v1", REGIONAL), [])
        with conn.transaction():
            conn.execute("SET LOCAL ROLE discovery_reader")
            test.assertEqual(conn.execute("SELECT count(*) FROM sales_source.visible_lines").fetchone(), (0,))
            for table in ("lines", "adjustments", "grants", "snapshots"):
                with test.assertRaises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                    conn.execute("SELECT 1 FROM sales_source." + table + " LIMIT 1")
            conn.execute("SELECT set_config('kestrel.tenant_id', %s, true), "
                         "set_config('kestrel.principal_id', %s, true), "
                         "set_config('kestrel.scope_ref', 'india:v1', true)", (TENANT, INDIA))
            test.assertEqual(conn.execute("""
                SELECT business_day, gross, discounts, refunds FROM sales_source.visible_lines
                WHERE line_id=1 ORDER BY snapshot_id LIMIT 3
            """).fetchall(), [(date(2025, 3, 1), 105, 5, 10), (date(2025, 3, 1), 105, 5, 15)])
        for error, sql in [
            (psycopg.errors.UniqueViolation,
             "INSERT INTO sales_source.adjustments SELECT * FROM sales_source.adjustments LIMIT 1"),
            (psycopg.errors.NotNullViolation, "UPDATE sales_source.adjustments SET line_id=NULL"),
            (psycopg.errors.ForeignKeyViolation, "UPDATE sales_source.adjustments SET line_id=9999"),
            (psycopg.errors.CheckViolation, "UPDATE sales_source.lines SET currency='USD'"),
            (psycopg.errors.CheckViolation,
             "UPDATE sales_source.snapshots SET expires_at=captured_at+interval '337 hours'"),
        ]:
            with test.assertRaises(error), conn.transaction(force_rollback=True):
                conn.execute(sql)
        conn.execute("""UPDATE sales_source.snapshots SET captured_at=now()-interval '15 days',
                     expires_at=now()-interval '1 day' WHERE snapshot_id=%s""", (FIRST,))
        test.assertEqual(visible(INDIA, "india:v1"), [(LATE, "India", 395)])
        conn.execute("UPDATE sales_source.grants SET revoked_at=now() WHERE principal_id=%s", (INDIA,))
        test.assertEqual(visible(INDIA, "india:v1"), [])
        print("PASS K02 market visibility, role reuse, 400 then 395, March attribution, expiry and withdrawal")


if __name__ == "__main__":
    run()
