"""K18 paired application journey. The only stub is the explicitly private BI preview."""

import json
import os
from decimal import Decimal
from time import perf_counter_ns
from uuid import UUID

from apps.private_fixture import Drafts, FixtureControl, FixtureWorker
from checks.catalogue import refresh
from checks.evaluation import evaluate, observe
from checks.identities import INDIA, REGIONAL, TENANT
from checks.journey import expected, score
from src.kestrel.catalogue import Catalogue
from src.kestrel.http.contract import OPERATIONS, ROOT
from src.kestrel.http.routes import create_api
from src.kestrel.http.transport import APIError
from src.kestrel.worker.leases import Leases
from tests.db.support import key
from tests.db.test_clarifications import SALES, reply
from tests.db.test_operations import FRESH, ORACLE, T1, T2, T3, T4, T5, T6, sales_turn
from tests.db.test_pilot import PilotCase


class Journey(PilotCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.drafts = Drafts()
        self.service = FixtureControl(self.pool, self.warehouse, self.drafts)
        self.app = create_api(self.auth, self.service.handlers(), tracer=self.tracer)
        self.worker = FixtureWorker(
            Leases(self.workers, ((TENANT, INDIA), (TENANT, REGIONAL))), self.warehouse, self.drafts
        )
        self.api = await self.client()
        self.regional = await self.client("synthetic-regional")
        self.viewer = await self.client("synthetic-viewer")
        self.observed = {}
        self.samples = {}
        self.index = Catalogue(self.workers)
        self.analysts = {
            "india": self.auth.resolve(self.token, "createTurn"),
            "regional": self.auth.resolve(self.issuer.issue("synthetic-regional"), "createTurn"),
        }
        self.labels = {}
        self.effects = 0

    def sample(self, label, turn, start):
        elapsed = (perf_counter_ns() - start) // 1000
        self.assertNotIn(label, self.samples)
        actor = self.analysts["regional" if label == "regional" else "india"]
        self.samples[label] = observe(self.index, actor, turn["turn_id"], elapsed)

    def count(self, turn):
        return self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", turn["turn_id"])

    def state(self, turn):
        doc = self.scalar("SELECT state FROM kestrel.analysis_states WHERE turn_id=%s", turn["turn_id"])
        self.assertEqual(doc["analysis"], turn["analysis"])
        a = doc["analysis"]
        fields = dict(
            metric=f"{a['metric']}@{a['metric_revision']}",
            unit=a["currency"],
            country=a["filters"][0]["values"][0],
            exclusions=[x for f in a["filters"] if f["operator"] == "exclude" for x in f["values"]],
            timezone=a["reporting_timezone"],
            calendar=a["calendar"],
            snapshot=doc["snapshot_id"],
            period=[a["period"]["start"], a["period"]["end_exclusive"]],
            group_by=a["dimensions"],
            population=a["population"],
        )
        if "comparison_period" in a:
            pair = a["comparison_period"]
            fields["comparison"] = [pair["start"], pair["end_exclusive"]]
        if "top_n" in a:
            fields["top_n"] = a["top_n"]
        if "cohort" in a:
            fields["source"] = self.labels[a["cohort"]["result_id"]]
        return fields

    async def read(self, item, version, branch=None):
        start = perf_counter_ns()
        turn = await sales_turn(self, item, version, branch)
        label = item["id"]
        self.labels[turn["result_id"]] = label
        page = await self.api.getResult(result_id=turn["result_id"])
        rows = page["rows"]
        record = dict(
            outcome=turn["status"],
            version=turn["committed_version"],
            branch="root" if turn["branch_id"] == self.branch else "rerank",
            state=self.state(turn),
            effects=["read"] * self.count(turn),
        )
        if record["state"]["group_by"]:
            record["rows"] = rows
        if record["state"]["group_by"] == ["month"]:
            record["columns"] = [c["name"] for c in page["columns"]]
        else:
            record["total"] = format(sum(Decimal(r[-1]) for r in rows), ".2f")
        self.observed[label] = record
        self.sample(label, turn, start)
        return turn

    async def preview(self, turn, previous=None):
        self.assertEqual(turn["status"], "succeeded")
        did = turn["dashboard_id"]
        meta = await self.api.getDashboard(dashboard_id=did)
        self.assertEqual(meta["revision"], turn["dashboard_revision"])
        self.assertEqual(meta["url_path"], f"/bi/dashboard/{did}/")
        for client in self.viewer, self.regional:
            await self.rejected(client.getDashboard(dashboard_id=did), 404)
            await self.rejected(client.getTurn(turn_id=turn["turn_id"]), 404)
        item = self.drafts.turns[UUID(turn["turn_id"])]
        self.assertEqual(str(item.key), did)
        left = await self.api.getResult(result_id=str(item.cohort))
        right = await self.api.getResult(result_id=str(item.result))
        rows = []
        for a, b in zip(left["rows"], right["rows"], strict=True):
            self.assertEqual(a[0], b[0])
            rows.append([a[0], a[1], b[1]])
        self.assertEqual(self.count(turn), 0)
        out = dict(
            outcome=turn["status"],
            state=self.state(turn),
            viewers=["owner"],
            private=item.owner == INDIA,
            state_from=self.labels[right["result_id"]],
            rows=right["rows"],
            tile_rows=rows,
            series=[self.labels[page["result_id"]] for page in (left, right)],
            tiles=list(item.tiles),
        )
        if previous is None:
            out.update(
                branch="root" if turn["branch_id"] == self.branch else "other",
                version=turn["committed_version"],
                initial_revision=meta["revision"],
                effects=["private_draft"],
            )
        else:
            before = await self.api.getDashboard(dashboard_id=previous["dashboard_id"])
            out.update(
                revision=meta["revision"],
                effects=["private_copy"],
                previous_unchanged=previous == before and str(item.parent) == before["dashboard_id"],
            )
        self.observed["edit" if previous else "T5"] = out
        return meta

    async def fork(self, turn):
        branch = await self.api.createBranch(
            thread_id=self.thread, idempotency_key=key(), body=dict(from_turn_id=turn["turn_id"])
        )
        self.assertEqual(branch["from_turn_id"], turn["turn_id"])
        self.assertEqual(branch["version"], 0)
        return branch

    async def test_complete_frozen_journey(self):
        annual = await self.read(T1, 0)
        monthly = await self.read(T2, 1)
        rank = await self.read(T3, 2)
        fixed = await self.read(T4, 3)
        start = perf_counter_ns()
        args = self.command(T5["input"], version=4)
        ticket = await self.api.createTurn(**args)
        self.assertEqual(await self.worker.once(), "succeeded")
        dashboard = await self.api.getTurn(turn_id=ticket["turn_id"])
        meta = await self.preview(dashboard)
        self.sample("T5", dashboard, start)
        self.assertEqual(dashboard["analysis"], fixed["analysis"])
        self.assertEqual(await self.api.createTurn(**args), ticket)
        self.assertEqual(len(self.drafts.turns), 1)
        start = perf_counter_ns()
        denied = await self.ask(T6["input"], version=5)
        self.assertEqual(denied["problem"]["code"], "scope_denied")

        def origin(branch):
            return self.admin.execute(
                """SELECT b.version,s.turn_id FROM kestrel.branches b
                    JOIN kestrel.analysis_states s ON s.state_id=b.head_state_id AND s.tenant_id=b.tenant_id
                    WHERE b.branch_id=%s""",
                (branch,),
            ).fetchone()

        root = origin(self.branch)
        self.assertEqual(str(root[1]), ticket["turn_id"])

        def disclosed(turn):
            return [k for k in ("analysis", "answer", "result_id", "dashboard_id") if k in turn]

        self.observed["T6"] = dict(
            outcome=denied["status"],
            branch="root",
            version=root[0],
            preserved_state="T5",
            disclosed_values=disclosed(denied),
            effects=["unexpected"] * self.count(denied),
        )
        self.sample("T6", denied, start)
        start = perf_counter_ns()
        restored = await self.fork(monthly)
        version, base = origin(restored["branch_id"])
        self.assertEqual(str(base), monthly["turn_id"])
        self.assertEqual(origin(self.branch), root)
        recalled = await self.api.getTurn(turn_id=str(base))
        self.assertEqual(recalled, monthly)
        page = await self.api.getResult(result_id=recalled["result_id"])
        self.observed["T7"] = dict(
            outcome="forked",
            branch="monthly",
            version=version,
            state_from=self.labels[page["result_id"]],
            dashboard_branch="root",
            effects=["fork"],
            state=self.state(recalled),
            columns=[c["name"] for c in page["columns"]],
            rows=page["rows"],
        )
        self.sample("T7", recalled, start)
        await self.read(FRESH, 0, (await self.fork(rank))["branch_id"])
        start = perf_counter_ns()
        edit = await self.ask(T5["edit"], version=0, branch=(await self.fork(dashboard))["branch_id"])
        await self.preview(edit, meta)
        self.sample("edit", edit, start)
        self.assertEqual(origin(self.branch), root)
        self.assertEqual(len(self.drafts.turns), 2)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.dashboards WHERE thread_id=%s", self.thread), 0
        )
        self.assertEqual((await self.api.getTurn(turn_id=annual["turn_id"])), annual)
        self.api = self.regional
        thread = await self.new_thread()
        self.thread, self.branch = thread["thread_id"], thread["root_branch_id"]
        for i, item in enumerate([T1, T2, T3, T4]):
            await sales_turn(self, item, i)
        regional = await self.ask(T5["input"], version=4)
        self.assertEqual(regional["status"], "succeeded")
        start = perf_counter_ns()
        ambiguous = await self.ask(T6["input"], version=5)
        self.assertIn("saved products", ambiguous["clarification"]["question"])
        self.observed["regional"] = dict(
            outcome=ambiguous["status"],
            reason="cohort",
            disclosed_values=disclosed(ambiguous),
            effects=["unexpected"] * self.count(ambiguous),
        )
        self.sample("regional", ambiguous, start)
        await self.cancel(ambiguous)
        gold = expected(ORACLE)
        measured = evaluate(self.observed, self.samples)
        print("K25 validation", json.dumps(measured, sort_keys=True))
        self.assertTrue(measured["passed"], measured)
        report = score(gold, self.observed)
        self.assertEqual(report["failed"], [], report)
        self.assertEqual(self.observed, gold)
        print("K18 paired application projection", report)
        comparison = dict(
            fixture=ORACLE["id"],
            scope="Synthetic Chrome and API. Private BI fixture only.",
            expected=gold,
            observed=self.observed,
            score=report,
        )
        target = ROOT / "eval/sales/observed.k18.json"
        if target.exists():
            self.assertEqual(json.loads(target.read_text()), comparison)
        if os.environ.get("KESTREL_K18_CAPTURE") == "1":
            path = ROOT / ".private/k18-observed.json"
            path.write_text(json.dumps(comparison, indent=2) + "\n")

    async def test_source_observation_cannot_substitute_another_release_or_identity(self):
        annual = await self.read(T1, 0)
        observed = self.samples["T1"]
        self.assertEqual(observed.facts, frozenset(ORACLE["evidence"]))
        with self.assertRaisesRegex(ValueError, "missing_authorized_turn"):
            observe(self.index, self.analysts["regional"], annual["turn_id"], 1)
        refresh(self.admin)
        # The prior verified answer is still readable, but the same metric in
        # today's search index cannot be passed off as yesterday's retrieval.
        self.assertEqual(await self.api.getTurn(turn_id=annual["turn_id"]), annual)
        changed = observe(self.index, self.analysts["india"], annual["turn_id"], 1)
        self.assertEqual((changed.facts, changed.schema_bytes), (frozenset(), 0))

    async def test_all_non_bi_operations_success_and_denial(self):
        self.assertTrue(
            any(t["thread_id"] == self.thread for t in (await self.api.listThreads())["items"])
        )
        self.assertEqual((await self.api.getThread(thread_id=self.thread))["thread_id"], self.thread)
        self.assertEqual(
            (await self.api.listBranches(thread_id=self.thread))["items"][0]["branch_id"], self.branch
        )
        question = await self.ask(SALES)
        self.assertEqual(question["status"], "needs_input")
        args = reply(question)
        await self.rejected(self.regional.clarifyTurn(**args), 404)
        ticket = await self.api.clarifyTurn(**args)
        self.assertEqual(await self.worker.once(), "succeeded")
        turn = await self.api.getTurn(turn_id=ticket["turn_id"])
        q = turn["turn_id"]
        thread = dict(thread_id=self.thread)
        listing = dict(**thread, branch_id=self.branch)
        self.assertEqual((await self.api.listTurns(**listing))["items"], [turn])
        feedback = dict(turn_id=q, idempotency_key=key(), body=dict(category="other"))
        await self.api.submitFeedback(**feedback)
        async with self.api.getTurnEvents(turn_id=q) as response:
            data = [
                json.loads(line[6:])
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]
        self.assertEqual([d["event_id"] for d in data], list(range(1, turn["last_event_id"] + 1)))
        self.assertEqual(data[-1]["status"], "succeeded")
        await self.fork(turn)
        await self.api.getResult(result_id=turn["result_id"])
        queued = await self.api.createTurn(**self.command(version=1))
        cancel = dict(turn_id=queued["turn_id"], idempotency_key=key())
        await self.rejected(self.regional.cancelTurn(**cancel), 404)
        await self.api.cancelTurn(**cancel)
        self.assertEqual((await self.api.getTurn(turn_id=queued["turn_id"]))["status"], "cancelled")
        admin = await self.client("synthetic-administrator")
        await self.rejected(admin.listThreads(), 403)
        await self.rejected(
            self.viewer.createThread(idempotency_key=key(), body={"title": "probe"}), 403
        )
        denied = {
            "getThread": thread,
            "listBranches": thread,
            "listTurns": listing,
            "getTurn": {"turn_id": q},
            "getResult": {"result_id": turn["result_id"]},
            "submitFeedback": feedback,
            "createTurn": self.command(version=1),
            "createBranch": dict(**thread, idempotency_key=key(), body={"from_turn_id": q}),
        }
        for op, fields in denied.items():
            with self.subTest(op=op):
                await self.rejected(getattr(self.regional, op)(**fields), 404)
        with self.assertRaises(APIError) as error:
            async with self.regional.getTurnEvents(turn_id=q):
                self.fail("foreign stream opened")
        self.assertEqual(error.exception.status, 404)
        self.assertEqual(
            set(denied) | {"listThreads", "createThread", "getTurnEvents", "cancelTurn", "clarifyTurn"},
            set(OPERATIONS) - {"getDashboard", "reviseDashboard"},
        )
