"""Server-owned prompts. Carry a reply only to its original branch and version."""

import re
from uuid import uuid4

from psycopg.types.json import Jsonb

from ..http.contract import encode
from .leases import LIMITS, Stopped, append

QUESTIONS = {
    "exclusions": "Several products are excluded. To remove every exclusion, reply “Remove all my product exclusions.” Otherwise cancel this change.",
    "metric": "Use net revenue after discounts and eligible refunds, in INR?",
    "cohort": "Use the fixed India top five from 2025, or rank again in 2024?",
    "market": "Use the saved products or request a new ranking for the other market?",
    "expired_reference": "The saved group is unavailable. Start a new analysis?",
}
SALES = {"show india sales in 2025", "india sales in 2025", "sales in india in 2025"}
NET = {"net revenue", "yes", "use net revenue", "yes, net revenue"}


def words(text):
    return " ".join(text.casefold().split()).rstrip(".?")


def statement(text):
    """Only the supported, standalone English imperative can authorize edits."""
    if not re.fullmatch(r"[A-Za-z0-9]+(?: [A-Za-z0-9]+)*\.?", text):
        return ""
    return text.removesuffix(".").lower()


def answer(c, row):
    last = c.execute(
        """SELECT proposal,reply FROM clarifications WHERE turn_id=%s
       AND tenant_id=%s AND answered_at IS NOT NULL ORDER BY created_at DESC,clarification_id DESC LIMIT 1""",
        (row["turn_id"], row["tenant_id"]),
    ).fetchone()
    if not last:
        return None
    proposal, text = last
    if (
        proposal.get("reason") not in QUESTIONS
        or proposal.get("branch_id") != str(row["branch_id"])
        or proposal.get("version") != row["expected_version"]
    ):
        raise ValueError("stale_question")
    reason = proposal["reason"]
    return reason, statement(text) if reason == "exclusions" else words(text)


def pause(jobs, lease, reason):
    if reason not in QUESTIONS:
        raise ValueError("unsupported_question")
    with jobs.locked(lease) as (c, row):
        count = c.execute(
            """SELECT count(*) FROM (SELECT 1 FROM clarifications
             WHERE turn_id=%s AND tenant_id=%s LIMIT 3) q""",
            (lease.turn_id, lease.actor.tenant_id),
        ).fetchone()[0]
        if c.execute("SELECT 1 FROM operations WHERE turn_id=%s LIMIT 1", (lease.turn_id,)).fetchone():
            raise Stopped("effect_already_started")
        old = row["checkpoint"]
        visits = old.get("visits", 0)
        attempts = old.get("attempts", {})
        if count != attempts.get("clarifications", 0):
            raise Stopped("question_mismatch")
        if count < LIMITS["clarifications_per_turn"] and visits < LIMITS["graph_node_visits"]:
            proposal = dict(
                reason=reason, branch_id=str(row["branch_id"]), version=row["expected_version"]
            )
            checkpoint = old | dict(
                schema_version=1,
                next_node="clarify",
                visits=visits + 1,
                source_branch_version=row["expected_version"],
                release_id=str(row["release_id"]),
                scope_ref=lease.actor.scope_ref,
                attempts=attempts | dict(clarifications=count + 1),
            )
            encode(checkpoint, LIMITS["checkpoint_bytes_exclusive"] - 1)
            c.execute(
                """INSERT INTO clarifications(tenant_id,clarification_id,turn_id,question,proposal,expires_at)
               VALUES (%s,%s,%s,%s,%s,clock_timestamp()+%s*interval '1 second')""",
                (
                    lease.actor.tenant_id,
                    uuid4(),
                    lease.turn_id,
                    QUESTIONS[reason],
                    Jsonb(proposal),
                    LIMITS["clarification_ttl_seconds"],
                ),
            )
            c.execute(
                """UPDATE turns SET status='needs_input',stage='clarify',lease_token=NULL,lease_until=NULL,
                checkpoint=%s WHERE turn_id=%s""",
                (Jsonb(checkpoint), lease.turn_id),
            )
            append(c, lease)
            return "needs_input"
    jobs.stop(lease, code="budget_exhausted")
    return "failed"
