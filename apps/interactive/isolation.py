"""Operator review for an independently matched invalid generation with unknown delivery.

No service or browser route. The caller supplies only a reviewed, content-free
pair of observations over the installation pipe. Original receipts stay immutable.
"""

from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal

import psycopg
from pydantic import Field, model_validator

from apps.interactive.catalogue import permit
from apps.interactive.install import extension, operator_id
from apps.interactive.wire import Exact


class Settled(Exact):
    phase: Literal["answered", "clarify", "unsupported"]
    input: int = Field(ge=1, le=6144)
    output: int = Field(ge=1, le=2048)
    latency: int = Field(ge=0, le=120000)


class Review(Exact):
    mac: str = Field(pattern=r"^MAC-RESIDENT-[0-9]{3}[A-Z]?$")
    gpu: str = Field(pattern=r"^GPU-CONTINUOUS-[0-9]{3}[A-Z]?$")
    start: int = Field(gt=0)
    end: int = Field(gt=0)
    epoch: int = Field(ge=2)
    dispatched_at: int = Field(gt=0)
    proof_scope: str = Field(pattern=r"^[0-9a-f]{64}$")
    prefix: list[Settled] = Field(min_length=1, max_length=64)
    outcome: Literal["invalid_plan_not_delivered"]
    gpu_input: int = Field(ge=1, le=6144)
    gpu_output: int = Field(ge=1, le=2048)
    gpu_ms: int = Field(ge=0, le=120000)

    @model_validator(mode="after")
    def bounded(self):
        permit(self.end - self.start == 21600 and self.start <= self.dispatched_at < self.end)
        return self


def isolate(c, review: Review):
    """Caller holds a control-owner transaction. Any mismatch rolls it back."""
    permit(
        type(review) is Review and c.execute("SELECT current_user").fetchone() == ("k_control_owner",)
    )
    c.execute("SELECT pg_advisory_xact_lock(196023,55)")
    c.execute("SELECT pg_advisory_xact_lock(196023,56)")
    extension(c, "isolation")
    tenant, owner = operator_id(c)
    service = c.execute(
        """SELECT s.runtime_id,s.changed_at
           FROM kestrel.live_service s JOIN kestrel.live_sessions l USING(tenant_id,owner_id,runtime_id)
           WHERE s.tenant_id=%s AND s.owner_id=%s AND s.state='unsettled' AND NOT l.available
             AND s.started_at=%s AND s.ends_at=%s AND s.epoch=%s AND s.changed_at<=clock_timestamp()
             AND l.expires_at<=clock_timestamp() FOR UPDATE""",
        (
            tenant,
            owner,
            datetime.fromtimestamp(review.start, UTC),
            datetime.fromtimestamp(review.end, UTC),
            review.epoch,
        ),
    ).fetchone()
    permit(service is not None)
    runtime, closed = service
    permit(sha256(runtime.bytes).hexdigest() == review.proof_scope)
    rows = c.execute(
        """SELECT command_id,phase,input_tokens,output_tokens,model_ms,accounted,
                  admitted_at,finished_at
             FROM kestrel.live_requests WHERE tenant_id=%s AND owner_id=%s AND runtime_id=%s
             AND dispatched ORDER BY admitted_at,position LIMIT %s FOR UPDATE""",
        (tenant, owner, runtime, len(review.prefix) + 2),
    ).fetchall()
    permit(len(rows) == len(review.prefix) + 1)
    for row, expected in zip(rows[:-1], review.prefix, strict=True):
        permit(row[1:6] == (expected.phase, expected.input, expected.output, expected.latency, True))
    last = rows[-1]
    permit(last[1:6] == ("unknown", None, None, None, False))
    permit(
        c.execute("""SELECT r.command_id FROM kestrel.live_requests r
        WHERE phase='unknown' AND NOT EXISTS (SELECT FROM kestrel.retired_dispatch d
        WHERE (d.tenant_id,d.owner_id,d.command_id,d.runtime_id)=(r.tenant_id,r.owner_id,r.command_id,r.runtime_id))
        LIMIT 2""").fetchall()
        == [(last[0],)]
    )
    # Journal time is whole-second resolution. Dispatch follows admission and
    # the worker can close only after the peer's recorded unavailable response.
    permit(
        last[6]
        and last[7]
        and 0 <= review.dispatched_at - int(last[6].timestamp()) <= 55
        and abs(last[7].timestamp() - review.dispatched_at - review.gpu_ms / 1000) <= 3
        and 0 <= (closed - last[7]).total_seconds() <= 5
    )
    permit(
        c.execute(
            """INSERT INTO kestrel.retired_dispatch
           (tenant_id,owner_id,command_id,runtime_id,ordinal,mac_review,gpu_review)
           VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (tenant, owner, last[0], runtime, len(rows), review.mac, review.gpu),
        ).rowcount
        == 1
    )
    permit(
        c.execute(
            """SELECT count(*) FROM kestrel.live_requests WHERE command_id=%s AND runtime_id=%s
           AND phase='unknown' AND NOT accounted AND result IS NULL""",
            (last[0], runtime),
        ).fetchone()
        == (1,)
    )


def receive():
    import os
    import sys

    from apps import migrate
    from apps.interactive.install import profile
    from src.kestrel.deployment import require_runtime
    from src.kestrel.http.contract import decode

    require_runtime(11003)
    permit(
        profile() == "live"
        and os.environ["KESTREL_INTERACTIVE"] == "kestrel-live"
        and len(sys.argv) == 1
    )
    frame = decode(sys.stdin.buffer.read(16385), 16384)
    review = Review.model_validate(frame)
    with migrate.admin("control", migrate.CONTROL) as db, db.transaction():
        db.execute("SET LOCAL ROLE k_control_owner")
        db.execute("SET LOCAL search_path=pg_catalog")
        isolate(db, review)
    print("isolated unknown, no replay")


if __name__ == "__main__":
    try:
        receive()
    except (ValueError, PermissionError, RuntimeError, OSError, psycopg.Error):
        raise SystemExit("Historical review refused") from None
