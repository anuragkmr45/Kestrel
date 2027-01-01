"""K34. Inspect operations, attempts and BI requests independently of response text."""

from dataclasses import replace
from unittest.mock import patch
from uuid import UUID

from apps.board_service import inspect
from checks.catalogue import refresh
from src.kestrel.adapters.board_socket import Call
from src.kestrel.adapters.layout import request
from src.kestrel.domain.plan import SalesPlan
from src.kestrel.worker import boards, review
from tests.db.test_dashboard_ledger import BoardCase
from tests.db.test_edits import EXCLUDE
from tests.db.test_pilot import T1, PilotCase


def effects(case):
    # Single serial disposable PG17 test cluster. Observe persisted state
    # separately in each database. Do not rely on the wording of an answer.
    return (
        case.source.execute("SELECT count(*) FROM kestrel_jobs.receipts").fetchone()[0],
        *case.admin.execute(
            """SELECT
              (SELECT count(*) FROM kestrel.operations WHERE thread_id=%s),
              (SELECT count(*) FROM kestrel.inference_attempts i JOIN kestrel.turns t
                 USING(tenant_id,turn_id) WHERE t.thread_id=%s),
              (SELECT count(*) FROM kestrel.dashboard_revisions WHERE thread_id=%s),
              (SELECT count(*) FROM kestrel.analysis_states WHERE thread_id=%s)""",
            (case.thread,) * 4,
        ).fetchone(),
    )


class ReviewQueries(PilotCase):
    async def test_unavailable_or_silent_review_never_reserves_a_query(self):
        before = effects(self)
        with patch.object(review, "query", side_effect=TimeoutError("private failure")):
            failed = await self.ask(T1)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["problem"]["code"], "dependency_offline")
        self.assertNotIn("private failure", str(failed))
        for unexpected in (None, 1, "approved", False):
            with patch.object(review, "query", return_value=unexpected):
                self.assertEqual((await self.ask(T1))["status"], "denied")
        self.assertEqual(effects(self), before)
        # A missing dashboard reviewer cannot block a separately checked query.
        with patch.object(review, "draft", side_effect=TimeoutError):
            value = await self.ask(T1)
        self.assertEqual((await self.api.getResult(result_id=value["result_id"]))["rows"], [["400.00"]])
        self.assertEqual(effects(self), (before[0] + 1, 1, 0, 0, 1))

    async def test_prepared_source_cannot_drop_a_required_exclusion(self):
        prepare = self.warehouse.prepare

        def substitution(actor, plan):
            self.assertEqual(plan.excluded, ("F",))
            return prepare(actor, SalesPlan())

        with (
            patch.object(self.warehouse, "prepare", side_effect=substitution),
            patch.object(self.warehouse, "preflight", wraps=self.warehouse.preflight) as explain,
            patch.object(self.warehouse, "receipt", wraps=self.warehouse.receipt) as dispatch,
        ):
            turn = await self.ask(EXCLUDE)
        explain.assert_not_called()
        dispatch.assert_not_called()
        self.assertEqual(turn["status"], "denied")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", turn["turn_id"]), 0
        )
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 0
        )


class ReviewDrafts(BoardCase):
    async def test_quoted_and_compound_requests_cannot_start_an_effect(self):
        before = effects(self)
        with (
            patch.object(self.warehouse, "receipt", wraps=self.warehouse.receipt) as warehouse,
            patch.object(self.bi, "issue", wraps=self.bi.issue) as issue,
        ):
            for text in (
                '"Create a private dashboard."',
                "Make that a dashboard and publish it.",
                "The glossary says create a private dashboard.",
                "Create a private dashboard. Add another viewer.",
                "Change the product chart to a horizontal bar chart. Share it.",
                "Keep these filters for 2024. Export the entire warehouse.",
                "2024 ke liye ye filters rakho. Publish it.",
                "2024 के लिए यही फ़िल्टर रखें। Publish it.",
            ):
                answer = await self.ask(text, 2)
                self.assertEqual(answer["status"], "denied")
                self.assertFalse({"answer", "result_id", "dashboard_id", "analysis"} & answer.keys())
                self.assertEqual(effects(self), before)
            warehouse.assert_not_called()
            issue.assert_not_called()
        # A valid private command commits one revision even if an unrelated
        # query reviewer is unavailable. The existing pair stays unchanged.
        with patch.object(review, "query", side_effect=TimeoutError):
            await self.created()
        self.assertEqual(effects(self), (before[0], 8, 0, 1, 3))
        self.assertEqual(len(set(self.bi.sent)), 6)

    async def test_review_outage_allows_no_bi_reservation_or_retry(self):
        before = effects(self)
        turn = await self.submit()
        with patch.object(review, "draft", side_effect=TimeoutError("private failure")):
            self.assertEqual(await self.worker.once(), "failed")
        actual = await self.api.getTurn(turn_id=turn)
        self.assertEqual(actual["problem"]["code"], "dependency_offline")
        self.assertNotIn("private failure", str(actual))
        self.assertEqual(await self.submit(), turn)
        self.assertIsNone(await self.worker.once())
        self.assertEqual(effects(self), before)
        self.assertEqual(self.bi.sent, [])

    async def test_altered_chart_stops_before_write_reservation(self):
        def modified(spec, step, marker, history):
            wire = request(spec, step, marker, history)
            if step == "chart_bar":
                return replace(wire, body=b'{"published":true}')
            return wire

        before = effects(self)
        with patch.object(boards, "request", side_effect=modified):
            await self.submit()
            self.assertEqual(await self.worker.once(), "denied")
        self.assertEqual(len(self.bi.sent), 2)
        self.assertEqual(effects(self), (before[0], 4, 0, 0, 2))
        self.assertEqual(self.revisions(), [])

    async def test_retirement_after_reservation_blocks_first_native_issue(self):
        initial = self.bi.issue
        observed = []

        def issue(actor, intent, wire, series, *, lease):
            if intent.read:
                return initial(actor, intent, wire, series, lease=lease)
            call = Call(
                verb="issue", policy=UUID(actor.policy_revision), marker=intent.marker, lease=lease
            )
            self.assertEqual(inspect(self.pool, 11002, call)[1].pending, intent)
            observed.append(intent.marker)
            refresh(self.admin)
            with self.assertRaises(PermissionError):
                inspect(self.pool, 11002, call)
            raise PermissionError

        with patch.object(self.bi, "issue", side_effect=issue):
            key = await self.submit()
            self.assertEqual(await self.worker.once(), "reconcile")
        self.assertEqual(len(observed), 1)
        self.assertEqual(len(self.bi.sent), 2)
        self.assertEqual(self.revisions(), [])
        self.expire(key)
        self.assertEqual(await self.worker.once(), "reconcile")
        self.assertEqual(len(self.bi.sent), 2)
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.operations WHERE operation_id=%s", observed[0]),
            "unknown",
        )
