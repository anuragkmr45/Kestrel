"""K24 operator checks for a single, separately authorized interruption trial.

No transport or endpoint. Only the independent operator may receive the owner
connection, supply the observed command and read protected Windows records.
Keep the original claims after any failure. Never reconstruct a lost exchange.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock
from uuid import UUID

from psycopg import Connection
from psycopg.pq import TransactionStatus

from checks.identities import INDIA, TENANT
from checks.ordered import TrialGrant, require
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.control.termination import Observation
from src.kestrel.http.contract import encode
from src.kestrel.worker.model import Reservation


def _distinct(*ids):
    return all(type(i) is UUID and i.version == 4 for i in ids) and len(set(ids)) == len(ids)


def _fields(r: Reservation):
    return {
        "attempt": str(r.challenge),
        "correlation": str(r.correlation),
        "ordinal": r.transport,
        "worker": str(r.run_id),
        "revision": r.model_revision,
    }


@dataclass(frozen=True, slots=True, repr=False)
class Bound:
    reservation: Reservation
    command: UUID

    def _matches(self, raw):
        return type(raw) is bytes and raw == encode(
            _fields(self.reservation) | {"command": str(self.command)}, 512
        )

    def witness(self, dispatch: bytes, observed: Observation) -> Observation:
        """Check association after withdrawal. Only termination.retire can settle."""
        r = self.reservation
        require(
            self._matches(dispatch)
            and type(observed) is Observation
            and observed.challenge == r.challenge
            and observed.correlation == r.correlation
            and observed.original == r.run_id
            and observed.command == self.command
            and type(observed.transport) is int
            and observed.transport == r.transport
        )
        return observed


@dataclass(frozen=True, slots=True, repr=False)
class Prebind:
    turn: UUID
    grant: TrialGrant
    # Local interlock only. Windows must durably claim both the challenge and
    # the worker before acknowledging. Never retry on loss of this process.
    _used: Lock = field(default_factory=Lock, init=False, compare=False)

    def _issued(self, owner, r):
        require(type(self.grant) is TrialGrant)
        runtime = self.grant.check()
        require(
            type(r) is Reservation
            and _distinct(self.turn, r.challenge, r.correlation, r.run_id)
            and type(r.transport) is int
            and r.transport == 2
            and r.run_id == runtime.run_id
            and r.model_revision == runtime.model_revision
            and owner.autocommit
            and owner.info.transaction_status == TransactionStatus.IDLE
        )
        rows = owner.execute(
            """SELECT a.attempt_id,a.runtime_id,a.correlation_id,a.transport,a.call_kind,a.status,
                      a.lease_attempt=t.attempt AND a.call_attempt=1,
                      t.attempt,t.lease_token,t.catalogue_id
               FROM kestrel.turns t JOIN kestrel.threads h USING (tenant_id,thread_id)
               JOIN kestrel.inference_attempts a ON (a.tenant_id,a.turn_id)=(t.tenant_id,t.turn_id)
               JOIN kestrel.principals p ON (p.tenant_id,p.principal_id)=(t.tenant_id,h.owner_id)
               JOIN kestrel.entitlements e ON (e.tenant_id,e.principal_id)=(t.tenant_id,h.owner_id)
               JOIN kestrel.catalogue_releases c ON (c.tenant_id,c.catalogue_id)=(t.tenant_id,t.catalogue_id)
               WHERE current_user='k_control_owner'
                 AND (t.tenant_id,t.turn_id,h.owner_id,t.correlation_id)=(%s,%s,%s,%s)
                 AND p.disabled_at IS NULL AND e.role_name='business_analyst'
                 AND e.can_analyze AND e.read_result AND e.scope_ref='india:v1'
                 AND (e.scope_ref,e.policy_revision::text)=(t.admitted_scope,t.admitted_policy)
                 AND c.domain='sales' AND c.status='active' AND c.source_revision='synthetic-sales-v2'
                 AND t.status='running' AND t.stage='plan' AND t.cancel_requested_at IS NULL
                 AND t.lease_until>clock_timestamp() AND t.deadline_at>clock_timestamp()
                 AND t.checkpoint->>'proposal_ref'=%s AND t.checkpoint#>'{attempts,transport}'='2'::jsonb
                 AND NOT EXISTS (SELECT FROM kestrel.operations o
                     WHERE (o.tenant_id,o.turn_id)=(t.tenant_id,t.turn_id))
               ORDER BY a.transport LIMIT 3""",
            (TENANT, self.turn, INDIA, r.correlation, str(r.challenge)),
        ).fetchall()
        require(len(rows) == 2)
        probe = rows[0][0]
        require(
            _distinct(probe, self.turn, r.challenge, r.correlation, r.run_id)
            and all(rows[0][7:])
            and [row[:7] for row in rows]
            == [
                (probe, r.run_id, r.correlation, 1, "health", "probe", True),
                (r.challenge, r.run_id, r.correlation, 2, "analysis", "issued", True),
            ]
        )
        self.grant.check()
        return probe, rows[0][7:]

    def once(
        self,
        owner: Connection,
        reservation: Reservation,
        *,
        exchange: Callable[[bytes], tuple[bytes, bytes]],
        observed_command: Callable[[], UUID],
    ) -> Bound:
        """Compare both exclusive records to an independent command observation."""
        require(self._used.acquire(blocking=False))
        r = reservation
        probe, original = self._issued(owner, r)
        # No database lock or transaction spans the operator exchange.
        try:
            pair = exchange(encode(_fields(r), 512))
            require(type(pair) is tuple and len(pair) == 2)
            command = observed_command()
        except OSError:
            # Delivery to the independent operator is unknown. No model POST
            # has been sent. Preserve the Windows reservation for retirement.
            raise Unavailable("prebinding_uncertain") from None
        require(_distinct(command, probe, self.turn, r.challenge, r.correlation, r.run_id))
        bound = Bound(r, command)
        require(all(bound._matches(record) for record in pair))
        require(self._issued(owner, r) == (probe, original))
        return bound
