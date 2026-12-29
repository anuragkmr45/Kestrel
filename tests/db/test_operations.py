"""R06. Verify the application path against the K04 independent, frozen oracle."""

from decimal import Decimal

from checks.journey import frozen
from src.kestrel.domain.plan import FIRST
from tests.db.support import key
from tests.db.test_clarifications import reply
from tests.db.test_pilot import PilotCase

ORACLE = frozen()
T1, T2, T3, T4, T5, T6, T7 = ORACLE["turns"]
FRESH = ORACLE["paired"][0]


async def sales_turn(case, item, version, branch=None):
    turn = await case.ask(item["input"], version=version, branch=branch)
    expected = item["expected"]
    case.assertEqual(turn["status"], "succeeded", turn.get("problem"))
    case.assertEqual(turn["committed_version"], version + 1)
    result = await case.api.getResult(result_id=turn["result_id"])
    view = result["analysis"]
    case.assertEqual(turn["analysis"], view)
    case.assertEqual(
        [view["period"]["start"], view["period"]["end_exclusive"]], expected["state"]["period"]
    )
    case.assertEqual(view["dimensions"], expected["state"]["group_by"])
    case.assertEqual(view["population"], expected["state"]["population"])
    case.assertEqual(view.get("top_n"), expected["state"].get("top_n"))
    case.assertEqual(view["filters"], [dict(field="country", operator="eq", values=["India"])])
    if "columns" in expected:
        case.assertEqual([column["name"] for column in result["columns"]], expected["columns"])
    case.assertEqual(result["rows"], expected["rows"] if "rows" in expected else [[expected["total"]]])
    if "total" in expected:
        case.assertEqual(sum(Decimal(row[-1]) for row in result["rows"]), Decimal(expected["total"]))
        case.assertIn("INR " + expected["total"], turn["answer"])
    case.assertNotIn("next_cursor", result)
    case.assertEqual(
        case.scalar(
            """SELECT count(*) FROM kestrel.operations
        WHERE turn_id=%s AND kind='query' AND status='succeeded'""",
            turn["turn_id"],
        ),
        1,
    )
    return turn


class Operations(PilotCase):
    async def test_zero_comparison_denominator_is_missing_growth(self):
        await sales_turn(self, T1, 0)
        statement = """UPDATE sales_source.daily SET net_amount=%s
                     WHERE snapshot_id=%s AND business_day='2024-01-01' AND product_id='A'"""
        try:
            self.source.execute(statement, (-230, FIRST))
            monthly = await self.ask(T2["input"], version=1)
            page = await self.api.getResult(result_id=monthly["result_id"])
            self.assertEqual(page["rows"][0], ["2025-01-01", "0.00", "0.00", None])
        finally:
            self.source.execute(statement, (50, FIRST))

    async def test_rank_retained_and_fresh_comparisons(self):
        await sales_turn(self, T1, 0)
        await sales_turn(self, T2, 1)
        rank = await sales_turn(self, T3, 2)
        fixed = await sales_turn(self, T4, 3)
        self.assertEqual(fixed["analysis"]["cohort"]["result_id"], rank["result_id"])
        fork = await self.api.createBranch(
            thread_id=self.thread, idempotency_key=key(), body={"from_turn_id": rank["turn_id"]}
        )
        fresh = await sales_turn(self, FRESH, 0, fork["branch_id"])
        self.assertNotIn("cohort", fresh["analysis"])
        self.assertEqual((await self.api.getTurn(turn_id=fixed["turn_id"])), fixed)
        self.assertEqual(
            [x.shape for x in self.warehouse.stats.snapshot() if x.stage == "query"],
            ["total", "monthly", "rank", "fixed", "rank"],
        )
        print(
            "R06 T1 400.00, T2 Jan 0.00 / 280.00, Feb absent, T3 A-E 350.00, T4 A-E 180.00, fresh FBACD 270.00"
        )

    async def test_ambiguous_year_cannot_silently_rerank(self):
        rank = await sales_turn(self, T3, 0)
        query = await self.ask("What about 2024?", version=1)
        self.assertEqual(query["status"], "needs_input")
        await self.api.clarifyTurn(**reply(query, "Keep the 2025 group fixed."))
        self.assertEqual(await self.worker.once(), "succeeded")
        fixed = await self.api.getTurn(turn_id=query["turn_id"])
        self.assertEqual(fixed["analysis"]["cohort"]["result_id"], rank["result_id"])
        self.assertEqual(
            (await self.api.getResult(result_id=fixed["result_id"]))["rows"], T4["expected"]["rows"]
        )

    async def test_missing_retains_member_and_zero_is_distinct(self):
        await sales_turn(self, T3, 0)
        with self.source.transaction(force_rollback=True):
            # Observe the genuine E/F tie without changing the fixture.
            self.assertEqual(
                self.source.execute(
                    """SELECT count(*) FROM sales_source.daily
                 WHERE snapshot_id=%s AND product_id IN ('E','F') AND net_amount=50""",
                    (FIRST,),
                ).fetchone()[0],
                2,
            )
        # Test-only mutation, isolated by snapshot and restored even if the assertion fails.
        saved = self.source.execute(
            """DELETE FROM sales_source.daily WHERE snapshot_id=%s
          AND business_day='2024-01-05' AND product_id='E' RETURNING *""",
            (FIRST,),
        ).fetchone()
        try:
            self.source.execute(
                """UPDATE sales_source.daily SET net_amount=0
              WHERE snapshot_id=%s AND business_day='2024-01-04' AND product_id='D'""",
                (FIRST,),
            )
            fixed = await self.ask(T4["input"], version=1)
            rows = (await self.api.getResult(result_id=fixed["result_id"]))["rows"]
            self.assertEqual(rows[-2:], [["D", "0.00"], ["E", None]])
            self.assertIn("INR 150.00", fixed["answer"])
        finally:
            self.source.execute("INSERT INTO sales_source.daily VALUES(%s,%s,%s,%s,%s,%s,%s)", saved)
            self.source.execute(
                """UPDATE sales_source.daily SET net_amount=20
                WHERE snapshot_id=%s AND business_day='2024-01-04' AND product_id='D'""",
                (FIRST,),
            )

    async def test_expired_basis_and_unapproved_text_have_no_effect(self):
        for text in (
            "Revenue by supplier",
            "Top 101 products",
            T4["input"],
            "Net USD revenue in India for FY2021",
            "Now compare Germany.",
        ):
            denied = await self.ask(text)
            self.assertEqual(denied["status"], "denied")
            self.assertNotIn("answer", denied)
        self.assertFalse(self.warehouse.stats.snapshot())
        rank = await sales_turn(self, T3, 0)
        self.admin.execute(
            """UPDATE kestrel.results SET created_at=now()-interval '2 days',
                expires_at=now()-interval '1 day' WHERE result_id=%s""",
            (rank["result_id"],),
        )
        denied = await self.ask(T4["input"], version=1)
        self.assertEqual(denied["status"], "denied")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE thread_id=%s", self.thread), 1
        )

    async def test_warehouse_and_control_withdrawals_hide_dependent_result(self):
        for control in (True, False):
            thread = await self.new_thread()
            self.thread, self.branch = thread["thread_id"], thread["root_branch_id"]
            rank = await sales_turn(self, T3, 0)
            fixed = await sales_turn(self, T4, 1)
            db, relation = (
                (self.admin, "kestrel.results") if control else (self.source, "kestrel_jobs.receipts")
            )
            db.execute(
                "UPDATE " + relation + " SET revoked_at=now() WHERE result_id=%s", (rank["result_id"],)
            )
            await self.rejected(self.api.getTurn(turn_id=fixed["turn_id"]), 404)
            await self.rejected(self.api.getResult(result_id=fixed["result_id"]), 404)
            await self.rejected(
                self.api.createBranch(
                    thread_id=self.thread, idempotency_key=key(), body={"from_turn_id": fixed["turn_id"]}
                ),
                404,
            )
