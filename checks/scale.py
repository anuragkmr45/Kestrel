"""Optional PG17 comparison. Run in an empty disposable database with PGDATABASE set."""
from pathlib import Path
from statistics import median

import psycopg

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = """
WITH target AS (
    SELECT product_id, SUM(net_amount) AS net_revenue
    FROM certified.daily_sales
    WHERE snapshot_id = %(snapshot_id)s::uuid AND country = %(country)s::text
      AND business_day >= %(start)s::date AND business_day < %(end_exclusive)s::date
      AND currency = %(currency)s::text
    GROUP BY product_id
)
SELECT c.product_id, t.net_revenue
FROM certified.authorized_members AS c
LEFT JOIN target AS t USING (product_id)
WHERE c.cohort_id = %(cohort_id)s::uuid ORDER BY c.member_rank
"""
QUERIES = {"baseline": REFERENCE, "fixed": (ROOT / "warehouse/fixed.sql").read_text()}
BINDS = dict(snapshot_id="00000000-0000-4000-8000-000000000001", country="India",
             start="2024-01-01", end_exclusive="2025-01-01", currency="INR",
             cohort_id="00000000-0000-4000-8000-000000000002")
EXPECTED = [(85007,70), (41111,10), (99000,0), (60156,60), (101000,None)]


def measurements(conn, scenario):
    times = {name: [] for name in QUERIES}
    spills = {name: [] for name in QUERIES}
    for name, statement in QUERIES.items():
        if conn.execute(statement, BINDS).fetchall() != EXPECTED:
            raise AssertionError(f"{name} changed ordered membership, zero or null")
    for run in range(5):
        order = list(QUERIES)
        if run % 2:
            order.reverse()
        for name in order:
            query = "EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) " + QUERIES[name]
            report = conn.execute(query, BINDS).fetchone()[0][0]
            times[name].append(report["Execution Time"])
            spills[name].append(report["Plan"]["Temp Written Blocks"])
    for name in QUERIES:
        print(scenario, name, "median ms", median(times[name]),
              "median temp blocks written", median(spills[name]))


with psycopg.connect(prepare_threshold=None) as conn:
    if conn.info.server_version // 10000 != 17:
        raise RuntimeError("Requires a disposable PostgreSQL 17 database")
    conn.execute("""
        SET LOCAL statement_timeout='15s';
        SET LOCAL max_parallel_workers_per_gather=0;
        SET LOCAL work_mem='4MB';
        CREATE SCHEMA certified;
        CREATE TABLE certified.daily_sales AS
        SELECT '00000000-0000-4000-8000-000000000001'::uuid AS snapshot_id,
               'India'::text AS country, DATE '2024-01-01'+d AS business_day,
               p AS product_id, (p%10)::numeric AS net_amount, 'INR'::text AS currency
        FROM generate_series(1,100000) p CROSS JOIN generate_series(0,9) d;
        CREATE TABLE certified.authorized_members AS
        SELECT '00000000-0000-4000-8000-000000000002'::uuid AS cohort_id,
               p AS product_id, rank AS member_rank
        FROM unnest(ARRAY[85007,41111,99000,60156,101000]) WITH ORDINALITY AS t(p,rank);
        ANALYZE certified.daily_sales;
        ANALYZE certified.authorized_members;
    """)
    measurements(conn, "heap")
    conn.execute("""CREATE UNIQUE INDEX sales_key ON certified.daily_sales
                    (snapshot_id,country,currency,product_id,business_day)""")
    conn.execute("ANALYZE certified.daily_sales")
    measurements(conn, "indexed")
    conn.rollback()
