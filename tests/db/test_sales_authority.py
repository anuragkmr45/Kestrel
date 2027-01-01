"""Exercise the real deterministic request path under catalogue change and revocation."""

from unittest.mock import patch

from checks.catalogue import publisher, refresh
from checks.identities import TENANT
from tests.db.test_pilot import T1, PilotCase


class SalesAuthority(PilotCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.release = refresh(self.admin)
        self.addCleanup(refresh, self.admin)

    def revoke(self, key):
        with publisher(self.admin):
            self.assertEqual(
                self.admin.execute(
                    "UPDATE catalogue_items SET revoked_at=now() WHERE catalogue_id=%s AND item_key=%s",
                    (self.release, key),
                ).rowcount,
                1,
            )

    def no_effect(self, turn):
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", turn), 0
        )
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 0
        )

    async def test_metric_withdrawal_blocks_cpu_query_before_warehouse_planning(self):
        self.revoke("net_revenue")
        ticket = await self.api.createTurn(**self.command(T1))
        with patch.object(self.warehouse, "preflight", wraps=self.warehouse.preflight) as plan:
            self.assertEqual(await self.worker.once(), "denied")
            plan.assert_not_called()
        self.no_effect(ticket["turn_id"])

    async def test_release_rollover_during_preflight_does_not_rebind_turn(self):
        native = self.warehouse.preflight

        def rotate(*args, **kwargs):
            result = native(*args, **kwargs)
            refresh(self.admin)
            return result

        ticket = await self.api.createTurn(**self.command(T1))
        with patch.object(self.warehouse, "preflight", side_effect=rotate):
            self.assertEqual(await self.worker.once(), "denied")
        self.no_effect(ticket["turn_id"])
        self.assertEqual(
            self.scalar("SELECT catalogue_id FROM kestrel.turns WHERE turn_id=%s", ticket["turn_id"]),
            self.release,
        )

    async def test_existing_answer_survives_compatible_retirement_but_not_revocation(self):
        turn = await self.ask(T1)
        key = turn["turn_id"]
        self.assertEqual(
            self.scalar("SELECT catalogue_id FROM kestrel.turns WHERE turn_id=%s", key), self.release
        )
        self.assertEqual(
            self.scalar("SELECT checkpoint->>'catalogue_id' FROM kestrel.turns WHERE turn_id=%s", key),
            str(self.release),
        )
        refresh(self.admin)
        self.assertEqual(await self.api.getTurn(turn_id=key), turn)
        self.assertEqual((await self.api.getResult(result_id=turn["result_id"]))["rows"], [["400.00"]])
        self.revoke("business_day")
        await self.rejected(self.api.getTurn(turn_id=key), 404)
        await self.rejected(self.api.getResult(result_id=turn["result_id"]), 404)
        self.assertEqual(
            (await self.api.listTurns(thread_id=self.thread, branch_id=self.branch))["items"], []
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.operations WHERE tenant_id=%s AND turn_id=%s", TENANT, key
            ),
            1,
        )

    async def test_definition_mismatch_and_missing_edge_close_execution(self):
        for sql in (
            """UPDATE kestrel.catalogue_items SET definition=definition || '{"currency":"USD"}'::jsonb
               WHERE catalogue_id=%s AND item_key='net_revenue'""",
            """UPDATE kestrel.catalogue_links SET rule='{"alias":"other"}'::jsonb
               WHERE catalogue_id=%s AND relation='requires'""",
        ):
            with self.subTest(change=sql.split()[1]):
                release = refresh(self.admin)
                self.assertGreater(self.admin.execute(sql, (release,)).rowcount, 0)
                denied = await self.ask(T1)
                self.assertEqual(denied["status"], "denied")
                self.no_effect(denied["turn_id"])

    async def test_partial_revocation_preserves_independent_scope_and_blocks_unbound_calls(self):
        import psycopg

        from checks.identities import OTHER
        from src.kestrel.store import scoped

        self.revoke("regional_day")
        outside = refresh(self.admin, tenant=OTHER)
        regional = self.auth.resolve(self.issuer.issue("synthetic-regional"), "listThreads")
        for actor, truth in ((self.auth.resolve(self.token, "createTurn"), True), (regional, False)):
            for pool in (self.pool, self.workers):
                with scoped(pool, actor, "listTurns") as c:
                    self.assertEqual(
                        c.execute(
                            "SELECT sales_evidence(%s),sales_evidence(%s)", (self.release, outside)
                        ).fetchone(),
                        (truth, False),
                    )
                    c.execute("SELECT set_config('kestrel.policy_revision','obsolete',true)")
                    self.assertFalse(
                        c.execute("SELECT sales_evidence(%s)", (self.release,)).fetchone()[0]
                    )
        with self.pool.connection() as c:
            self.assertFalse(c.execute("SELECT sales_evidence(%s)", (self.release,)).fetchone()[0])
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                c.execute("SELECT * FROM catalogue_items LIMIT 1")
        self.assertEqual((await self.ask(T1))["status"], "succeeded")

    async def test_withdrawal_after_warehouse_commit_cannot_publish_or_resubmit(self):
        original = self.warehouse.receipt
        ticket = await self.api.createTurn(**self.command(T1))

        def withdraw(*args, **kwargs):
            result = original(*args, **kwargs)
            if kwargs.get("action") == "submit":
                self.revoke("product_id")
            return result

        with patch.object(self.warehouse, "receipt", side_effect=withdraw) as calls:
            self.assertEqual(await self.worker.once(), "denied")
            self.assertIsNone(await self.worker.once())
            self.assertEqual(calls.call_count, 1)
        key = ticket["turn_id"]
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.operations WHERE turn_id=%s", key), "succeeded"
        )
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 0
        )
        result = self.scalar("SELECT external_ref FROM kestrel.operations WHERE turn_id=%s", key)
        await self.rejected(self.api.getResult(result_id=result), 404)
        turn = await self.api.getTurn(turn_id=key)
        self.assertEqual(turn["status"], "denied")
        self.assertFalse({"answer", "result_id", "analysis"} & turn.keys())

    async def test_rank_retirement_then_revocation_blocks_retained_result_and_fork(self):
        from tests.db.support import key
        from tests.db.test_operations import T3, T4

        rank = await self.ask(T3["input"])
        self.assertIn("result_id", rank)
        refresh(self.admin)
        fixed = await self.ask(T4["input"], version=1)
        self.assertIn("180.00", fixed["answer"])
        self.revoke("product_id")
        await self.rejected(self.api.getResult(result_id=fixed["result_id"]), 404)
        await self.rejected(self.api.getTurn(turn_id=fixed["turn_id"]), 404)
        await self.rejected(
            self.api.createBranch(
                thread_id=self.thread, idempotency_key=key(), body={"from_turn_id": fixed["turn_id"]}
            ),
            404,
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.branches WHERE thread_id=%s", self.thread), 1
        )

    async def test_withdraw_retired_release_with_an_active_successor(self):
        from tests.db.test_operations import FRESH, T3, T4

        ranking = await self.ask(T3["input"])
        refresh(self.admin)
        fixed = await self.ask(T4["input"], version=1)
        self.assertIn("180.00", fixed["answer"])
        with publisher(self.admin):
            self.assertEqual(
                self.admin.execute(
                    """UPDATE catalogue_releases SET status='revoked'
                       WHERE tenant_id=%s AND catalogue_id=%s AND status='retired'""",
                    (TENANT, self.release),
                ).rowcount,
                1,
            )
        for hidden in ranking, fixed:
            await self.rejected(self.api.getResult(result_id=hidden["result_id"]), 404)
            await self.rejected(self.api.getTurn(turn_id=hidden["turn_id"]), 404)
        self.assertEqual(
            (await self.api.listTurns(thread_id=self.thread, branch_id=self.branch))["items"], []
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE thread_id=%s", self.thread), 2
        )
        # The independent rank on fresh state carries no reference to the retired group.
        topic = await self.new_thread()
        self.thread, self.branch = topic["thread_id"], topic["root_branch_id"]
        fresh = await self.ask(FRESH["input"])
        self.assertIn("270.00", fresh["answer"])

    async def test_upgrade_only_intact_legacy_fixture_once(self):
        from uuid import uuid4

        from checks.catalogue import upgrade_sales

        def seed_old():
            old = uuid4()
            with publisher(self.admin):
                self.admin.execute(
                    "UPDATE catalogue_releases SET status='retired' WHERE status='active' AND domain='sales'"
                )
                self.admin.execute(
                    """INSERT INTO catalogue_releases(tenant_id,catalogue_id,domain,source_revision,status)
                 VALUES(%s,%s,'sales','synthetic-sales-v1','active')""",
                    (TENANT, old),
                )
                self.admin.execute(
                    """INSERT INTO catalogue_items(tenant_id,catalogue_id,item_id,kind,item_key,
                 revision,description,definition,access_key)
                 SELECT tenant_id,%s,item_id,kind,item_key,revision,description,'{}',access_key
                 FROM catalogue_items WHERE catalogue_id=%s AND (access_key='india:v1' OR item_key='regional_sales')""",
                    (old, self.release),
                )
                self.admin.execute(
                    """INSERT INTO catalogue_aliases SELECT tenant_id,%s,alias,item_id,NULL
                    FROM catalogue_aliases WHERE catalogue_id=%s""",
                    (old, self.release),
                )
                self.admin.execute(
                    """INSERT INTO catalogue_links SELECT l.tenant_id,%s,l.source_id,l.target_id,l.relation,l.rule
                 FROM catalogue_links l JOIN catalogue_items i ON (i.catalogue_id,i.item_id)=(l.catalogue_id,l.source_id)
                 WHERE l.catalogue_id=%s AND i.access_key='india:v1'""",
                    (old, self.release),
                )
                self.admin.execute(
                    """INSERT INTO catalogue_links SELECT s.tenant_id,s.catalogue_id,s.item_id,t.item_id,'contains','{}'
                  FROM catalogue_items s JOIN catalogue_items t USING(tenant_id,catalogue_id)
                  WHERE s.catalogue_id=%s AND s.item_key='regional_sales' AND t.item_key='product_id'""",
                    (old,),
                )
            return old

        old = seed_old()
        self.assertTrue(upgrade_sales(self.admin))
        self.assertFalse(upgrade_sales(self.admin))
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.catalogue_releases WHERE catalogue_id=%s", old),
            "retired",
        )
        retired = seed_old()
        with publisher(self.admin):
            self.admin.execute(
                "UPDATE catalogue_aliases SET revoked_at=now() WHERE catalogue_id=%s", (retired,)
            )
        self.assertFalse(upgrade_sales(self.admin))
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.catalogue_releases WHERE catalogue_id=%s", retired),
            "active",
        )
        blocked = await self.ask(T1)
        self.assertEqual(blocked["status"], "denied")
        self.no_effect(blocked["turn_id"])

    async def test_permissions_rechecked_after_history_access_to_warehouse(self):
        turn = await self.ask(T1)
        original = self.warehouse.visible

        def withdraw_after_check(*args):
            result = original(*args)
            self.revoke("certified.daily_sales")
            return result

        with patch.object(self.warehouse, "visible", side_effect=withdraw_after_check):
            await self.rejected(self.api.getTurn(turn_id=turn["turn_id"]), 404)

    async def test_legacy_history_requires_current_definition_if_no_pin(self):
        turn = await self.ask(T1)
        self.admin.execute(
            "UPDATE kestrel.turns SET catalogue_id=NULL WHERE turn_id=%s", (turn["turn_id"],)
        )
        self.assertEqual(await self.api.getTurn(turn_id=turn["turn_id"]), turn)
        self.revoke("net_revenue")
        await self.rejected(self.api.getTurn(turn_id=turn["turn_id"]), 404)
        await self.rejected(self.api.getResult(result_id=turn["result_id"]), 404)
