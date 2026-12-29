"""K13. Real storage, API, lease and receipts. Use bounded synthetic rows to isolate reduction."""

import json
from unittest.mock import patch
from uuid import UUID

from src.kestrel.domain.analysis import Explicit, ProductEdit, scripted
from src.kestrel.domain.plan import period
from src.kestrel.http.contract import ROOT
from src.kestrel.worker.state import authorize, head
from tests.db.support import key
from tests.db.test_pilot import PilotCase

ORACLE = json.loads((ROOT / "eval/sales/reducer.v1.json").read_text())
CRITICAL = json.loads((ROOT / "eval/sales/v1/critical.json").read_text())["turns"]


class Branches(PilotCase):
    def view(self, branch):
        return self.admin.execute(
            """SELECT b.version,s.state_id,s.parent_state_id,s.state,s.result_id
            FROM kestrel.branches b JOIN kestrel.analysis_states s
              ON b.tenant_id=s.tenant_id AND b.head_state_id=s.state_id
              WHERE b.branch_id=%s""",
            (branch,),
        ).fetchone()

    async def exercise(self, excluded):
        # This journey only uses worker sessions. Leave both warehouse slots available.
        self.source.close()
        before = None
        states = {}
        for i, edit in enumerate(
            [
                Explicit(year=2025, edit=ProductEdit("exclude", ("F",)) if excluded else None),
                Explicit(comparison="prior_year"),
                Explicit(population="rank", top_n=5, comparison="none"),
                Explicit(year=2024, population="fixed"),
            ]
        ):
            item = CRITICAL[i]
            label = item["id"]
            ticket = await self.api.createTurn(**self.command(item["input"], version=i))
            lease = self.worker.jobs.claim()
            self.assertEqual(lease.turn_id, UUID(ticket["turn_id"]))
            with self.worker.jobs.locked(lease) as (c, row):
                base = head(c, row)
            ev = authorize(self.warehouse, lease, base)
            if excluded:
                from dataclasses import replace

                ev = replace(ev, product_codes=("F",))
            plan = scripted(base, ev, edit)
            source = self.warehouse.prepare(lease.actor, plan)
            op = self.worker.effects.dispatch(lease, source)
            # State isolation only. Financial evaluation is deliberately separate in R06.
            rows = [["1.00"]] if i == 0 else item["expected"]["rows"]
            with patch.object(self.warehouse, "compute", return_value=rows):
                receipt = self.warehouse.receipt(
                    lease.actor, op, source, action="submit", deadline=lease.deadline
                )
            self.worker.effects.settle(lease, op, source, receipt)
            self.worker.effects.complete(lease, source, receipt, "State fixture", cohort=plan.cohort)
            saved = self.view(self.branch)
            view = (await self.api.getTurn(turn_id=ticket["turn_id"]))["analysis"]
            expected = ORACLE["states"][label]
            self.assertEqual(saved[0], i + 1)
            self.assertEqual(saved[2], before[1] if before else None)
            self.assertEqual(saved[3]["analysis"], view)
            self.assertEqual(view["period"], period(expected["year"]))
            self.assertEqual(
                view.get("comparison_period"),
                period(expected["comparison"]) if expected["comparison"] else None,
            )
            for field in ("dimensions", "population", "top_n"):
                self.assertEqual(view.get(field), expected[field])
            filters = [dict(field="country", operator="eq", values=["India"])]
            if excluded:
                filters.append(dict(field="product_id", operator="exclude", values=["F"]))
            self.assertEqual(view["filters"], filters)
            if expected["source"]:
                self.assertEqual(view["cohort"]["result_id"], str(states[expected["source"]][0][4]))
            if label in ORACLE["changes"]:
                prior = ORACLE["changes"][label]["before"]
                self.assertEqual(before, states[prior[2]][0])
                self.assertEqual([before[0], saved[0]], [prior[1], ORACLE["changes"][label]["after"][1]])
            states[label] = saved, ticket["turn_id"]
            before = saved
        fork = await self.api.createBranch(
            thread_id=self.thread, idempotency_key=key(), body={"from_turn_id": states["T2"][1]}
        )
        self.assertEqual(fork["version"], 0)
        restored = self.view(fork["branch_id"])
        self.assertEqual(restored, (0, *states["T2"][0][1:]))
        self.assertEqual(self.view(self.branch), states["T4"][0])
        await self.rejected(
            self.api.createTurn(**self.command(version=2, branch=fork["branch_id"])),
            409,
            "version_conflict",
        )
        self.assertEqual(self.view(fork["branch_id"]), restored)

    async def test_before_after_branch_snapshots(self):
        await self.exercise(False)

    async def test_exclusions_survive_fork(self):
        await self.exercise(True)

    async def test_expired_head_cannot_be_reused(self):
        t1 = await self.ask()
        self.admin.execute(
            """UPDATE kestrel.results SET created_at=now()-interval '2 days',
                expires_at=now()-interval '1 day' WHERE result_id=%s""",
            (t1["result_id"],),
        )
        denied = await self.ask(version=1)
        self.assertEqual(denied["status"], "denied")
        self.assertEqual(self.view(self.branch)[0], 1)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", denied["turn_id"]), 0
        )

    async def archive_before_reduction(self, version):
        ticket = await self.api.createTurn(**self.command("Show India revenue in 2025.", version))
        self.admin.execute(
            "UPDATE kestrel.threads SET archived_at=now() WHERE thread_id=%s", (self.thread,)
        )
        self.assertEqual(await self.worker.once(), "denied")
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), version
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", ticket["turn_id"]), 0
        )
        self.assertIsNone(
            self.scalar("SELECT answer FROM kestrel.turns WHERE turn_id=%s", ticket["turn_id"])
        )
        await self.rejected(self.api.getTurn(turn_id=ticket["turn_id"]), 404, "not_found")

    async def test_archived_empty_root(self):
        await self.archive_before_reduction(0)

    async def test_archived_existing_head(self):
        await self.ask()
        await self.archive_before_reduction(1)
