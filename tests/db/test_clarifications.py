"""The same turn owns its question, admission, lease, active budget and single effect."""

import asyncio
from uuid import UUID

from src.kestrel.control.questions import sweep
from src.kestrel.http.transport import APIError
from src.kestrel.worker.leases import Fenced
from tests.db.support import key
from tests.db.test_pilot import PilotCase

SALES = "Show India sales in 2025."


def reply(turn, text="Net revenue."):
    return dict(
        turn_id=turn["turn_id"],
        idempotency_key=key(),
        body=dict(clarification_id=turn["clarification"]["clarification_id"], text=text),
    )


class Clarifications(PilotCase):
    async def test_reply_replay_after_disconnect_preserves_compute(self):
        ticket = await self.api.createTurn(**self.command(SALES))
        turn = ticket["turn_id"]
        lease = self.worker.jobs.claim()
        self.admin.execute(
            """UPDATE kestrel.turns SET deadline_at=clock_timestamp()+interval '40s'
              WHERE turn_id=%s""",
            (turn,),
        )
        self.assertEqual(self.worker.process(lease), "needs_input")
        with self.assertRaises(Fenced):
            self.worker.jobs.renew(lease)
        self.assertIsNone(await self.worker.once())
        wait = await self.api.getTurn(turn_id=turn)
        self.assertEqual(wait["stage"], "clarify")
        self.assertIn("net revenue", wait["clarification"]["question"])
        paused, remaining = self.admin.execute(
            """SELECT deadline_at,(checkpoint->>'remaining_ms')::int
                FROM kestrel.turns WHERE turn_id=%s""",
            (turn,),
        ).fetchone()
        self.assertIsNone(paused)
        self.assertTrue(37500 < remaining <= 40000, remaining)
        self.admin.execute(
            """UPDATE kestrel.clarifications SET created_at=created_at-interval '90s',
                    expires_at=expires_at-interval '90s' WHERE turn_id=%s""",
            (turn,),
        )
        args = reply(wait)
        responses = await asyncio.gather(self.api.clarifyTurn(**args), self.api.clarifyTurn(**args))
        self.assertEqual(responses, [ticket, ticket])
        await self.rejected(self.api.clarifyTurn(**reply(wait)), 409, "stale_clarification")
        await self.rejected(
            self.api.clarifyTurn(**dict(args, body=dict(args["body"], text="Different"))),
            409,
            "idempotency_conflict",
        )
        queued = await self.api.getTurn(turn_id=turn)
        self.assertEqual(queued["status"], "queued")
        self.assertEqual(queued["last_event_id"], wait["last_event_id"] + 1)
        new = self.worker.jobs.claim()
        self.assertEqual(new.turn_id, UUID(turn))
        now = self.scalar("SELECT clock_timestamp()")
        self.assertLess(abs((new.deadline - now).total_seconds() * 1000 - remaining), 1000)
        self.assertEqual(self.worker.process(new), "succeeded")
        self.assertEqual(await self.api.clarifyTurn(**args), ticket)
        done = await self.api.getTurn(turn_id=turn)
        self.assertIn("400.00", done["answer"])
        self.assertEqual(done["clarification_history"][0]["text"], "Net revenue.")
        self.assertEqual(done["committed_version"], 1)
        self.assertNotIn("clarification", done)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", turn), 1
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.audit WHERE action='clarifyTurn' AND turn_id=%s", turn
            ),
            1,
        )

    async def test_switch_branch_and_race_different_replies(self):
        first = await self.ask()
        other = await self.api.createBranch(
            thread_id=self.thread, idempotency_key=key(), body={"from_turn_id": first["turn_id"]}
        )
        root = await self.ask(SALES, version=1)
        branch = await self.ask(SALES, branch=other["branch_id"])
        args = reply(branch)
        await self.rejected(
            self.api.clarifyTurn(**dict(args, turn_id=root["turn_id"])), 409, "stale_clarification"
        )
        outsider = await self.client("synthetic-regional")
        await self.rejected(outsider.clarifyTurn(**args), 404)
        results = await asyncio.gather(
            self.api.clarifyTurn(**args),
            self.api.clarifyTurn(**reply(branch, "Yes.")),
            return_exceptions=True,
        )
        self.assertEqual(len([r for r in results if isinstance(r, dict)]), 1)
        self.assertEqual(
            [(e.status, e.problem["code"]) for e in results if isinstance(e, APIError)],
            [(409, "stale_clarification")],
        )
        self.assertEqual(await self.worker.once(), "succeeded")
        self.assertEqual((await self.api.getTurn(turn_id=root["turn_id"]))["status"], "needs_input")
        await self.cancel(root)
        await self.rejected(self.api.clarifyTurn(**reply(root)), 409, "stale_clarification")
        self.assertEqual((await self.api.getTurn(turn_id=branch["turn_id"]))["committed_version"], 1)

    def age(self, turn):
        self.admin.execute(
            """UPDATE kestrel.clarifications SET created_at=now()-interval '8 minutes',
                expires_at=now()-interval '3 minutes' WHERE turn_id=%s""",
            (turn["turn_id"],),
        )

    async def test_expired_reply_rolls_back_and_releases_branch(self):
        question = await self.ask(SALES)
        self.age(question)
        args = reply(question)
        await self.rejected(self.api.clarifyTurn(**args), 410, "question_expired")
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.idempotency WHERE request_key=%s", args["idempotency_key"]
            ),
            0,
        )
        self.assertEqual(sweep(self.pool, self.worker.jobs.owners), 1)
        self.assertEqual(sweep(self.pool, self.worker.jobs.owners), 0)
        stale = await self.api.getTurn(turn_id=question["turn_id"])
        self.assertEqual(stale["status"], "expired")
        self.assertEqual(stale["problem"]["code"], "question_expired")
        self.assertNotIn("clarification", stale)
        await self.rejected(self.api.clarifyTurn(**args), 410, "question_expired")
        self.assertEqual((await self.ask())["committed_version"], 1)

    async def test_on_read_expiry_and_question_cap(self):
        first = await self.ask(SALES)
        self.age(first)
        self.assertEqual((await self.api.getTurn(turn_id=first["turn_id"]))["status"], "expired")
        waiting = await self.ask(SALES)
        await self.api.clarifyTurn(**reply(waiting, "Use an unsupported measure."))
        self.assertEqual(await self.worker.once(), "needs_input")
        second = await self.api.getTurn(turn_id=waiting["turn_id"])
        self.assertNotEqual(
            waiting["clarification"]["clarification_id"], second["clarification"]["clarification_id"]
        )
        await self.rejected(self.api.clarifyTurn(**reply(waiting)), 409, "stale_clarification")
        await self.api.clarifyTurn(**reply(second, "Another unsupported measure."))
        self.assertEqual(await self.worker.once(), "failed")
        final = await self.api.getTurn(turn_id=waiting["turn_id"])
        self.assertEqual(final["problem"]["code"], "budget_exhausted")
        self.assertEqual(len(final["clarification_history"]), 2)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", waiting["turn_id"]),
            0,
        )
