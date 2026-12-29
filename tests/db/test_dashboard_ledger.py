"""K29/K30. Real API, lease and both PG17 databases. BI double limited to fault injection."""

import asyncio
import hashlib
import json
from uuid import uuid4

import psycopg

from checks.catalogue import publisher, refresh
from src.kestrel.control.service import Control
from src.kestrel.domain.dashboard import STEPS, Binding, Conflict, Pending, Receipt
from src.kestrel.http.routes import create_api
from src.kestrel.store import scoped
from src.kestrel.worker.leases import Fenced
from src.kestrel.worker.pilot import PilotWorker
from tests.db.support import key
from tests.db.test_operations import T3, T4, T5, sales_turn
from tests.db.test_pilot import PilotCase


class FaultBI:
    def __init__(self, owner):
        self.owner = owner
        self.link = Binding(instance=uuid4(), owner=1, dataset=2, source="a" * 64)
        self.effects = {}
        self.sent = []
        self.drop = None
        self.unreachable = False
        self.changed = set()
        self.after = None

    def binding(self, actor):
        if actor.principal_id != self.owner:
            raise PermissionError
        return self.link

    def issue(self, actor, intent, wire, series, *, lease):
        assert lease is not None
        assert intent.spec.binding == self.binding(actor)
        assert intent.marker not in self.sent and intent.wire == wire.digest
        self.sent.append(intent.marker)
        body = json.loads(wire.body)
        assert not body.get("published") and not body.get("roles")
        native = (
            intent.spec.binding.dataset
            if intent.read
            else int(wire.path.split("/")[-1])
            if intent.step == "layout"
            else len(self.sent) + 100
        )
        if self.drop == ("before", intent.step):
            raise ConnectionError
        self.effects[intent.marker] = Receipt(
            native=native, version=hashlib.sha256(wire.body).hexdigest()
        )
        if self.after:
            self.after(intent)
        if self.drop == intent.step:
            self.drop = None
            raise ConnectionError

    def observe(self, actor, intent, wire, history):
        assert intent.wire == wire.digest
        if self.unreachable or intent.marker not in self.effects:
            raise Pending
        return self.effects[intent.marker]

    def verify(self, actor, history, series):
        assert tuple(history) == STEPS
        if self.unreachable:
            raise Pending
        if history["draft"].receipt.native in self.changed:
            raise Conflict
        assert all(self.effects[entry.intent.marker] == entry.receipt for entry in history.values())
        assert history["draft"].receipt.native == history["layout"].receipt.native
        assert [sum(row[i] for row in series.rows) for i in (1, 2)] == [350, 180]


class BoardCase(PilotCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.bi = FaultBI(self.auth.resolve(self.token, "getDashboard").principal_id)
        self.service = Control(self.pool, warehouse=self.warehouse, dashboards=self.bi)
        self.app = create_api(self.auth, self.service.handlers())
        self.api = await self.client()
        self.worker = PilotWorker(self.worker.jobs, self.warehouse, dashboards=self.bi)
        self.rank = await sales_turn(self, T3, 0)
        self.fixed = await sales_turn(self, T4, 1)
        self.create = self.command(T5["input"], version=2)

    def expire(self, turn):
        self.admin.execute(
            "UPDATE kestrel.turns SET lease_until=now()-interval '1 second' WHERE turn_id=%s", (turn,)
        )

    def revisions(self):
        return self.admin.execute(
            """SELECT revision,native_id,chart_map FROM kestrel.dashboard_revisions
            WHERE thread_id=%s ORDER BY revision""",
            (self.thread,),
        ).fetchall()

    async def submit(self):
        ticket = await self.api.createTurn(**self.create)
        self.assertEqual(await self.api.createTurn(**self.create), ticket)
        return ticket["turn_id"]

    async def created(self):
        turn = await self.submit()
        self.assertEqual(await self.worker.once(), "succeeded")
        doc = await self.api.getTurn(turn_id=turn)
        self.assertEqual(doc["dashboard_revision"], 1)
        self.assertEqual(doc["result_id"], self.fixed["result_id"])
        self.assertEqual(len(self.revisions()), 1)
        return doc["dashboard_id"]

    def edit(self, board, version=3, rev=1, branch=None, text=None):
        return dict(
            dashboard_id=board,
            idempotency_key=key(),
            body=dict(
                thread_id=self.thread,
                branch_id=branch or self.branch,
                expected_version=version,
                base_revision=rev,
                text=text or T5["edit"],
            ),
        )


class DashboardLedger(BoardCase):
    async def test_catalogue_change_between_preview_and_first_native_write(self):
        def rotate(intent):
            if intent.step == "preview_table":
                refresh(self.admin)

        self.bi.after = rotate
        turn = await self.submit()
        self.assertEqual(await self.worker.once(), "denied")
        self.assertEqual(len(self.bi.sent), 2)
        self.assertEqual(self.revisions(), [])
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.operations WHERE turn_id=%s AND kind<>'preview'", turn
            ),
            0,
        )

    async def test_withdrawal_hides_completed_dashboard_and_blocks_copy(self):
        board = await self.created()
        self.addCleanup(refresh, self.admin)
        with publisher(self.admin):
            self.assertEqual(
                self.admin.execute("""UPDATE catalogue_items SET revoked_at=now()
               WHERE item_key='product_id' AND catalogue_id=(SELECT catalogue_id FROM catalogue_releases
                    WHERE status='active' AND domain='sales')""").rowcount,
                1,
            )
        await self.rejected(self.api.getDashboard(dashboard_id=board), 404)
        await self.rejected(self.api.reviseDashboard(**self.edit(board)), 404)
        self.assertEqual(len(self.bi.sent), 6)
        self.assertEqual(len(self.revisions()), 1)

    async def test_create_once(self):
        board = await self.created()
        saved = await self.api.getDashboard(dashboard_id=board)
        self.assertEqual(saved["url_path"], f"/bi/dashboard/{board}/")
        self.assertEqual(len(self.bi.sent), 6)
        self.assertEqual(len(set(self.bi.sent)), 6)
        self.assertEqual(set(self.revisions()[0][2]), {"bar", "table"})
        await self.submit()
        self.assertIsNone(await self.worker.once())
        for user in ("synthetic-viewer", "synthetic-other", "synthetic-regional"):
            viewer = await self.client(user)
            await self.rejected(viewer.getDashboard(dashboard_id=board), 404)
        self.source.execute(
            "UPDATE kestrel_jobs.receipts SET revoked_at=now() WHERE result_id=%s",
            (self.rank["result_id"],),
        )
        await self.rejected(self.api.getDashboard(dashboard_id=board), 404)

    async def test_unknown_then_single_promotion(self):
        self.bi.drop = "chart_bar"
        turn = await self.submit()
        old = self.worker.jobs.claim()
        self.assertEqual(self.worker.process(old), "reconcile")
        self.assertEqual(len(self.bi.sent), 3)
        self.assertEqual(self.revisions(), [])
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.operations WHERE operation_id=%s", self.bi.sent[-1]),
            "unknown",
        )
        self.assertEqual(await self.submit(), turn)
        self.expire(turn)
        fresh = PilotWorker(self.worker.jobs, self.warehouse, dashboards=self.bi)
        self.assertEqual(await fresh.once(), "queued")
        with self.assertRaises(Fenced):
            self.worker.check_active(old)
        self.assertEqual(await fresh.once(), "succeeded")
        self.assertEqual(len(self.bi.sent), 6)
        self.assertEqual(len(self.revisions()), 1)
        self.assertEqual((await self.api.getTurn(turn_id=turn))["dashboard_revision"], 1)

    async def test_revision_copy(self):
        board = await self.created()
        original = self.revisions()
        cmd = self.edit(board)
        ticket = await self.api.reviseDashboard(**cmd)
        self.assertEqual(await self.worker.once(), "succeeded")
        self.assertEqual(await self.api.reviseDashboard(**cmd), ticket)
        self.assertEqual((await self.api.getDashboard(dashboard_id=board))["revision"], 2)
        old, new = self.revisions()
        self.assertEqual([old], original)
        self.assertNotEqual(old[1], new[1])
        for part in old[2]:
            self.assertNotEqual(old[2][part]["native"], new[2][part]["native"])
        await self.rejected(self.api.reviseDashboard(**self.edit(board)), 409, "revision_conflict")

    async def test_edit_precondition_and_branch_contention(self):
        board = await self.created()
        result = await self.ask(T5["edit"], version=3, dashboard_id=board)
        self.assertEqual(result["problem"]["code"], "revision_required")
        self.assertEqual(len(self.bi.sent), 6)
        fork = await self.api.createBranch(
            thread_id=self.thread, idempotency_key=key(), body={"from_turn_id": await self.submit()}
        )
        cmd = self.edit(board)
        a, b = await asyncio.gather(self.api.reviseDashboard(**cmd), self.api.reviseDashboard(**cmd))
        self.assertEqual(a, b)
        await self.rejected(
            self.api.reviseDashboard(**self.edit(board, version=0, branch=fork["branch_id"])),
            409,
            "dashboard_busy",
        )
        await self.rejected(
            self.api.reviseDashboard(**(cmd | {"body": cmd["body"] | {"text": "publish"}})),
            409,
            "idempotency_conflict",
        )
        self.assertEqual(await self.worker.once(), "succeeded")
        self.assertEqual(len(self.revisions()), 2)
        self.assertEqual((await self.api.getTurn(turn_id=await self.submit()))["dashboard_revision"], 1)

    async def test_loss_after_layout_and_cancellation(self):
        board = await self.created()
        prior = self.revisions()
        cmd = self.edit(board)
        self.bi.drop = "layout"
        ticket = await self.api.reviseDashboard(**cmd)
        self.assertEqual(await self.worker.once(), "reconcile")
        self.assertEqual((await self.api.getDashboard(dashboard_id=board))["revision"], 1)
        self.assertEqual(self.revisions(), prior)
        await self.cancel(ticket)
        self.expire(ticket["turn_id"])
        await self.worker.once()
        self.assertEqual((await self.api.getTurn(turn_id=ticket["turn_id"]))["status"], "cancelled")
        self.assertEqual(self.revisions(), prior)
        self.assertEqual(len(self.bi.sent), 12)

    async def test_ambiguous_lookup_escalates_once_and_never_blindly_retries(self):
        self.bi.drop = "draft"
        turn = await self.submit()
        self.assertEqual(await self.worker.once(), "reconcile")
        saved = self.bi.effects.pop(self.bi.sent[-1])
        self.expire(turn)
        lease = self.worker.jobs.claim()
        with self.admin.transaction():
            self.admin.execute("SELECT set_config('kestrel.lease_token',%s,true)", (str(lease.token),))
            self.admin.execute(
                """UPDATE kestrel.operations SET created_at=now()-interval '3 minutes'
                  WHERE turn_id=%s AND status='unknown'""",
                (turn,),
            )
        self.assertEqual(self.worker.process(lease), "reconcile")
        for _ in range(3):
            self.expire(turn)
            self.assertEqual(await self.worker.once(), "reconcile")
            self.assertEqual(len(self.bi.sent), 5)
            self.assertEqual(self.revisions(), [])
        self.assertEqual(
            self.scalar(
                """SELECT count(*) FROM kestrel.audit WHERE turn_id=%s
            AND action='reconcile_dashboard' AND decision='review_required'""",
                turn,
            ),
            1,
        )
        doc = await self.api.getTurn(turn_id=turn)
        self.assertEqual(doc["status"], "reconciling")
        self.assertNotIn("dashboard_id", doc)
        self.bi.effects[self.bi.sent[-1]] = saved
        self.admin.execute(
            "UPDATE kestrel.turns SET deadline_at=now()-interval '1 second' WHERE turn_id=%s", (turn,)
        )
        self.expire(turn)
        await self.worker.once()
        self.assertEqual((await self.api.getTurn(turn_id=turn))["status"], "expired")
        self.assertEqual(len(self.bi.sent), 5)
        self.assertEqual(self.revisions(), [])

    async def test_in_flight_definitions_immutable(self):
        self.bi.drop = "chart_bar"
        turn = await self.submit()
        self.assertEqual(await self.worker.once(), "reconcile")
        self.expire(turn)
        jobs = self.worker.jobs
        lease = jobs.claim()
        for field in (
            "metadata=jsonb_set(metadata,'{wire}',to_jsonb(repeat('0',64)))",
            "status='failed'",
            "status='cancelled'",
        ):
            with (
                self.assertRaises(psycopg.errors.CheckViolation),
                jobs.locked(lease, cleanup=True) as (db, _),
            ):
                db.execute(f"UPDATE operations SET {field} WHERE operation_id=%s", (self.bi.sent[-1],))
        self.assertEqual(self.worker.process(lease), "queued")
        self.assertEqual(await self.worker.once(), "succeeded")
        for pool in (self.pool, self.workers):
            actor = self.auth.resolve(self.token, "getDashboard")
            with (
                self.assertRaises(psycopg.errors.InsufficientPrivilege),
                scoped(pool, actor, "getDashboard") as db,
            ):
                db.execute("UPDATE dashboards SET revision=100 WHERE thread_id=%s", (self.thread,))
        self.assertEqual(len(self.revisions()), 1)

    async def test_native_edit_before_cas_keeps_prior_pointer(self):
        board = await self.created()
        original = self.revisions()
        native = int(original[0][1].split(":")[-1])

        def alter(intent):
            if intent.step == "layout":
                self.bi.changed.add(native)

        self.bi.after = alter
        ticket = await self.api.reviseDashboard(**self.edit(board))
        self.assertEqual(await self.worker.once(), "reconcile")
        self.assertEqual(self.revisions(), original)
        self.expire(ticket["turn_id"])
        self.assertEqual(await self.worker.once(), "queued")
        self.assertEqual(await self.worker.once(), "failed")
        doc = await self.api.getTurn(turn_id=ticket["turn_id"])
        self.assertEqual(doc["problem"]["code"], "revision_conflict")
        self.assertEqual(len(self.bi.sent), 12)
        self.assertEqual(self.revisions(), original)
        await self.rejected(self.api.getDashboard(dashboard_id=board), 503, "revision_conflict")

    async def test_no_copy_without_authority(self):
        board = await self.created()
        for name in ("synthetic-viewer", "synthetic-other", "synthetic-regional"):
            other = await self.client(name)
            await self.rejected(
                other.reviseDashboard(**self.edit(board)), 403 if name == "synthetic-viewer" else 404
            )
        self.assertEqual(len(self.bi.sent), 6)
        self.assertIsNone(await self.worker.once())

    async def test_late_change_to_copy_source_refuses_next_read_and_edit(self):
        board = await self.created()
        await self.api.reviseDashboard(**self.edit(board))
        self.assertEqual(await self.worker.once(), "succeeded")
        both = self.revisions()
        self.assertEqual(len(both), 2)
        self.assertEqual((await self.api.getDashboard(dashboard_id=board))["revision"], 2)
        # The change arrives after a successful CAS. No subsequent request should silently rebase.
        self.bi.changed.add(int(both[0][1].split(":")[-1]))
        await self.rejected(self.api.getDashboard(dashboard_id=board), 503, "revision_conflict")
        await self.rejected(
            self.api.reviseDashboard(
                **self.edit(board, 4, 2, text="Change the product chart to a vertical bar chart.")
            ),
            409,
            "revision_conflict",
        )
        self.assertEqual(len(self.bi.sent), 12)
        self.assertIsNone(await self.worker.once())
        self.assertEqual(both, self.revisions())

    async def test_unavailable_preview_never_authorizes_a_write(self):
        self.bi.unreachable = True
        turn = await self.submit()
        self.assertEqual(await self.worker.once(), "reconcile")
        self.assertEqual(len(self.bi.sent), 1)
        self.expire(turn)
        self.assertEqual(await self.worker.once(), "reconcile")
        self.assertEqual(len(self.bi.sent), 1)
        self.bi.unreachable = False
        self.expire(turn)
        self.assertEqual(await self.worker.once(), "queued")
        self.assertEqual(await self.worker.once(), "succeeded")
        self.assertEqual(len(self.bi.sent), 6)
        self.assertEqual(len(self.revisions()), 1)
