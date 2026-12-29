"""GPU 6dcb5f9 review. Enforce ticket lifetime at both return paths."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch
from uuid import UUID

import psycopg

from checks.catalogue import refresh
from checks.identities import INDIA, TENANT
from src.kestrel.domain.proposal import BYTE_FIXTURE, History
from src.kestrel.store import scoped
from src.kestrel.worker import memory
from src.kestrel.worker.guard import ProposalGuard
from tests.db.test_edits import EXCLUDE
from tests.db.test_pilot import PilotCase


class DelayedSummary(PilotCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        refresh(self.admin)
        self.actor = self.auth.resolve(self.token, "createTurn")
        self.guard = ProposalGuard(self.worker.jobs, self.warehouse, BYTE_FIXTURE)
        self.memory = self.guard.summaries
        self.first = await self.ask(EXCLUDE)
        for version in range(1, 4):
            await self.ask("Keep these filters for 2024.", version)
        self.ticket = self.memory.schedule(self.actor, UUID(self.branch), rendered_units=6144)
        self.assertIsNotNone(self.ticket)

    def count(self):
        return self.scalar("SELECT count(*) FROM kestrel.summaries WHERE branch_id=%s", self.branch)

    def short_ticket(self, seconds=0.2):
        return replace(
            self.ticket, deadline=self.scalar("SELECT clock_timestamp()") + timedelta(seconds=seconds)
        )

    async def test_expiry_while_waiting_for_branch_lock(self):
        for before in (0, 1):
            if before:
                self.memory.save(self.actor, self.ticket)
            with self.admin.transaction():
                self.admin.execute(
                    "SELECT 1 FROM kestrel.branches WHERE branch_id=%s FOR UPDATE", (self.branch,)
                )
                ticket = self.short_ticket(0.4)
                task = asyncio.create_task(asyncio.to_thread(self.memory.save, self.actor, ticket))
                blocked = False
                for _ in range(50):
                    if self.scalar(
                        "SELECT EXISTS(SELECT FROM pg_stat_activity WHERE pg_backend_pid()=ANY(pg_blocking_pids(pid)))"
                    ):
                        blocked = True
                        break
                    await asyncio.sleep(0.005)
                await asyncio.sleep(0.43)
            with self.assertRaisesRegex(PermissionError, "stale_summary"):
                await task
            self.assertTrue(blocked)
            self.assertEqual(self.count(), before)

    async def test_expiry_after_revalidating_citations(self):
        read = memory.latest

        def late(c, *args):
            value = read(c, *args)
            c.execute("SELECT pg_sleep(0.23)")
            return value

        for before in (0, 1):
            if before:
                self.memory.save(self.actor, self.ticket)
            with (
                self.subTest(existing=before),
                patch.object(memory, "latest", side_effect=late),
                self.assertRaisesRegex(PermissionError, "stale_summary"),
            ):
                self.memory.save(self.actor, self.short_ticket())
            self.assertEqual(self.count(), before)

    async def test_expiry_during_insert_rolls_back(self):
        execute = psycopg.Connection.execute
        delayed = []

        def delay(c, statement, *args, **kwargs):
            result = execute(c, statement, *args, **kwargs)
            if isinstance(statement, str) and "INSERT INTO summaries" in statement:
                delayed.append(True)
                execute(c, "SELECT pg_sleep(0.23)")
            return result

        with (
            patch.object(psycopg.Connection, "execute", delay),
            self.assertRaisesRegex(PermissionError, "stale_summary"),
        ):
            self.memory.save(self.actor, self.short_ticket())
        self.assertEqual(delayed, [True])
        self.assertEqual(self.count(), 0)

    async def test_prior_warehouse_authority_is_not_restored(self):
        summary = self.memory.save(self.actor, self.ticket)
        await self.api.createTurn(**self.command("Keep these filters for 2025.", 4))
        lease = self.worker.jobs.claim()
        self.guard.prompt(lease)
        self.assertEqual(len(self.memory.recall(lease).summary), 1)

        def check():
            # A warehouse-only change cannot alter the independent control policy.
            with scoped(self.workers, self.actor, "createTurn") as c:
                self.assertEqual(
                    c.execute(
                        "SELECT summary_id FROM summaries WHERE summary_id=%s", (summary,)
                    ).fetchone(),
                    (summary,),
                )
            self.assertEqual(self.memory.recall(lease), History())
            with self.assertRaisesRegex(PermissionError, "revoked_history"):
                self.memory.save(self.actor, self.ticket)
            with self.assertRaises(PermissionError):
                self.guard.prompt(lease)

        try:
            self.source.execute(
                "INSERT INTO sales_source.withdrawals VALUES(%s,%s,'India','F')", (TENANT, INDIA)
            )
            check()
        finally:
            self.source.execute(
                "DELETE FROM sales_source.withdrawals WHERE tenant_id=%s AND principal_id=%s AND product_id='F'",
                (TENANT, INDIA),
            )
        # After regrant the old warehouse scope version is still unusable.
        try:
            check()
        finally:
            self.worker.jobs.stop(lease)
        self.assertEqual(self.count(), 1)

    async def test_delayed_answer_cannot_use_a_revoked_older_citation(self):
        from src.kestrel.domain.proposal import validate_reply
        from src.kestrel.http.contract import encode
        from tests.db.test_proposal import proposal

        self.memory.save(self.actor, self.ticket)
        await self.api.createTurn(**self.command("Keep these filters for 2025.", 4))
        lease = self.worker.jobs.claim()
        try:
            prompt = self.guard.prompt(lease)
            self.assertTrue(self.memory.recall(lease).summary)
            content = encode(proposal(2025))
            self.assertEqual(
                validate_reply(prompt, prompt.binding, content, BYTE_FIXTURE).excluded, ("F",)
            )
            self.admin.execute(
                "UPDATE kestrel.results SET revoked_at=clock_timestamp() WHERE result_id=%s",
                (self.first["result_id"],),
            )
            self.assertFalse(self.memory.recall(lease).summary)
            with self.assertRaisesRegex(PermissionError, "stale_history"):
                self.guard.check(lease, prompt, content)
            # A fresh prompt may use the independently authorized head.
            fresh = self.guard.prompt(lease)
            self.assertEqual(self.guard.check(lease, fresh, content).excluded, ("F",))
        finally:
            self.worker.jobs.stop(lease)
