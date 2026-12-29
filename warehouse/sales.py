"""Sales materialization adapter. Certified source reads, scoped receipt writes and no control locks."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict

from src.kestrel.domain.identity import Principal
from src.kestrel.domain.plan import SalesPlan
from src.kestrel.domain.sales import SyntheticSales
from src.kestrel.http.contract import MAX_PAGE, encode


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    plan: SalesPlan
    as_of: datetime
    expires_at: datetime
    scope_version: UUID
    policy_revision: str


@dataclass(frozen=True, slots=True)
class Receipt:
    status: str
    result_id: UUID | None = None
    rows: list | None = None


def amount(number):
    if number is None:
        return None
    if (
        not isinstance(number, Decimal)
        or not number.is_finite()
        or number != number.quantize(Decimal("0.01"))
    ):
        raise ValueError("invalid_amount")
    return format(number, ".2f")


def time_limit(c: Connection, deadline: datetime, cap_ms: int):
    ms = int((deadline - datetime.now(UTC)).total_seconds() * 1000)
    if ms <= 0:
        raise TimeoutError("deadline_expired")
    c.execute("SELECT set_config('statement_timeout',%s,true)", (str(min(cap_ms, ms)),))


class Warehouse:
    def __init__(self, pool: ConnectionPool, policy: SyntheticSales = SyntheticSales()):
        if pool.name != "k_executor":
            raise ValueError("Materializer requires the receipt role")
        self.pool = pool
        self.policy = policy

    @contextmanager
    def session(self, p: Principal, *, write=False) -> Iterator[Connection]:
        if not p.allows("read_result") or p.expires_at <= datetime.now(UTC):
            raise PermissionError("source_unavailable")
        with self.pool.connection() as c, c.transaction():
            c.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
                if write
                else "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
            )
            c.execute("SET LOCAL lock_timeout='1s'")
            c.execute("SET LOCAL statement_timeout='2s'")
            c.execute("SET LOCAL transaction_timeout='20s'")
            c.execute("SET LOCAL TIME ZONE 'UTC'")
            c.execute(
                """SELECT set_config('kestrel.tenant_id',%s,true),
                    set_config('kestrel.principal_id',%s,true),set_config('kestrel.scope_ref',%s,true)""",
                (str(p.tenant_id), str(p.principal_id), p.scope_ref),
            )
            yield c

    def prepare(self, p: Principal, plan: SalesPlan) -> Source:
        with self.session(p) as c:
            current = c.execute(
                """SELECT captured_at,expires_at,scope_version,clock_timestamp()
                FROM certified.scope_versions WHERE snapshot_id=%s AND country=%s""",
                (plan.snapshot, plan.country),
            ).fetchone()
            if not current:
                raise PermissionError("source_unavailable")
            captured, until, version, now = current
            expiry = self.policy.result_expiry(now=now, captured_at=captured, source_expiry=until)
            return Source(
                plan=plan,
                as_of=captured,
                expires_at=expiry,
                scope_version=version,
                policy_revision=p.policy_revision,
            )

    @staticmethod
    def verify(c, p, source):
        if (
            p.policy_revision != source.policy_revision
            or not c.execute(
                """
            SELECT 1 FROM certified.scope_versions WHERE snapshot_id=%s AND country=%s
                AND captured_at=%s AND expires_at>clock_timestamp() AND scope_version=%s
                AND %s>clock_timestamp() AND %s<=expires_at""",
                (
                    source.plan.snapshot,
                    source.plan.country,
                    source.as_of,
                    source.scope_version,
                    source.expires_at,
                    source.expires_at,
                ),
            ).fetchone()
        ):
            raise PermissionError("source_unavailable")

    def visible(self, p: Principal, ids: set[UUID]) -> set[UUID]:
        if not ids:
            return set()
        if len(ids) > 300:
            raise ValueError("scope_batch_exceeded")
        with self.session(p) as c:
            return {
                r[0]
                for r in c.execute(
                    """
                SELECT r.result_id FROM kestrel_jobs.receipts r JOIN certified.scope_versions v
                ON v.snapshot_id::text=r.request#>>'{plan,snapshot}'
                  AND v.country=r.request#>>'{plan,country}'
                  AND v.scope_version::text=r.request->>'scope_version'
                WHERE r.tenant_id=%s AND r.result_id=ANY(%s::uuid[]) AND r.status='ready'
                  AND r.revoked_at IS NULL AND r.expires_at>clock_timestamp()
                  AND r.request->>'policy_revision'=%s LIMIT 300""",
                    (p.tenant_id, list(ids), p.policy_revision),
                )
            }

    def compute(self, c, source: Source, deadline: datetime):
        plan = source.plan
        if plan.dimensions or plan.products or plan.excluded:
            raise ValueError("unsupported_query")
        period = plan.analysis()["period"]
        query = """SELECT sum(net_amount) FROM certified.daily_sales
            WHERE snapshot_id=%s AND country=%s AND currency=%s AND business_day>=%s AND business_day<%s"""
        args = (plan.snapshot, plan.country, plan.currency, period["start"], period["end_exclusive"])
        time_limit(c, deadline, 2000)
        estimate = c.execute("EXPLAIN (FORMAT JSON) " + query, args).fetchone()[0][0]["Plan"]
        if estimate["Total Cost"] > 50000:
            raise ValueError("plan_over_budget")
        time_limit(c, deadline, 15000)
        with c.cursor(name="bounded_annual") as rows:
            rows.execute(query, args)
            return [[amount(rows.fetchone()[0])]]

    def receipt(
        self, p: Principal, op: UUID, source: Source, *, action="lookup", deadline=None
    ) -> Receipt:
        if action not in ("submit", "lookup", "stop_if_absent") or (
            action == "submit" and deadline is None
        ):
            raise ValueError("invalid_action")
        doc = source.model_dump(mode="json")
        encode(doc, 65535)
        key = (p.tenant_id, op)
        with self.session(p, write=action != "lookup") as c:
            if action != "lookup":
                won = c.execute(
                    """INSERT INTO kestrel_jobs.receipts
                    (tenant_id,operation_id,principal_id,scope_ref,request,status,expires_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (tenant_id,operation_id) DO NOTHING RETURNING operation_id""",
                    (
                        *key,
                        p.principal_id,
                        p.scope_ref,
                        Jsonb(doc),
                        "computing" if action == "submit" else "stopped",
                        source.expires_at,
                    ),
                ).fetchone()
                if won and action == "submit":
                    self.verify(c, p, source)
                    rows = self.compute(c, source, deadline)
                    if not 1 <= len(rows) <= 100:
                        raise ValueError("invalid_result_size")
                    encode(rows, MAX_PAGE)
                    time_limit(c, deadline, 2000)
                    c.execute(
                        """UPDATE kestrel_jobs.receipts SET status='ready',payload=%s,result_id=%s
                        WHERE tenant_id=%s AND operation_id=%s AND status='computing'""",
                        (Jsonb(rows), uuid4(), *key),
                    )
            row = c.execute(
                """SELECT request,status,result_id,payload,expires_at,
                       revoked_at IS NULL AND expires_at>clock_timestamp()
                FROM kestrel_jobs.receipts WHERE tenant_id=%s AND operation_id=%s""",
                key,
            ).fetchone()
            if row is None:
                return Receipt("unknown")
            request, status, result, rows, expires, active = row
            if request != doc or expires != source.expires_at:
                raise ValueError("intent_mismatch")
            if status == "stopped":
                return Receipt(status)
            if not active:
                raise PermissionError("result_unavailable")
            self.verify(c, p, source)
            if status != "ready":
                return Receipt("unknown")
            return Receipt(status, result, rows)

    def page(self, p: Principal, result_id: UUID, meta: dict, after: int, limit: int, cursor_for):
        from .adapter import result_page

        with self.session(p) as c:
            # Read the active grant and the stable manifest inside one warehouse snapshot.
            valid = c.execute(
                """SELECT jsonb_array_length(r.payload) FROM kestrel_jobs.receipts r
                JOIN certified.scope_versions v ON v.snapshot_id::text=r.request#>>'{plan,snapshot}'
                  AND v.country=r.request#>>'{plan,country}'
                  AND v.scope_version::text=r.request->>'scope_version'
                WHERE r.tenant_id=%s AND r.result_id=%s AND r.status='ready'
                  AND r.revoked_at IS NULL AND r.expires_at>clock_timestamp()
                  AND r.request->>'policy_revision'=%s""",
                (p.tenant_id, result_id, p.policy_revision),
            ).fetchone()
            if not valid:
                raise PermissionError("result_unavailable")
            if not 0 <= after < valid[0]:
                raise ValueError("invalid_cursor")
            with c.cursor(name="bounded_result") as rows:
                rows.itersize = 1
                rows.execute(
                    """SELECT n, r.payload->(n-1) FROM kestrel_jobs.receipts r
                    CROSS JOIN LATERAL generate_series(%s::int+1,jsonb_array_length(r.payload)) AS n
                    WHERE r.tenant_id=%s AND r.result_id=%s AND r.status='ready'
                    ORDER BY n LIMIT %s""",
                    (after, p.tenant_id, result_id, limit + 1),
                )
                return result_page(meta, rows, limit, cursor_for)
