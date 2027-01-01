"""MAC-K25-006. Private ordered attempt comparison for one frozen family.

Never send the returned bytes anywhere except the authorized operator pipe.
An application observation, even ten exact answers, cannot qualify a run.
"""

from dataclasses import dataclass
from hashlib import sha256
from threading import Lock
from uuid import UUID

from checks.identities import INDIA, TENANT
from checks.one_turn import SingleTurn
from checks.ordered import TrialGrant, require
from checks.paired_application import Admission
from checks.positive_meter import Preflight
from src.kestrel.adapters.inference.analysis import AnalysisClient
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.http.contract import encode
from src.kestrel.worker.model import ModelRoute, Reservation


class _Channel(SingleTurn):
    def _received(self, raw):
        return raw

    async def _call(self, budget, body, cutoff, parse):
        try:
            return await super()._call(budget, body, cutoff, parse)
        except Unavailable as exc:
            # The ordinary graph can repair an invalid answer. The fixed
            # evaluation must stop after recording this first failed attempt.
            if str(exc) == "invalid_completion":
                raise Unavailable("qualification_held") from None
            raise


class Position:
    """Reserve one generation through the worker's own scoped database role."""

    def __init__(self, jobs, lease, position: int, inputs: Preflight, grant: TrialGrant, identity):
        require(
            type(inputs) is Preflight
            and lease.attempt == 1
            and lease.phase == "running"
            and (lease.actor.tenant_id, lease.actor.principal_id) == (TENANT, INDIA)
        )
        self.channel = channel = _Channel(
            grant, identity, lease.correlation, request_digest=inputs.request_digest(position)
        )
        meter = inputs.meter(position)
        self.reserved = None
        used = Lock()

        def reserve(r):
            require(used.acquire(blocking=False) and channel.phase == "pending")
            runtime = grant.check()
            require(
                type(r) is Reservation
                and r
                == Reservation(r.challenge, lease.correlation, runtime.run_id, 2, runtime.model_revision)
            )
            with jobs.locked(lease) as (c, row):
                require(
                    row["expected_version"] == position
                    and row["checkpoint"].get("proposal_ref") == str(r.challenge)
                )
                observed = c.execute(
                    """SELECT attempt_id,runtime_id,correlation_id,transport,call_kind,status,
                              lease_attempt,call_attempt FROM inference_attempts
                       WHERE (tenant_id,turn_id)=(%s,%s) ORDER BY transport LIMIT 3""",
                    (TENANT, lease.turn_id),
                ).fetchall()
            require(
                len(observed) == 2
                and observed[0][1:] == (r.run_id, r.correlation, 1, "health", "probe", 1, 1)
                and observed[1] == (r.challenge, r.run_id, r.correlation, 2, "analysis", "issued", 1, 1)
                and len({observed[0][0], r.challenge, r.run_id, r.correlation, lease.turn_id}) == 5
            )
            self.reserved = r.challenge
            return True

        self.route = ModelRoute(lambda: AnalysisClient(channel, grant.check, meter), reserve)

    def delivered(self, observed):
        c = self.channel
        require(
            c.phase == "complete"
            and c.returned
            and not c.unsettled
            and c.observed(("resolve", "ok"), ("execute", "ok"))
            and len(observed) == 2
            and observed[1].attempt == self.reserved
            and [r.label for r in observed] == ["health/probe", "analysis/answered"]
        )


@dataclass(frozen=True, slots=True, repr=False)
class Receipt:
    position: int
    transport: int
    call_kind: str
    status: str
    correlation: UUID
    runtime: UUID
    attempt: UUID

    @property
    def label(self):
        return f"{self.call_kind}/{self.status}"

    def private(self, *, positions=10):
        require(
            type(self.position) is int
            and type(positions) is int
            and positions in (1, 10, 36)
            and 1 <= self.position <= positions
            and type(self.transport) is int
            and type(self.call_kind) is str
            and type(self.status) is str
            and all(
                type(k) is UUID and k.version == 4
                for k in (self.correlation, self.runtime, self.attempt)
            )
            and len({self.correlation, self.runtime, self.attempt}) == 3
            and (
                (self.transport == 1 and self.label == "health/probe")
                or (
                    self.transport == 2
                    and self.call_kind == "analysis"
                    and self.status
                    in ("issued", "unknown", "not_sent", "rejected", "invalid", "answered")
                )
            )
        )
        return {
            "position": self.position,
            "transport": self.transport,
            "call_kind": self.call_kind,
            "status": self.status,
            "key": str(self.correlation),
            "runtime_id": str(self.runtime),
        }


def attempts(owner, ticket: Admission, position: int, run: UUID | None) -> list[Receipt]:
    """Observe every admission, even when the worker did not return an answer."""
    rows = owner.execute(
        """SELECT a.transport,a.call_kind,a.status,a.correlation_id,a.runtime_id,a.attempt_id,
                  a.lease_attempt=t.attempt AND a.call_attempt=1
           FROM kestrel.turns t JOIN kestrel.threads h USING (tenant_id,thread_id)
           LEFT JOIN kestrel.inference_attempts a ON (a.tenant_id,a.turn_id)=(t.tenant_id,t.turn_id)
           WHERE current_user='k_control_owner'
             AND (t.tenant_id,h.owner_id,t.turn_id,t.branch_id,t.expected_version,t.correlation_id)
                 =(%s,%s,%s,%s,%s,%s)
           ORDER BY a.transport LIMIT 3""",
        (TENANT, INDIA, ticket.turn, ticket.branch, position, ticket.correlation),
    ).fetchall()
    require(1 <= len(rows) <= 2)
    if rows == [(None,) * 7]:
        return []
    result = []
    for ordinal, row in enumerate(rows, 1):
        entry = Receipt(position, *row[:-1])
        entry.private()
        require(
            row[-1] is True
            and entry.runtime == run
            and entry.correlation == ticket.correlation
            and entry.transport == ordinal
        )
        result.append(entry)
    return result


@dataclass(frozen=True, slots=True, repr=False)
class Delivery:
    # The positive comparison always covers ten positions. A distinct browser
    # operator uses the same framing for its one separately authorized turn.
    positions = 10
    packet_limit = 4096
    run: UUID
    receipts: tuple[Receipt, ...]
    matched: bool

    def _array(self):
        require(
            type(self.matched) is bool
            and type(self.run) is UUID
            and self.run.version == 4
            and type(self.receipts) is tuple
            and len(self.receipts) <= 2 * self.positions
        )
        calls = []
        # Every proper prefix ends at a probe or at the original analysis.
        # A held generation must be last, never followed by another call.
        for i, r in enumerate(self.receipts):
            require(
                type(r) is Receipt
                and r.runtime == self.run
                and r.position == 1 + i // 2
                and r.transport == 1 + i % 2
            )
            if i % 2:
                require(
                    self.receipts[i - 1].correlation == r.correlation
                    and (r.status == "answered" or not self.matched and i == len(self.receipts) - 1)
                )
            calls.append(r.private(positions=self.positions))
        ids = (
            {self.run} | {r.attempt for r in self.receipts} | {r.correlation for r in self.receipts[::2]}
        )
        require(
            len(ids) == 1 + len(calls) + (len(calls) + 1) // 2
            and (not self.matched or len(calls) == 2 * self.positions)
        )
        return calls

    def packet(self):
        result = "compared_pending" if self.matched else "held_reconcile"
        return encode({"result": result, "receipts": self._array()}, self.packet_limit)

    def compare(self, wire: bytes):
        require(self.matched)
        self._compare(wire, self.positions)

    def _compare(self, wire: bytes, completed: int):
        require(type(wire) is bytes and 0 < len(wire) <= 2048)
        require(
            type(completed) is int
            and 1 <= completed <= self.positions
            and len(self.receipts) == 2 * completed
            and self.matched == (completed == self.positions)
            and self.receipts[-1].status == "answered"
        )
        expected = {
            "run_id": str(self.run),
            "receipts_sha256": sha256(encode(self._array(), self.packet_limit)).hexdigest(),
            "transport_complete": self.matched,
            "transport_prefix": completed,
            "arrivals": 2 * completed,
            "dispatches": completed,
            "unresolved": 0,
            "omitted": self.positions - completed,
            "duplicate_generations": 0,
            "active_runtime": True,
            "gateway_covered": True,
            "empty": True,
        }
        require(wire == encode(expected, 2048))
