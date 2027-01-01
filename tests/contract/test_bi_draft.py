"""Synthetic contract controls, independent of the live Superset process."""

import json
import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4

from apps.bi.lab import limited
from checks.journey import frozen
from src.kestrel.adapters.bi_draft import comparison
from src.kestrel.adapters.bi_query import query
from src.kestrel.domain.plan import SalesPlan


class DraftControls(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AsyncMock()
        rank, fixed = uuid4(), uuid4()
        self.turns = []
        self.pages = []
        now = datetime.now(UTC)
        for index, (result, plan) in enumerate(
            (
                (rank, SalesPlan(population="rank", top_n=5)),
                (fixed, SalesPlan(population="fixed", cohort=rank, year=2024)),
            )
        ):
            self.turns.append(
                {
                    "turn_id": str(uuid4()),
                    "thread_id": "topic",
                    "branch_id": "root",
                    "expected_version": index + 2,
                    "committed_version": index + 3,
                    "status": "succeeded",
                    "analysis": plan.analysis(),
                    "result_id": str(result),
                }
            )
            self.pages.append(
                {
                    "result_id": str(result),
                    "analysis": plan.analysis(),
                    "columns": plan.columns(),
                    "rows": frozen()["turns"][index + 2]["expected"]["rows"],
                    "as_of": now.isoformat(),
                    "expires_at": (now + timedelta(seconds=30)).isoformat(),
                    "source": "Synthetic retail sales · certified.daily_sales · net_revenue@5",
                }
            )

    async def read(self):
        self.client.getTurn.side_effect = self.turns
        self.client.getResult.side_effect = self.pages
        return await comparison(self.client, *(t["turn_id"] for t in self.turns))

    async def test_rerank_or_stale_pages_cannot_replace_members(self):
        original = deepcopy(self.pages)
        for patch in (
            {"rows": frozen()["paired"][0]["expected"]["rows"]},
            {"rows": original[1]["rows"][:-1]},
            {"as_of": "stale"},
            {"source": "other"},
            {"expires_at": "2000-01-01T00:00:00Z"},
            {"next_cursor": "more"},
            {"columns": []},
            {"analysis": original[0]["analysis"]},
        ):
            self.pages[1] = original[1] | patch
            with self.subTest(keys=list(patch)), self.assertRaises(ValueError):
                await self.read()

    async def test_different_branch_or_parent_refused(self):
        original = self.turns[1]
        for patch in (
            {"branch_id": "other"},
            {"thread_id": "other"},
            {"expected_version": 0},
            {"status": "denied"},
        ):
            self.turns[1] = original | patch
            with self.assertRaises(ValueError):
                await self.read()

    async def test_amount_and_order_must_match_both_pages(self):
        draft = await self.read()
        data = [{"product_id": p, "inr_2025": a, "inr_2024": b} for p, a, b in draft.rows]
        draft.match(data)
        for invalid in (
            data[::-1],
            data[:-1],
            data + [data[0]],
            [data[0] | {"inr_2024": Decimal("50.01")}, *data[1:]],
        ):
            with self.assertRaises(ValueError):
                draft.match(invalid)

    def test_default_profile_refuses_data_and_publication(self):
        def reject(*_):
            self.fail("unexpected call to BI")

        app = limited(reject, 1, 2)
        for path in ("chart/data", "chart/", "dashboard/", "sqllab/execute/"):
            codes = []
            app(
                {
                    "REMOTE_ADDR": "127.0.0.1",
                    "wsgi.url_scheme": "https",
                    "PATH_INFO": "/api/v1/" + path,
                    "REQUEST_METHOD": "POST",
                },
                lambda status, _, codes=codes: codes.append(status),
            )
            self.assertEqual(codes, ["405 Method Not Allowed"])
        for bad in (0, True, "1"):
            with self.assertRaises(ValueError):
                query(bad, "table")
        with self.assertRaises(ValueError):
            query(1, "publish")
        for kind in ("bar", "table"):
            doc = json.loads(query(1, kind))
            self.assertIs(doc["force"], True)
            self.assertEqual(doc["queries"][0]["row_limit"], 6)
