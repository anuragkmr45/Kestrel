"""PostgreSQL 17 pilot adapter for an approved, fixed net_revenue@5 comparison."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
import json
from pathlib import Path
from uuid import UUID, uuid4

from psycopg.pq import TransactionStatus
from psycopg.types.json import Jsonb

FIXED = Path(__file__).with_name("fixed.sql").read_text()
PAGE_BYTES = 1_048_576


@dataclass(frozen=True)
class Identity:
    tenant_id: UUID
    principal_id: UUID
    scope_ref: str


@dataclass(frozen=True)
class Comparison:
    operation_id: UUID
    snapshot_id: UUID
    cohort_id: UUID
    members: tuple[str, ...]
    start: date
    end_exclusive: date
    country: str
    currency: str
    expires_at: datetime

    def binds(self):
        if not 1 <= len(self.members) <= 100 or len(set(self.members)) != len(self.members):
            raise ValueError("invalid cohort")
        if any(not isinstance(p, str) or not 1 <= len(p) <= 128 for p in self.members):
            raise ValueError("invalid product ID")
        if self.start >= self.end_exclusive or self.expires_at.utcoffset() is None:
            raise ValueError("invalid time basis")
        if self.country != "India" or self.currency != "INR":
            raise ValueError("unsupported pilot scope")
        return dict(snapshot_id=str(self.snapshot_id), cohort_id=str(self.cohort_id),
                    start=self.start.isoformat(), end_exclusive=self.end_exclusive.isoformat(),
                    country=self.country, currency=self.currency)


def json_size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                          allow_nan=False).encode("utf-8"))


def result_page(metadata, rows, limit, cursor_for):
    """Read at most one row ahead. cursor_for binds the last emitted key to this snapshot."""
    if not 1 <= limit <= 100 or not 1 <= len(metadata["columns"]) <= 100:
        raise ValueError("invalid page dimensions")
    if "rows" in metadata or "next_cursor" in metadata:
        raise ValueError("invalid page metadata")
    page = dict(metadata, rows=[])
    # Reserve 2,048 ASCII cursor characters and the JSON field overhead.
    size = json_size(page)
    if size + 2080 > PAGE_BYTES:
        raise ValueError("oversize metadata")
    previous_key = None
    for key, row in rows:
        if len(row) != len(metadata["columns"]):
            raise ValueError("invalid row width")
        if any(v is not None and (not isinstance(v, str) or len(v) > 8000) for v in row):
            raise ValueError("invalid result cell")
        added = json_size(row) + int(bool(page["rows"]))
        if len(page["rows"]) == limit or size + added + 2080 > PAGE_BYTES:
            if not page["rows"]:
                raise ValueError("row_too_wide")
            page["next_cursor"] = cursor_for(previous_key)
            token = page["next_cursor"]
            if not isinstance(token, str) or not 1 <= len(token) <= 2048 or json_size(page) > PAGE_BYTES:
                raise ValueError("oversize cursor")
            break
        page["rows"].append(row)
        previous_key = key
        size += added
    return page


def check_members(conn, request):
    with conn.cursor(name="scope_check") as cursor:
        cursor.execute("""SELECT product_id FROM certified.authorized_members
                          WHERE cohort_id=%s ORDER BY member_rank LIMIT 101""",
                       (request.cohort_id,))
        cursor.itersize = 8
        if tuple(row[0] for row in cursor) != request.members:
            raise PermissionError("cohort unavailable")


def compute(conn, request, binds, max_cost):
    if not isinstance(max_cost, (int, float)) or not 0 < max_cost < float("inf"):
        raise ValueError("missing plan budget")
    conn.execute("SET LOCAL statement_timeout='2s'")
    plan = conn.execute("EXPLAIN (FORMAT JSON) " + FIXED, binds).fetchone()[0][0]["Plan"]
    if plan["Total Cost"] > max_cost:
        raise ValueError("plan over budget")
    conn.execute("SET LOCAL statement_timeout='15s'")
    with conn.cursor(name="bounded_comparison") as cursor:
        cursor.execute(FIXED, binds)
        cursor.itersize = 8
        rows = []
        for product, amount in cursor:
            if len(rows) >= len(request.members) or product != request.members[len(rows)]:
                raise PermissionError("cohort mismatch")
            if amount is not None and (not isinstance(amount, Decimal) or not amount.is_finite()):
                raise ValueError("invalid amount")
            rows.append([product, None if amount is None else format(amount, "f")])
        if len(rows) != len(request.members):
            raise PermissionError("incomplete cohort")
    if json_size(rows) > PAGE_BYTES:
        raise ValueError("result too large")
    return rows


def receipt(conn, identity, request, action="lookup", *, max_cost=None):
    """Call on an idle, dedicated materializer connection after fresh policy checks.

    submit is for the single fenced winner. lookup performs no computation.
    stop_if_absent competes on the same key and rules out a late first submission.
    A connection failure at commit must be resolved by lookup.
    """
    if action not in ("submit", "lookup", "stop_if_absent"):
        raise ValueError("invalid action")
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise ValueError("receipt owns its transaction")
    binds = request.binds()
    intent = dict(binds, metric="net_revenue@5", members=list(request.members))
    key = (identity.tenant_id, request.operation_id)
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        conn.execute("SET LOCAL lock_timeout='1s'")
        conn.execute("SET LOCAL statement_timeout='2s'")
        conn.execute("SET LOCAL transaction_timeout='20s'")
        for setting, value in (("tenant_id", identity.tenant_id),
                               ("principal_id", identity.principal_id),
                               ("scope_ref", identity.scope_ref)):
            conn.execute("SELECT set_config(%s,%s,true)", ("kestrel." + setting, str(value)))
        if action != "lookup":
            state = "computing" if action == "submit" else "stopped"
            won = conn.execute("""
                INSERT INTO kestrel_jobs.receipts
                    (tenant_id,operation_id,principal_id,scope_ref,request,status,expires_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (tenant_id,operation_id) DO NOTHING RETURNING operation_id
                """, (*key, identity.principal_id, identity.scope_ref,
                      Jsonb(intent), state, request.expires_at)).fetchone()
            if won and action == "submit":
                if conn.execute("SELECT %s <= clock_timestamp()", (request.expires_at,)).fetchone()[0]:
                    raise PermissionError("expired request")
                check_members(conn, request)
                payload = compute(conn, request, binds, max_cost)
                conn.execute("""UPDATE kestrel_jobs.receipts
                    SET status='ready', result_id=%s, payload=%s
                    WHERE tenant_id=%s AND operation_id=%s AND status='computing'""",
                    (uuid4(), Jsonb(payload), *key))
        record = conn.execute("""
            SELECT request, expires_at, status, result_id, payload,
                   expires_at > clock_timestamp() AND revoked_at IS NULL
            FROM kestrel_jobs.receipts WHERE tenant_id=%s AND operation_id=%s
            """, key).fetchone()
        if not record:
            return {"status": "unknown"}
        original, expiry, status, result_id, payload, available = record
        if original != intent or expiry != request.expires_at:
            raise ValueError("operation intent changed")
        if status == "stopped":
            return {"status": status}
        if not available:
            raise PermissionError("result unavailable")
        if status != "ready":
            return {"status": "unknown"}
        check_members(conn, request)
        return {"status": status, "result_id": result_id, "rows": payload}

