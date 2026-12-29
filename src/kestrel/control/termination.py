"""Operator-side K24 single-admission drill. No application route or network client."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID

from psycopg import Connection
from psycopg.pq import TransactionStatus
from pydantic import UUID4, AwareDatetime, BaseModel, ConfigDict, Field

from ..adapters.inference.analysis import BASELINE, Runtime
from ..http.contract import decode


class Retirement(BaseModel):
    """Bounded private receipt. The report cannot authenticate its own issuer."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, hide_input_in_errors=True)
    challenge: UUID4
    correlation: UUID4
    original: UUID4
    replacement: UUID4
    command: UUID4
    proof: UUID4
    transport: int = Field(ge=1, le=6)
    model_revision: str = Field(min_length=40, max_length=40)
    admissions: int = Field(ge=1, le=1)
    active: int = Field(ge=0, le=0)
    queued: int = Field(ge=0, le=0)
    process_exited: bool
    container_absent: bool
    no_survivor: bool
    device_idle: bool
    route_disabled: bool
    sender_fenced: bool
    admitted_at: AwareDatetime
    withdrawn_at: AwareDatetime
    drained_at: AwareDatetime
    stopped_at: AwareDatetime
    idle_at: AwareDatetime
    restarted_at: AwareDatetime
    checked_at: AwareDatetime


@dataclass(frozen=True, slots=True, repr=False)
class Observation:
    """Supplied independently by the local operator, never decoded from the report."""

    issuer: str
    receipt_sha256: bytes
    challenge: UUID
    correlation: UUID
    original: UUID
    command: UUID
    transport: int
    replacement: UUID
    runtime: Runtime
    probe_at: datetime
    clocks_agree: bool
    retired: bool
    service_identity_verified: bool
    empty: bool


def validate(
    raw: bytes, issuer: str, observe: Callable[[UUID], Observation]
) -> tuple[Retirement, datetime]:
    if type(raw) is not bytes or type(issuer) is not str or not issuer.strip() or len(issuer) > 128:
        raise PermissionError("untrusted_termination")
    try:
        decode(raw, 4096)  # Reject duplicate keys before Pydantic's typed parsing.
        r = Retirement.model_validate_json(raw)
    except ValueError:
        raise ValueError("invalid_termination") from None
    times = (
        r.admitted_at,
        r.withdrawn_at,
        r.drained_at,
        r.stopped_at,
        r.idle_at,
        r.restarted_at,
        r.checked_at,
    )
    keys = {r.challenge, r.correlation, r.original, r.command, r.replacement, r.proof}
    if (
        len(keys) != 6
        or r.model_revision != BASELINE[0]
        or not all(
            (
                r.process_exited,
                r.container_absent,
                r.no_survivor,
                r.device_idle,
                r.route_disabled,
                r.sender_fenced,
            )
        )
        or any(t.utcoffset() != timedelta(0) for t in times)
        or times != tuple(sorted(times))
        or r.idle_at >= r.restarted_at
    ):
        raise PermissionError("incomplete_termination")
    trust = observe(r.challenge)
    if (
        not isinstance(trust, Observation)
        or trust.issuer != issuer
        or trust.receipt_sha256 != sha256(raw).digest()
        or (
            trust.challenge,
            trust.correlation,
            trust.original,
            trust.command,
            trust.transport,
            trust.replacement,
        )
        != (r.challenge, r.correlation, r.original, r.command, r.transport, r.replacement)
        or type(trust.transport) is not int
        or trust.clocks_agree is not True
        or trust.retired is not True
        or trust.empty is not True
        or trust.service_identity_verified is not True
        # A synthetic client can participate in a local graph, never retire a GPU run.
        or type(trust.runtime) is not Runtime
        or trust.runtime.run_id != r.replacement
        or not isinstance(trust.probe_at, datetime)
        or trust.probe_at.utcoffset() != timedelta(0)
        or trust.probe_at < r.restarted_at
    ):
        raise PermissionError("untrusted_termination")
    trust.runtime.verify()
    now = datetime.now(UTC)
    if not all(now - timedelta(seconds=30) < t <= now for t in (trust.probe_at, r.checked_at)):
        raise PermissionError("stale_termination")
    return r, min(trust.runtime.expires_at, min(trust.probe_at, r.checked_at) + timedelta(seconds=30))


def retire(
    c: Connection,
    tenant: UUID,
    turn: UUID,
    raw: bytes,
    *,
    issuer: str,
    observe: Callable[[UUID], Observation],
):
    """Consume once, using the control owner connection outside worker/API pools."""
    if c.info.transaction_status != TransactionStatus.IDLE or not c.autocommit:
        raise PermissionError("independent_transaction_required")
    # No external I/O or remote probes while the turn is locked.
    r, valid_until = validate(raw, issuer, observe)
    with c.transaction():
        if c.execute("SELECT current_user").fetchone() != ("k_control_owner",):
            raise PermissionError("operator_required")
        c.execute("SET LOCAL lock_timeout='1s'")
        c.execute("SET LOCAL statement_timeout='3s'")
        original = c.execute(
            """SELECT a.started_at FROM kestrel.turns t
               JOIN kestrel.inference_attempts a USING(tenant_id,turn_id)
               WHERE (t.tenant_id,t.turn_id,a.attempt_id)=(%s,%s,%s)
                 AND t.status IN ('reconciling','denied') AND a.status IN ('issued','unknown')
                 AND NOT EXISTS (SELECT FROM kestrel.operations o
                    WHERE (o.tenant_id,o.turn_id)=(t.tenant_id,t.turn_id))
               FOR UPDATE OF t""",
            (tenant, turn, r.challenge),
        ).fetchone()
        if not original or original[0] > r.admitted_at:
            raise PermissionError("unmatched_termination")
        if not c.execute(
            "SELECT kestrel.confirm_termination(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                tenant,
                turn,
                r.challenge,
                r.original,
                r.correlation,
                r.transport,
                r.command,
                r.replacement,
                r.checked_at,
                r.proof,
            ),
        ).fetchone()[0]:
            raise PermissionError("unmatched_termination")
        # A competing operator, slow lock, or expiring observation cannot issue a late acknowledgement.
        if not c.execute(
            "SELECT %s <= clock_timestamp() AND clock_timestamp() < %s",
            (r.checked_at, valid_until),
        ).fetchone()[0]:
            raise PermissionError("stale_termination")
