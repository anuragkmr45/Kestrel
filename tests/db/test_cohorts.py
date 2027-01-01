"""K15. Two real PostgreSQL roles and bounded ranked receipt payloads."""

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from checks.identities import INDIA, REGIONAL, TENANT
from checks.install import WAREHOUSE, connect
from src.kestrel.domain.identity import Principal
from src.kestrel.domain.plan import FIRST
from src.kestrel.store import service_pool
from warehouse.adapter import FIXED
from warehouse.cohorts import RankedWarehouse, RankPlan, resolve


class Members(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = cls.enterClassContext(connect(WAREHOUSE))
        cls.db = RankedWarehouse(cls.enterClassContext(service_pool("k_executor", size=1)))

    def setUp(self):
        self.until = datetime.now(UTC) + timedelta(minutes=5)
        self.actor = Principal(
            TENANT,
            INDIA,
            "business_analyst",
            "india:v1",
            "1",
            self.until,
            frozenset({"analyze", "read_result"}),
        )
        self.source = self.db.prepare(self.actor, RankPlan())
        self.op = uuid4()

    def submit(self):
        return self.db.receipt(self.actor, self.op, self.source, action="submit", deadline=self.until)

    def members(self, key, actor=None, snapshot=FIRST):
        actor = actor or self.actor
        with self.db.session(actor) as c:
            return resolve(c, actor, key, snapshot, "India")

    def test_lost_reply_and_changed_facts(self):
        self.assertEqual([v["name"] for v in self.source.plan.columns()], ["product_id", "net_revenue"])
        original = self.submit()
        self.assertEqual(
            original.rows,
            [[k, str(n) + ".00"] for k, n in zip("ABCDE", [90, 80, 70, 60, 50], strict=True)],
        )
        with self.db.session(self.actor) as c:
            cohort = resolve(c, self.actor, original.result_id, FIRST, "India")
            self.assertEqual(cohort.members, tuple("ABCDE"))
            self.assertEqual(cohort.expires_at, self.source.expires_at)
            rows = c.execute(
                FIXED,
                {
                    "cohort_id": original.result_id,
                    "snapshot_id": FIRST,
                    "country": "India",
                    "start": "2024-01-01",
                    "end_exclusive": "2025-01-01",
                    "currency": "INR",
                },
            ).fetchall()
            self.assertEqual(rows, list(zip("ABCDE", [50, 60, 40, 20, 10], strict=True)))
        # A regression probe on the disposable synthetic warehouse. Restore the fixture even on failure.
        change = "UPDATE sales_source.daily SET net_amount=%s WHERE snapshot_id=%s AND product_id='F' AND business_day=DATE '2025-03-06'"
        try:
            self.admin.execute(change, (500, FIRST))
            with patch.object(self.db, "compute", side_effect=AssertionError("reissued query")):
                self.assertEqual(self.db.receipt(self.actor, self.op, self.source), original)
                self.assertEqual(self.members(original.result_id), cohort)
        finally:
            self.admin.execute(change, (50, FIRST))

    def test_stop_before_late_arrival(self):
        self.assertEqual(
            self.db.receipt(self.actor, self.op, self.source, action="stop_if_absent").status, "stopped"
        )
        with patch.object(self.db, "compute", side_effect=AssertionError("issued late query")):
            self.assertEqual(self.submit().status, "stopped")

    def test_actor_revision_and_snapshot(self):
        key = self.submit().result_id
        for actor in [
            replace(self.actor, principal_id=REGIONAL, scope_ref="regional:v1"),
            replace(self.actor, policy_revision="2"),
            replace(self.actor, grants=frozenset()),
        ]:
            with self.assertRaises(PermissionError):
                self.members(key, actor)
        with self.assertRaises(PermissionError):
            self.members(key, snapshot=uuid4())
        with self.assertRaises(ValueError):
            self.db.receipt(
                self.actor, self.op, self.source.model_copy(update={"plan": RankPlan(top_n=3)})
            )

    def test_withdrawal_and_regrant(self):
        key = self.submit().result_id
        try:
            self.admin.execute(
                "INSERT INTO sales_source.withdrawals VALUES(%s,%s,'India','A')", (TENANT, INDIA)
            )
            with self.assertRaises(PermissionError):
                self.members(key)
        finally:
            self.admin.execute(
                "DELETE FROM sales_source.withdrawals WHERE tenant_id=%s AND principal_id=%s AND country='India' AND product_id='A'",
                (TENANT, INDIA),
            )
        with self.assertRaises(PermissionError):
            self.members(key)

    def test_revoked_receipt(self):
        key = self.submit().result_id
        self.admin.execute(
            "UPDATE kestrel_jobs.receipts SET revoked_at=now() WHERE result_id=%s", (key,)
        )
        with self.assertRaises(PermissionError):
            self.members(key)

    def test_expired_cohort(self):
        self.source = self.source.model_copy(
            update={"expires_at": datetime.now(UTC) + timedelta(seconds=2)}
        )
        key = self.submit().result_id
        self.admin.execute(
            "SELECT pg_sleep(greatest(0, extract(epoch FROM %s::timestamptz - clock_timestamp())))",
            (self.source.expires_at,),
        )
        with self.assertRaises(PermissionError):
            self.members(key)
        with self.assertRaises(PermissionError):
            self.db.receipt(self.actor, self.op, self.source)

    def test_duplicate_members_withhold_every_row(self):
        with patch.object(self.db, "compute", return_value=[["A", "90.00"], ["A", "80.00"]]):
            key = self.submit().result_id
        with self.assertRaises(PermissionError):
            self.members(key)
