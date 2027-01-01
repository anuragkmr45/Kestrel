"""Cited, revocable topic summaries. No transcript scan or generated state fields."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import psycopg

from ..control.access import VISIBLE
from ..domain.identity import Principal
from ..domain.proposal import PROFILE, Cue, History
from ..http.contract import decode, encode
from ..store import scoped
from .leases import Lease, Leases
from .state import head

RECENT = 3
BATCH = 8
SUMMARY_VERSION = 1
OMISSIONS = ("raw_text", "values", "older_context")


@dataclass(frozen=True, slots=True)
class Window:
    ids: tuple[UUID, ...]
    cues: tuple[Cue, ...]
    receipts: frozenset[UUID]

    def body(self):
        return [dict(source=cue.version, topic=cue.topic) for cue in self.cues]


@dataclass(frozen=True, slots=True)
class Ticket:
    actor: Principal
    branch: UUID
    head: UUID
    version: int
    catalogue: UUID
    window: Window
    deadline: datetime


def window(c, actor, branch, end, width):
    # Read a fixed index interval of accepted turns. Never load raw history, a
    # warehouse value, unverified answers or another branch's source material.
    start = max(0, end - width)
    if end <= 0:
        return Window((), (), frozenset())
    if width not in {RECENT, BATCH}:
        raise ValueError("history_limit")
    rows = c.execute(
        f"""SELECT t.turn_id,t.expected_version+1,
            CASE WHEN s.state#>>'{{analysis,population}}'='rank' THEN 'ranked'
                 WHEN s.state#>>'{{analysis,population}}'='fixed' THEN 'retained'
                 WHEN s.state#>'{{analysis,comparison_period}}' IS NOT NULL THEN 'monthly'
                 ELSE 'annual' END,
            s.result_id,s.cohort_result_id,t.referenced_result_id,
            (t.checkpoint->>'verified_result_id')::uuid
        FROM turns t JOIN analysis_states s USING(tenant_id,thread_id,turn_id)
        WHERE t.tenant_id=%s AND t.branch_id=%s AND t.status='succeeded'
          AND t.expected_version>=%s AND t.expected_version<%s AND s.result_id IS NOT NULL
          AND {VISIBLE}
        ORDER BY t.expected_version DESC LIMIT %s""",
        (actor.tenant_id, branch, start, end, width),
    ).fetchall()
    if len(rows) != end - start:
        raise PermissionError("incomplete_citations")
    return Window(
        tuple(row[0] for row in rows),
        tuple(Cue(row[1], row[2]) for row in rows),
        frozenset(ref for row in rows for ref in row[3:] if ref),
    )


def branch_head(c, actor, branch, *, lock=False):
    statement = """SELECT b.version, b.head_state_id, r.catalogue_id, clock_timestamp()
        FROM branches b JOIN threads h USING(tenant_id,thread_id)
        JOIN catalogue_releases r USING(tenant_id)
        WHERE b.tenant_id=%s AND b.branch_id=%s AND h.archived_at IS NULL
          AND r.domain='sales' AND r.status='active'
          AND (SELECT count(*) FROM catalogue_items i
               WHERE (i.tenant_id,i.catalogue_id)=(r.tenant_id,r.catalogue_id)
                 AND (i.kind,i.item_key,i.revision) IN
                     (('metric','net_revenue',5),('dataset','certified.daily_sales',1),
                      ('column','product_id',1),('column','business_day',1)))=4"""
    row = c.execute(
        statement + (" FOR UPDATE OF b" if lock else ""), (actor.tenant_id, branch)
    ).fetchone()
    if not row:
        raise PermissionError("unavailable_history")
    return row


def latest(c, actor, branch, catalogue, version):
    return c.execute(
        """SELECT summary_id,branch_version,source_turn_ids,body FROM summaries
        WHERE tenant_id=%s AND branch_id=%s AND policy_revision=%s AND catalogue_id=%s
          AND branch_version<=%s AND schema_version=%s AND expires_at>clock_timestamp()
        ORDER BY branch_version DESC LIMIT 1""",
        (actor.tenant_id, branch, actor.policy_revision, catalogue, version, SUMMARY_VERSION),
    ).fetchone()


def _require_current(c, ticket: Ticket):
    # A SELECT list can be evaluated before its FOR UPDATE wait. Always take
    # a new database-time sample once the potentially blocking step finishes.
    if not c.execute("SELECT clock_timestamp()<%s", (ticket.deadline,)).fetchone()[0]:
        raise PermissionError("stale_summary")


class Summaries:
    """The worker schedules these only between interactive jobs. Writes are append-only."""

    def __init__(self, jobs: Leases, warehouse, *, ttl_seconds=86400):
        if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 604800:
            raise ValueError("invalid_summary_ttl")
        self.jobs = jobs
        self.warehouse = warehouse
        self.ttl = ttl_seconds

    def _authorize(self, actor, refs):
        if self.warehouse.visible(actor, set(refs)) != refs:
            raise PermissionError("revoked_history")

    def schedule(self, actor: Principal, branch: UUID, *, rendered_units=0) -> Ticket | None:
        if type(rendered_units) is not int or rendered_units < 0:
            raise ValueError("invalid_token_count")
        with scoped(self.jobs.pool, actor, "createTurn") as c:
            if not c.execute("SELECT interactive_idle()").fetchone()[0]:
                return None
            version, state, catalogue, now = branch_head(c, actor, branch)
            if version <= RECENT:
                return None
            last = latest(c, actor, branch, catalogue, version)
            gap = version - (last[1] if last else 0)
            if not gap or (gap < BATCH and rendered_units * 5 < 4 * PROFILE["input_cap"]):
                return None
            sources = window(c, actor, branch, version - RECENT, BATCH)
        self._authorize(actor, sources.receipts)
        return Ticket(actor, branch, state, version, catalogue, sources, now + timedelta(seconds=300))

    def save(self, actor: Principal, ticket: Ticket, *, proposed: bytes | None = None) -> UUID:
        if ticket.actor != actor:
            raise PermissionError("foreign_summary")
        # A generated narrative cannot add a fact. Reject changed topics,
        # inserted text, stale source labels or extra fields before persistence.
        trusted = ticket.window.body()
        if proposed is not None:
            if type(proposed) is not bytes or encode(decode(proposed, 2048)) != encode(trusted):
                raise ValueError("unsupported_summary")
        # A delayed callback must rebind before even a warehouse visibility check.
        with scoped(self.jobs.pool, actor, "createTurn") as c:
            _require_current(c, ticket)
        self._authorize(actor, ticket.window.receipts)
        with scoped(self.jobs.pool, actor, "createTurn") as c:
            version, state, catalogue, _ = branch_head(c, actor, ticket.branch, lock=True)
            _require_current(c, ticket)
            if (version, state, catalogue) != (
                ticket.version,
                ticket.head,
                ticket.catalogue,
            ):
                raise PermissionError("stale_summary")
            sources = window(c, actor, ticket.branch, version - RECENT, BATCH)
            if sources != ticket.window:
                raise PermissionError("invalid_citations")
            last = latest(c, actor, ticket.branch, catalogue, version)
            if last and last[1] == version:
                if last[2] != list(sources.ids) or decode(last[3].encode(), 2048) != trusted:
                    raise PermissionError("summary_conflict")
                _require_current(c, ticket)
                return last[0]
            key = uuid4()
            _require_current(c, ticket)
            try:
                c.execute(
                    """INSERT INTO summaries (
                        tenant_id,summary_id,branch_id,through_turn_id,source_turn_ids,body,omissions,
                        schema_version,branch_version,scope_ref,policy_revision,catalogue_id,expires_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                            transaction_timestamp()+%s*interval '1 second')""",
                    (
                        actor.tenant_id,
                        key,
                        ticket.branch,
                        sources.ids[0],
                        list(sources.ids),
                        encode(trusted, 2048).decode(),
                        list(OMISSIONS),
                        SUMMARY_VERSION,
                        version,
                        actor.scope_ref,
                        actor.policy_revision,
                        catalogue,
                        self.ttl,
                    ),
                )
            except psycopg.Error as exc:
                if exc.sqlstate in {"K0005", "23505"}:
                    raise PermissionError("stale_summary") from None
                raise
            # Still inside the transaction. Late inserts must roll back.
            _require_current(c, ticket)
            return key

    def compact(self, actor, branch, *, rendered_units=0, generate=None):
        ticket = self.schedule(actor, branch, rendered_units=rendered_units)
        if not ticket:
            return None
        if generate is not None:
            # The optional offline fixture receives only the allowed source
            # ordinals and topics. A malformed reconstruction is never stored.
            candidate = generate(encode(ticket.window.body()))
            try:
                return self.save(actor, ticket, proposed=candidate)
            except ValueError:
                pass
        return self.save(actor, ticket)

    def recall(self, lease: Lease) -> History:
        """Unusable optional history falls back to the separately checked state."""
        actor = lease.actor
        try:
            with self.jobs.locked(lease) as (c, row):
                base = head(c, row)
                if not base.version or not row["catalogue_id"]:
                    return History()
                version, _, catalogue, _ = branch_head(c, actor, base.branch)
                if catalogue != row["catalogue_id"] or version != base.version:
                    return History()
                recent = window(c, actor, base.branch, version, RECENT)
                last = latest(c, actor, base.branch, catalogue, version)
                earlier = Window((), (), frozenset())
                if last:
                    _, saved, ids, body = last
                    earlier = window(c, actor, base.branch, saved - RECENT, BATCH)
                    if list(earlier.ids) != ids or decode(body.encode(), 2048) != earlier.body():
                        return History()
            self._authorize(actor, recent.receipts | earlier.receipts)
            return History(recent.cues, earlier.cues)
        except (PermissionError, ValueError):
            return History()
