"""K10 synthetic PG17 sales acceptance. Expected values are independent of the view."""

import unittest
from contextlib import contextmanager
from statistics import median
from uuid import UUID

import psycopg

from checks.identities import INDIA, REGIONAL, TENANT
from checks.install import WAREHOUSE, connect

FIRST = UUID("20000000-0000-4000-8000-000000000001")
LATE = UUID("20000000-0000-4000-8000-000000000002")
RANK = """
SELECT product_id, sum(net_amount) AS amount FROM certified.daily_sales
WHERE country='India' AND snapshot_id=%s AND currency='INR'
AND business_day >= make_date(%s,1,1) AND business_day < make_date(%s,1,1)
GROUP BY product_id ORDER BY amount DESC, product_id COLLATE "C" LIMIT 5
"""
FIXED = """
WITH members AS (SELECT * FROM unnest(%s::text[]) WITH ORDINALITY AS m(product_id, position)),
eligible AS (
 SELECT m.* FROM members m WHERE EXISTS (
 SELECT 1 FROM certified.daily_sales s WHERE s.country='India' AND s.snapshot_id=%s
 AND s.product_id=m.product_id)
)
SELECT m.product_id,sum(s.net_amount)
FROM eligible m LEFT JOIN certified.daily_sales s ON s.product_id=m.product_id
 AND s.country='India' AND s.snapshot_id=%s AND s.business_day >= %s AND s.business_day < %s
WHERE (SELECT count(*) FROM eligible)=(SELECT count(*) FROM members)
GROUP BY m.position,m.product_id ORDER BY m.position
"""


@contextmanager
def reader(role="k_reader", principal=INDIA, scope="india:v1"):
    with connect(WAREHOUSE, role) as c, c.transaction():
        c.execute(
            "SELECT set_config('kestrel.tenant_id',%s,true),"
            "set_config('kestrel.principal_id',%s,true),"
            "set_config('kestrel.scope_ref',%s,true)",
            (str(TENANT), str(principal), scope),
        )
        yield c


class SalesView(unittest.TestCase):
    def test_rank_refunds_and_revision(self):
        with reader() as c:
            self.assertEqual(
                c.execute("""
              SELECT snapshot_id,sum(net_amount) FROM certified.daily_sales
              WHERE business_day >= DATE '2025-01-01' AND business_day < DATE '2026-01-01'
              GROUP BY snapshot_id ORDER BY snapshot_id""").fetchall(),
                [(FIRST, 400), (LATE, 395)],
            )
            rank = c.execute(RANK, (FIRST, 2025, 2026)).fetchall()
            self.assertEqual(rank, list(zip("ABCDE", [90, 80, 70, 60, 50], strict=True)))
            self.assertEqual(sum(v for _, v in rank), 350)
            fixed = c.execute(
                FIXED, (list("ABCDE"), FIRST, FIRST, "2024-01-01", "2025-01-01")
            ).fetchall()
            self.assertEqual(fixed, list(zip("ABCDE", [50, 60, 40, 20, 10], strict=True)))
            self.assertEqual(sum(v for _, v in fixed), 180)
            self.assertEqual(sum(v for _, v in c.execute(RANK, (FIRST, 2024, 2025))), 270)

    def test_zero_and_unavailable(self):
        with reader("k_executor") as c:
            jan = c.execute(FIXED, (["B", "A"], FIRST, FIRST, "2025-01-01", "2025-02-01")).fetchall()
            self.assertEqual(jan, [("B", None), ("A", 0)])
            feb = c.execute(FIXED, (["A"], FIRST, FIRST, "2025-02-01", "2025-03-01")).fetchall()
            self.assertEqual(feb, [("A", None)])
            self.assertEqual(
                c.execute(FIXED, (["A", "G"], FIRST, FIRST, "2025-01-01", "2026-01-01")).fetchall(), []
            )

    def test_member_first_profile(self):
        with reader() as c:
            c.execute("SET LOCAL statement_timeout='3s'")
            c.execute("SET LOCAL work_mem='4MB'")
            for label, ids, start, stop in (
                ("fixed", list("ABCDE"), "2024-01-01", "2025-01-01"),
                ("missing_zero", ["A", "B"], "2025-01-01", "2025-02-01"),
                ("denied", ["A", "G"], "2025-01-01", "2025-02-01"),
            ):
                samples = []
                for _ in range(5):
                    plan = c.execute(
                        "EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) " + FIXED,
                        (ids, FIRST, FIRST, start, stop),
                    ).fetchone()[0][0]
                    self.assertEqual(plan["Plan"]["Actual Rows"], 0 if label == "denied" else len(ids))
                    samples.append((plan["Execution Time"], plan["Plan"]["Temp Written Blocks"]))
                print(
                    "K10",
                    label,
                    "median ms",
                    median(x for x, _ in samples),
                    "peak temp blocks",
                    max(x for _, x in samples),
                )

    def test_private_views(self):
        with connect(WAREHOUSE, "k_reader") as c:
            self.assertEqual(c.execute("SELECT count(*) FROM certified.daily_sales").fetchone(), (0,))
        with reader(principal=REGIONAL, scope="regional:v1") as c:
            self.assertEqual(
                c.execute(
                    "SELECT sum(net_amount) FROM certified.daily_sales WHERE country='Germany' AND snapshot_id=%s",
                    (FIRST,),
                ).fetchone(),
                (999,),
            )
        with reader(principal=REGIONAL) as c:
            self.assertEqual(
                c.execute("SELECT count(*) FROM certified.available_markets").fetchone(), (0,)
            )
        with reader("k_executor") as c:
            for stmt in [
                "SELECT * FROM sales_source.daily",
                "SELECT * FROM sales_source.visible_lines",
                "UPDATE certified.daily_sales SET net_amount=0",
            ]:
                with self.assertRaises(psycopg.Error), c.transaction():
                    c.execute(stmt)

    def test_withdrawal_withholds_group(self):
        with connect(WAREHOUSE) as admin:
            try:
                admin.execute(
                    "INSERT INTO sales_source.withdrawals VALUES (%s,%s,'India','B')", (TENANT, INDIA)
                )
                with reader() as c:
                    self.assertEqual(
                        c.execute(
                            FIXED, (list("ABCDE"), FIRST, FIRST, "2024-01-01", "2025-01-01")
                        ).fetchall(),
                        [],
                    )
                with reader(principal=REGIONAL, scope="regional:v1") as c:
                    self.assertEqual(
                        len(
                            c.execute(
                                FIXED, (list("ABCDE"), FIRST, FIRST, "2024-01-01", "2025-01-01")
                            ).fetchall()
                        ),
                        5,
                    )
            finally:
                admin.execute(
                    "DELETE FROM sales_source.withdrawals WHERE tenant_id=%s AND principal_id=%s AND country='India' AND product_id='B'",
                    (TENANT, INDIA),
                )
