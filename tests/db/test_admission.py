"""Durable admission under real races and retries using the generated client."""

import asyncio
import json
from unittest.mock import patch

from src.kestrel.http.transport import APIError
from tests.db.support import DatabaseCase, key


class Admission(DatabaseCase):
    async def test_command_race_and_terminal_receipts(self):
        args = self.command(text="शुद्ध आय in 2025")
        one, two = await asyncio.gather(self.api.createTurn(**args), self.api.createTurn(**args))
        self.assertEqual(one, two)
        turn = one["turn_id"]
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.turns WHERE branch_id=%s", self.branch), 1
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.turn_events WHERE turn_id=%s", turn), 1
        )
        row = self.admin.execute(
            """SELECT t.correlation_id::text,a.trace_ref,i.retain_until FROM kestrel.turns t
            JOIN kestrel.audit a USING(tenant_id,turn_id)
            JOIN kestrel.idempotency i ON i.receipt->>'turn_id'=t.turn_id::text WHERE t.turn_id=%s""",
            (turn,),
        ).fetchone()
        self.assertEqual(row, (row[0], row[0], None))
        self.assertIn(row[0], {json.loads(line)["correlation_id"] for line in self.spans})
        self.assertNotIn(args["body"]["text"], "".join(self.spans))
        self.assertTrue(
            all(
                set(json.loads(s)) == {"correlation_id", "stage", "outcome", "duration_ms"}
                for s in self.spans
            )
        )
        await self.rejected(
            self.api.createTurn(**(args | {"body": args["body"] | {"text": "other"}})),
            409,
            "idempotency_conflict",
        )
        await self.rejected(self.api.createTurn(**self.command()), 409, "branch_busy")
        await self.rejected(
            self.api.createBranch(
                thread_id=self.thread, idempotency_key=key(), body={"from_turn_id": turn}
            ),
            409,
            "not_committed",
        )
        feedback = dict(
            turn_id=turn, idempotency_key=key(), body={"category": "wrong_filter", "comment": "Check"}
        )
        await self.rejected(self.api.submitFeedback(**feedback), 409, "not_terminal")
        cancel = dict(turn_id=turn, idempotency_key=key())
        self.assertEqual(await self.api.cancelTurn(**cancel), one)
        self.assertEqual(await self.api.cancelTurn(**cancel), one)
        await self.rejected(self.cancel(one), 409, "already_terminal")
        self.assertEqual(await self.api.createTurn(**args), one)
        self.assertEqual(
            await self.api.submitFeedback(**feedback), await self.api.submitFeedback(**feedback)
        )
        self.assertEqual(self.scalar("SELECT count(*) FROM kestrel.feedback WHERE turn_id=%s", turn), 1)
        self.assertEqual(
            self.scalar(
                """SELECT count(*) FROM kestrel.idempotency WHERE receipt->>'turn_id'=%s
            AND retain_until>now()+interval '167 hours'""",
                turn,
            ),
            3,
        )
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 0
        )

    async def test_failed_command_rolls_back(self):
        wrong = self.command(version=1)
        error = await self.rejected(self.api.createTurn(**wrong), 409, "version_conflict")
        self.assertEqual(error.problem["current_version"], 0)
        with patch("src.kestrel.control.commands.audit", side_effect=RuntimeError("private")):
            await self.rejected(self.api.createTurn(**self.command()), 503)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.turns WHERE thread_id=%s", self.thread), 0
        )
        self.assertEqual(
            self.scalar(
                """SELECT count(*) FROM kestrel.idempotency WHERE principal_id=%s
            AND action='createTurn'""",
                self.principal,
            ),
            0,
        )
        await self.rejected(self.api.createTurn(**self.command(referenced_result_id=key())), 404)
        await self.rejected(self.api.createTurn(**self.command(dashboard_id=key())), 404)
        ticket = await self.api.createTurn(**self.command())
        await self.cancel(ticket)

    async def test_two_writers_different_keys(self):
        requests = [self.command(text=str(n)) for n in range(2)]
        got = await asyncio.gather(*(self.api.createTurn(**a) for a in requests), return_exceptions=True)
        self.assertEqual(len([r for r in got if isinstance(r, dict)]), 1, got)
        self.assertEqual([r.problem["code"] for r in got if isinstance(r, APIError)], ["branch_busy"])
        [winner] = [r for r in got if isinstance(r, dict)]
        self.assertEqual(
            (await self.api.listBranches(thread_id=self.thread))["items"][0]["active_turn_id"],
            winner["turn_id"],
        )
        await self.cancel(winner)

    async def test_private_handles_and_withdrawal(self):
        args = self.command()
        ticket = await self.api.createTurn(**args)
        for identity in ("synthetic-regional", "synthetic-other"):
            peer = await self.client(identity)
            await self.rejected(peer.getThread(thread_id=self.thread), 404)
            await self.rejected(peer.createTurn(**args), 404)
            await self.rejected(peer.cancelTurn(turn_id=ticket["turn_id"], idempotency_key=key()), 404)
        await self.cancel(ticket)
        self.admin.execute(
            "UPDATE kestrel.entitlements SET scope_ref='withdrawn:v2' WHERE principal_id=%s",
            (self.principal,),
        )
        await self.rejected(self.api.createTurn(**args), 404)

    async def test_keysets_scoped_and_pinned(self):
        args = dict(idempotency_key=key(), body={"title": "Second"})
        second = await self.api.createThread(**args)
        self.assertEqual(second, await self.api.createThread(**args))
        await self.rejected(self.api.createThread(**(args | {"body": {"title": "Different"}})), 409)
        self.assertEqual(second, await self.api.getThread(thread_id=second["thread_id"]))
        first = await self.api.listThreads(limit=1)
        self.assertEqual(first["items"], [second])
        token = first["next_cursor"]
        await self.new_thread("Late")
        self.assertEqual(await self.api.listThreads(limit=1, cursor=token), {"items": [self.topic]})
        await self.rejected(self.api.listThreads(cursor="x" + token), 400)
        await self.rejected(self.api.listBranches(thread_id=self.thread, cursor=token), 400)
        peer = await self.client("synthetic-other")
        await self.rejected(peer.listThreads(cursor=token), 400)
        branchargs = dict(thread_id=self.thread, body={}, idempotency_key=key())
        child = await self.api.createBranch(**branchargs)
        self.assertEqual(child, await self.api.createBranch(**branchargs))
        await self.rejected(
            self.api.createBranch(**(branchargs | {"thread_id": second["thread_id"]})), 409
        )
        start = await self.api.listBranches(thread_id=self.thread, limit=1)
        self.assertEqual(start["items"][0]["branch_id"], self.branch)
        next_page = await self.api.listBranches(thread_id=self.thread, cursor=start["next_cursor"])
        self.assertEqual(next_page, {"items": [child]})
        self.admin.execute(
            "UPDATE kestrel.entitlements SET view_dashboard=true WHERE principal_id=%s",
            (self.principal,),
        )
        await self.rejected(self.api.listThreads(cursor=token), 400)

    async def test_global_pending_bound_and_retry(self):
        # Independent branches share a database-wide cap across different HTTP clients.
        keys = [self.branch]
        for _ in range(20):
            keys.append(
                (await self.api.createBranch(thread_id=self.thread, idempotency_key=key(), body={}))[
                    "branch_id"
                ]
            )
        tickets = []
        try:
            for branch in keys[:20]:
                tickets.append(await self.api.createTurn(**self.command(branch=branch)))
            excess = self.command(branch=keys[-1])
            full = await self.rejected(self.api.createTurn(**excess), 429, "admission_limited")
            self.assertEqual(full.retry_after, "2")
            await self.cancel(tickets.pop())
            tickets.append(await self.api.createTurn(**excess))
        finally:
            for t in tickets:
                await self.cancel(t)

    async def test_lost_response_after_commit(self):
        import httpx

        from src.kestrel.http.generated.client import KestrelClient

        class LoseFirst(httpx.ASGITransport):
            async def handle_async_request(self, request):
                result = await super().handle_async_request(request)
                if result.status_code == 202:
                    await result.aclose()
                    raise httpx.ReadError("simulated loss")
                return result

        args = self.command()
        async with KestrelClient(
            "http://localhost", lambda: self.token, transport=LoseFirst(app=self.app)
        ) as api:
            with self.assertRaises(httpx.ReadError):
                await api.createTurn(**args)
        prev = self.scalar("SELECT turn_id FROM kestrel.turns WHERE thread_id=%s", self.thread)
        ticket = await self.api.createTurn(**args)
        self.assertEqual(ticket["turn_id"], str(prev))
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.turns WHERE thread_id=%s", self.thread), 1
        )
        await self.cancel(ticket)
