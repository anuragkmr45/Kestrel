"""K09/K32. Two independent sort directions over a private, bounded admission window."""

import asyncio
from threading import Event
from unittest.mock import patch

from src.kestrel.control import commands
from src.kestrel.http.contract import MAX_PAGE, encode
from tests.db.support import DatabaseCase, key


class HistoryWindow(DatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.scope = {"thread_id": self.thread, "branch_id": self.branch}

    async def add(self, text="Internal test"):
        ticket = await self.api.createTurn(**self.command(text))
        await self.cancel(ticket)
        return ticket["turn_id"]

    async def test_uncommitted_admission_does_not_appear_halfway(self):
        old = [await self.add() for _ in range(3)]
        held, resume = Event(), Event()
        audit = commands.audit

        def pending(c, call, **body):
            audit(c, call, **body)
            held.set()
            if not resume.wait(3):
                raise TimeoutError("cutoff observation lost")

        with patch.object(commands, "audit", new=pending):
            arriving = asyncio.create_task(self.api.createTurn(**self.command("Still pending")))
            try:
                self.assertTrue(await asyncio.to_thread(held.wait, 2))
                # This SELECT must observe the already committed window, without
                # waiting for the writing transaction or sharing its connection.
                first = await self.api.listTurns(**self.scope, limit=1)
            finally:
                resume.set()
                late = await arriving
        second = await self.api.listTurns(**self.scope, cursor=first["next_cursor"])
        self.assertEqual([r["turn_id"] for r in first["items"] + second["items"]], old)
        fresh = await self.api.listTurns(**self.scope)
        self.assertEqual(fresh["items"][-1]["turn_id"], late["turn_id"])
        await self.cancel(late)

    async def test_equal_instants_large_items_and_later_insert_in_both_orders(self):
        self.assertEqual(await self.api.listTurns(**self.scope, order="newest"), {"items": []})
        ids = sorted([await self.add() for _ in range(100)])
        # The owner prepares older imported rows with tied instants. The API
        # role has no ability to set timestamps or mutate old user input.
        self.admin.execute(
            """WITH sequence AS (
                 SELECT turn_id,(row_number() OVER (ORDER BY turn_id)-1)/4 AS n
                 FROM kestrel.turns WHERE branch_id=%s)
               UPDATE kestrel.turns t SET
                   created_at='2024-01-01 00:00:00+00'::timestamptz+s.n*interval '1 second',
                   input_text=repeat('प',8000) FROM sequence s
               WHERE s.turn_id=t.turn_id AND t.branch_id=%s""",
            (self.branch, self.branch),
        )
        first = await self.api.listTurns(**self.scope)
        reverse = await self.api.listTurns(**self.scope, order="newest")
        large = await self.api.listTurns(**self.scope, order="newest", limit=100)
        self.assertGreater(len(large["items"]), 25)
        self.assertLess(len(large["items"]), 100)
        late = await self.add()
        for page, order, size in (
            (first, "oldest", 25),
            (reverse, "newest", 25),
            (large, "newest", 100),
        ):
            seen = []
            for _ in range(5):
                self.assertLessEqual(len(encode(page, MAX_PAGE)), MAX_PAGE)
                self.assertTrue(0 < len(page["items"]) <= size)
                seen.extend(t["turn_id"] for t in page["items"])
                if "next_cursor" not in page:
                    break
                page = await self.api.listTurns(
                    **self.scope, order=order, limit=size, cursor=page["next_cursor"]
                )
            self.assertEqual(seen, ids if order == "oldest" else ids[::-1])
        newest = await self.api.listTurns(**self.scope, order="newest", limit=1)
        self.assertEqual([t["turn_id"] for t in newest["items"]], [late])

    async def test_direction_is_scoped_and_oldest_interoperates(self):
        ids = [await self.add() for _ in range(3)]
        first = await self.api.listTurns(**self.scope, limit=1)
        old = await self.api.listTurns(**self.scope, order="oldest", limit=1)
        new = await self.api.listTurns(**self.scope, order="newest", limit=1)
        listing = self.api.listTurns
        for direction, token in (("oldest", first["next_cursor"]), (None, old["next_cursor"])):
            following = await listing(**self.scope, order=direction, cursor=token)
            self.assertEqual([t["turn_id"] for t in following["items"]], ids[1:])
        token = new["next_cursor"]
        for direction, foreign in (
            ("oldest", token),
            (None, token),
            ("newest", old["next_cursor"]),
            ("newest", "!" + token),
        ):
            await self.rejected(
                listing(**self.scope, order=direction, cursor=foreign), 400, "invalid_cursor"
            )
        branch = await self.api.createBranch(thread_id=self.thread, body={}, idempotency_key=key())
        await self.rejected(
            listing(thread_id=self.thread, branch_id=branch["branch_id"], order="newest", cursor=token),
            400,
            "invalid_cursor",
        )
        other = await self.client("synthetic-other")
        await self.rejected(other.listTurns(**self.scope, order="newest", cursor=token), 404)
        self.admin.execute(
            "UPDATE kestrel.entitlements SET view_dashboard=true WHERE principal_id=%s",
            (self.principal,),
        )
        await self.rejected(listing(**self.scope, order="newest", cursor=token), 400, "invalid_cursor")

    async def test_application_admission_follows_committed_head_during_clock_overlap(self):
        before = await self.add()
        self.admin.execute(
            """UPDATE kestrel.turns SET created_at=clock_timestamp()+interval '3 seconds'
               WHERE turn_id=%s""",
            (before,),
        )
        after = await self.add()
        ordered = await self.api.listTurns(**self.scope)
        self.assertEqual([t["turn_id"] for t in ordered["items"]], [before, after])
        self.assertEqual(
            self.scalar(
                """SELECT extract(epoch FROM (newer.created_at-older.created_at))*1000000
                   FROM kestrel.turns newer,kestrel.turns older
                   WHERE newer.turn_id=%s AND older.turn_id=%s""",
                after,
                before,
            ),
            1,
        )
