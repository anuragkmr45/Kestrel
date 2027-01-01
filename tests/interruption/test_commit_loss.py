"""R09 scope loss during K24 recovery must leave an unverified receipt held."""

from checks.identities import INDIA, TENANT
from tests.db.test_commit_loss import CommitLoss


class Withdrawn(CommitLoss):
    async def test_regrant_after_commit_cannot_publish_or_repeat(self):
        await self.lose()
        self.source.execute(
            "INSERT INTO sales_source.withdrawals VALUES(%s,%s,'India','F')", (TENANT, INDIA)
        )
        try:
            with self.lookup_only():
                self.assertEqual(await self.fresh.once(), "reconcile")
            self.assert_pending()
            await self.rejected(self.api.getResult(result_id=str(self.result)), 404)
        finally:
            self.source.execute(
                """DELETE FROM sales_source.withdrawals
                   WHERE tenant_id=%s AND principal_id=%s AND product_id='F'""",
                (TENANT, INDIA),
            )
        self.expire()
        with self.lookup_only():
            self.assertEqual(await self.fresh.once(), "reconcile")
        self.assert_pending()
        await self.rejected(self.api.getResult(result_id=str(self.result)), 404)
        self.assertIsNone(await self.fresh.once())
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.results WHERE operation_id=%s", self.op), 0
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.analysis_states WHERE turn_id=%s", self.turn), 0
        )
