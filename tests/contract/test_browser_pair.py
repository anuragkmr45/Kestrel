"""Only the authenticated, frozen T1 to T4 root can enable a private receiver trial."""

import unittest
from copy import deepcopy
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from checks.journey import frozen
from scripts.validation.compose_viewer import approved_pair
from src.kestrel.domain.plan import SalesPlan


class BrowserPair(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.thread = dict(thread_id=str(uuid4()), root_branch_id=str(uuid4()))
        self.pages = {}
        self.turns = []
        for pos, item in enumerate(frozen()["turns"][:4]):
            plan = (
                (
                    SalesPlan(),
                    SalesPlan(comparison="prior_year"),
                    SalesPlan(population="rank", top_n=5),
                )[pos]
                if pos < 3
                else SalesPlan(population="fixed", year=2024, cohort=UUID(self.turns[2]["result_id"]))
            )
            ref = str(uuid4())
            self.turns.append(
                dict(
                    text=item["input"],
                    turn_id=str(uuid4()),
                    result_id=ref,
                    thread_id=self.thread["thread_id"],
                    branch_id=self.thread["root_branch_id"],
                    status="succeeded",
                    analysis=plan.analysis(),
                    expected_version=pos,
                    committed_version=pos + 1,
                )
            )
            gold = item["expected"]
            self.pages[ref] = dict(
                result_id=ref,
                analysis=plan.analysis(),
                columns=plan.columns(),
                rows=gold["rows"] if "rows" in gold else [[gold["total"]]],
            )
        self.api = AsyncMock()
        self.api.listThreads.return_value = dict(items=[self.thread])
        self.api.listTurns.return_value = dict(items=self.turns)
        self.api.getResult.side_effect = lambda result_id: self.pages[result_id]

    async def test_named_root_matches_and_reads_are_capped(self):
        self.assertEqual(await approved_pair(self.api), tuple(t["turn_id"] for t in self.turns[2:]))
        self.api.listThreads.assert_awaited_once_with(limit=2)
        self.api.listTurns.assert_awaited_once_with(
            thread_id=self.thread["thread_id"], branch_id=self.thread["root_branch_id"], limit=5
        )
        self.assertEqual(self.api.getResult.await_count, 4)

    async def test_reject_ambiguous_membership_and_extra_history(self):
        for method in (self.api.listThreads, self.api.listTurns):
            page = method.return_value
            for bad in [dict(page, next_cursor="more"), dict(items=[]), dict(items=page["items"] * 2)]:
                method.return_value = bad
                with self.assertRaises(RuntimeError):
                    await approved_pair(self.api)
            method.return_value = page
        self.api.getResult.assert_not_awaited()

    async def test_wrong_branch_version_year_or_nonnumeric_null(self):
        for target, change in [
            (self.turns[0], dict(branch_id=str(uuid4()))),
            (self.turns[1], dict(expected_version=6)),
            (self.turns[1], dict(text="Another metric")),
            (self.turns[2], dict(result_id=self.turns[1]["result_id"])),
            (self.turns[3], dict(status="denied")),
            (self.turns[3], dict(analysis=SalesPlan(year=2025).analysis())),
            (self.turns[2], dict(dashboard_id=str(uuid4()))),
            (self.pages[self.turns[1]["result_id"]], dict(next_cursor="partial")),
            (self.pages[self.turns[3]["result_id"]], dict(columns=SalesPlan().columns())),
        ]:
            saved = deepcopy(target)
            target.update(change)
            with self.assertRaises(RuntimeError):
                await approved_pair(self.api)
            target.clear()
            target.update(saved)
        monthly = self.pages[self.turns[1]["result_id"]]
        monthly["rows"][1][1] = "0.00"
        with self.assertRaises(RuntimeError):
            await approved_pair(self.api)
