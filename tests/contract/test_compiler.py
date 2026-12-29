import unittest
from uuid import uuid4

from src.kestrel.domain.plan import SalesPlan
from warehouse.compiler import TEMPLATES, Budget, compile_sales, validate_sql
from warehouse.execution import convert


class Compiler(unittest.TestCase):
    def test_parameterized_exact_shapes(self):
        for shape, plan in (
            ("total", SalesPlan(products=("AX_FIRST",))),
            ("rank", SalesPlan(population="rank", top_n=7, excluded=("BX_SECOND",))),
            ("monthly", SalesPlan(comparison="prior_year")),
            ("fixed", SalesPlan(population="fixed", cohort=uuid4())),
        ):
            with self.subTest(shape=shape):
                query = compile_sales(plan)
                self.assertEqual(query.shape, shape)
                self.assertEqual(validate_sql(shape, query.sql), set(query.args))
                self.assertLessEqual(query.row_cap, 100)
                for value in (
                    str(plan.snapshot),
                    str(plan.cohort),
                    "2025",
                    "India",
                    "INR",
                    "AX_FIRST",
                    "BX_SECOND",
                ):
                    self.assertNotIn(value, query.sql)

    def test_unapproved_ast_or_text(self):
        sql = TEMPLATES["total"]
        for text in [
            sql + "; SELECT 1",
            sql + " FOR UPDATE",
            sql + " OR true",
            sql.replace("net_amount", "product_id"),
            sql.replace("certified.daily_sales", "other.daily_sales"),
            sql.replace("SUM", "unreviewed"),
            "WITH x AS (DELETE FROM x RETURNING id) SELECT id FROM x",
            "SELECT * FROM certified.daily_sales",
            sql.replace("SUM(net_amount)", "1"),
            "SELECT TOP 1 net_amount FROM certified.daily_sales",
            sql + " -- trailing",
            TEMPLATES["fixed"].replace("LEFT JOIN", "JOIN"),
            TEMPLATES["rank"].replace(" DESC", " ASC"),
        ]:
            with self.subTest(text=text[:30]), self.assertRaises(ValueError):
                validate_sql("total", text)
        with self.assertRaises(ValueError):
            validate_sql("fixed", TEMPLATES["fixed"].replace("LEFT JOIN", "JOIN"))
        with self.assertRaises(ValueError):
            compile_sales("SELECT 1")

    def test_invalid_budgets_and_plan_limits(self):
        for cost in (0, True, None, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                Budget(max_cost=cost)
        valid = {"Total Cost": 45.5, "Node Type": "Aggregate", "Plan Rows": 1}
        self.assertEqual(Budget().check(valid), 45.5)
        for doc in [
            {},
            {"Total Cost": 1},
            valid | {"Total Cost": 50001},
            valid
            | {"Plans": [{"Node Type": "Seq Scan", "Relation Name": "daily", "Plan Rows": 100001}]},
            valid | {"Plans": [{"Node Type": "Hash Join", "Plan Rows": 250001}]},
            valid | {"Plans": [{"Node Type": "Sort", "Plan Rows": 2048, "Plan Width": 8192}]},
            valid | {"Plans": [valid] * 512},
        ]:
            with self.assertRaises(ValueError):
                Budget().check(doc)

    def test_denied_wide_or_reordered_data(self):
        query = compile_sales(SalesPlan(cohort=uuid4(), population="fixed"))
        with self.assertRaises(ValueError):
            convert(query, ("界" * 8001, None), 0, ("界" * 8001,))
        for k in ("B", "C"):
            with self.assertRaises(PermissionError):
                convert(query, (k, None), 0, ("A", "B"))
