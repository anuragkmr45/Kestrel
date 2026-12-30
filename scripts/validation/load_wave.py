"""K36 paired period wave. Private operator data never enters the stage report."""

from dataclasses import replace
from uuid import UUID

from checks.browser_operator import Operator
from checks.identities import TENANT
from checks.positive_delivery import Delivery, Receipt
from scripts.validation.compose_core import require
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_pair import attached, inspect
from scripts.validation.load_browser import uid
from src.kestrel.http.contract import decode, encode


class Wave:
    """Match each lease to a distinct analysis-only owner before any model call."""

    def __init__(self, run, users, grant, identity):
        require(type(users) is int and users in (1, 5, 10, 20), "period wave")
        self.run = run
        self.grant = grant
        self.identity = identity
        self.runtime = grant.check()
        self.allowed = {UUID(f"40000000-0000-4000-8000-{n:012d}"): n for n in range(1, users + 1)}
        self.seen = {}
        self.current = None
        self.owner = None
        self.pairs = []
        self.held = False

    def _match(self, turn, key):
        # UUID conversion precedes the read-only, owner-scoped control query.
        a, b = UUID(turn), UUID(key)
        raw = sql(
            self.run,
            "control",
            f"""
          BEGIN READ ONLY;
          SET LOCAL ROLE k_control_owner;
          SET LOCAL statement_timeout='1000ms';
          SELECT h.owner_id FROM kestrel.turns t JOIN kestrel.threads h USING(tenant_id,thread_id)
          JOIN kestrel.entitlements e ON (e.tenant_id,e.principal_id)=(t.tenant_id,h.owner_id)
          WHERE t.tenant_id='{TENANT}'::uuid AND t.turn_id='{a}'::uuid
            AND t.correlation_id='{b}'::uuid AND t.status='running' AND t.expected_version=1
            AND e.can_analyze AND e.read_result AND NOT e.edit_dashboard AND NOT e.view_dashboard
          LIMIT 2;
          COMMIT;""",
        )
        owner = UUID(raw.decode("ascii"))
        require(owner in self.allowed and owner not in self.seen, "repeated or foreign owner")
        require(all(a != x and b != y for x, y in self.seen.values()), "repeated turn")
        self.seen[owner] = (a, b)
        return owner

    def _settle(self):
        result = self.current.finish()
        require(result.run == self.runtime.run_id and result.matched, "wave settlement")
        self.pairs.append((self.allowed[self.owner], result))
        self.current = self.owner = None

    async def respond(self, message):
        require(not self.held, "withdrawn wave")
        self.held = True
        packet = decode(message, 512)
        require(
            type(packet) is dict
            and encode(packet, 512) == message
            and uid(packet.get("key"))
            and uid(packet.get("turn")),
            "wave frame",
        )
        if self.current is None or UUID(packet["key"]) != self.current.key:
            require(packet["action"] == "authority", "first contact")
            if self.current is not None:
                self._settle()
            owner = self.owner = self._match(packet["turn"], packet["key"])
            self.current = Operator(
                self.grant,
                self.identity,
                lambda turn, key, final: inspect(self.run, turn, key, final, owner=owner),
            )
        value = await self.current.respond(message)
        self.held = False
        return value

    def finish(self, rows):
        require(not self.held and self.current is not None, "incomplete wave")
        self.held = True
        self._settle()
        require(len(rows) == len(self.pairs) == len(self.allowed), "wave count")
        for owner, n in self.allowed.items():
            turn, key = self.seen[owner]
            row = rows[n - 1]
            require(
                row["ordinal"] == n and row["ticket"] == str(turn) and row["correlation"] == str(key),
                "owner receipt",
            )
        return tuple(self.pairs)

    def observed(self):
        """Preserve a failed tail from the private ledger too, including a lone probe."""
        raw = sql(
            self.run,
            "control",
            """
          BEGIN READ ONLY;
          SET LOCAL ROLE k_control_owner;
          SET LOCAL statement_timeout='1500ms';
          SELECT coalesce(json_agg(item),'[]') FROM (
            SELECT json_build_array(h.owner_id,t.turn_id,t.correlation_id,
                 a.transport,a.call_kind,a.status,a.runtime_id,a.attempt_id,
                 a.correlation_id=t.correlation_id AND a.lease_attempt=t.attempt
                 AND t.attempt=1 AND a.call_attempt=1 AND t.expected_version=1) AS item
            FROM kestrel.inference_attempts a JOIN kestrel.turns t USING(tenant_id,turn_id)
            JOIN kestrel.threads h USING(tenant_id,thread_id)
            ORDER BY a.transport LIMIT 41
          ) attempts;
          COMMIT;""",
        )
        items = decode(raw, 16384)
        require(type(items) is list and len(items) <= 2 * len(self.seen), "attempt coverage")
        by_owner = {owner: [] for owner in self.seen}
        for owner_id, turn, key, n, action, status, runtime, attempt, scoped in items:
            owner = UUID(owner_id)
            require(
                scoped is True
                and self.seen.get(owner) == (UUID(turn), UUID(key))
                and UUID(runtime) == self.runtime.run_id,
                "attempt binding",
            )
            by_owner[owner].append(
                Receipt(1, n, action, status, UUID(key), UUID(runtime), UUID(attempt))
            )
        result = []
        for owner, rows in by_owner.items():
            if result:
                require(
                    len(result[-1][1]) == 2 and result[-1][1][1].status == "answered",
                    "attempt after hold",
                )
            for i, r in enumerate(rows, 1):
                require(r.transport == i, "gap")
                r.private(positions=1)
            result.append((self.allowed[owner], tuple(rows)))
        return result


class Series:
    """Single-use grants only. Reserve each owner wave before the first browser submission."""

    def __init__(self, ready):
        self.ready = ready
        self.grant = self.identity = None
        self.stages = []
        self.projects = []
        self.history = []
        self.pairs = []
        self.ids = set()
        self.busy = False

    def prepare(self, trial, users):
        stages = (1, 5, 10, 20)
        require(
            not self.busy
            and len(self.stages) < len(stages)
            and users == stages[len(self.stages)]
            and users not in self.stages,
            "load sequence",
        )
        self.busy = True
        require(trial.name not in self.projects, "distinct disposable projects")
        self.projects.append(trial.name)
        if not self.stages:
            self.grant, self.identity = self.ready()
            self.runtime = self.grant.check()
            self.ids.add(self.runtime.run_id)
        require(self.grant.check() == self.runtime, "single loaded runtime")
        self.stages.append(users)
        wave = Wave(trial.compose, users, self.grant, self.identity)
        used = False

        async def period(project, submit):
            nonlocal used
            require(project is trial and self.busy and not used, "wave reservation")
            used = True
            try:
                observed = await attached(trial, wave, submit, limit=110)
                pairs = wave.finish(observed[0])
            finally:
                attempts = wave.observed()
                self.history.extend((users, n, rows) for n, rows in attempts)
            require(
                [(n, result.receipts) for n, result in pairs] == attempts, "independent wave evidence"
            )
            for pos, pair in pairs:
                probe, reply = pair.receipts
                ids = {probe.attempt, reply.attempt, reply.correlation}
                require(len(ids) == 3 and not ids.intersection(self.ids), "unique service pair")
                self.ids.update(ids)
                self.pairs.append((users, pos, pair))
            require(
                self.grant.check() == self.runtime and len(self.pairs) == sum(self.stages),
                "stage completion",
            )
            self.busy = False
            return observed

        return period

    def delivery(self, *, finished):
        receipts = []
        require(type(finished) is bool and self.grant is not None, "series status")
        for i, (users, owner, rows) in enumerate(self.history, 1):
            require(1 <= owner <= users and len(rows) <= 2, "cohort")
            require(i <= sum(self.stages), "position")
            for row in rows:
                receipts.append(replace(row, position=i))
        if finished:
            require(
                not self.busy and self.stages == [1, 5, 10, 20] and len(self.pairs) == 36, "full series"
            )
        result = CapacityDelivery(self.runtime.run_id, tuple(receipts), finished)
        result.packet()
        return result


class CapacityDelivery(Delivery):
    __slots__ = ()
    positions = 36
    packet_limit = 16384

    def compare(self, wire: bytes):
        if self.matched:
            return super().compare(wire)
        # Only a complete, independently matched stage boundary can close
        # early. A prefix never qualifies as full comparison evidence.
        require(len(self.receipts) in (2, 12, 32), "no settled stage boundary")
        self._compare(wire, len(self.receipts) // 2)
