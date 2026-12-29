"""The pending operation intentionally survives every replacement worker."""

from tests.db.test_dashboard_ledger import BoardCase


class Interrupted(BoardCase):
    async def test_crash_between_dispatch_commit_and_native_send(self):
        from unittest.mock import patch

        turn = await self.submit()
        owner = self.worker.jobs.claim()
        invoke = self.bi.issue

        def die(*args, **kwargs):
            if args[1].step == "chart_bar":
                raise InterruptedError("simulated loss before send")
            return invoke(*args, **kwargs)

        # A terminated worker cannot run the normal cleanup handler.
        with (
            patch.object(self.bi, "issue", side_effect=die),
            patch(
                "src.kestrel.worker.revisions.Revisions.defer", side_effect=RuntimeError("worker gone")
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "worker gone"):
                self.worker.process(owner)
        self.assertEqual(
            self.scalar(
                "SELECT status FROM kestrel.operations WHERE turn_id=%s AND step_key='bi.v1.chart_bar'",
                turn,
            ),
            "dispatching",
        )
        for _ in range(3):
            self.expire(turn)
            self.assertEqual(await self.worker.once(), "reconcile")
            self.assertEqual(len(self.bi.sent), 2)
            self.assertEqual(self.revisions(), [])
        self.assertEqual(
            self.scalar(
                "SELECT status FROM kestrel.operations WHERE turn_id=%s AND step_key='bi.v1.chart_bar'",
                turn,
            ),
            "unknown",
        )
