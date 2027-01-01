"""Sales materialization adapter. Certified source reads, scoped receipt writes and no control locks."""

from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict

from src.kestrel.domain.identity import Principal
from src.kestrel.domain.plan import SalesPlan
from src.kestrel.domain.sales import SyntheticSales
from src.kestrel.http.contract import MAX_PAGE, encode

from .compiler import Budget, compile_sales
from .execution import Cancellation, Measurements, amount, inspect_plan, stream, time_limit

# A fixed result remains dependent on the original live ranking.
PARENT_VISIBLE = """
 (r.request#>>'{plan,population}' IS DISTINCT FROM 'fixed' OR EXISTS (
   SELECT FROM certified.authorized_members m
   WHERE m.cohort_id=(r.request#>>'{plan,cohort}')::uuid
   AND m.snapshot_id=v.snapshot_id AND m.country=v.country
   AND m.scope_version=v.scope_version AND m.policy_revision=r.request->>'policy_revision'))
"""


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
    total: str | None = None


class Warehouse:
    def __init__(
        self,
        pool: ConnectionPool,
        policy: SyntheticSales = SyntheticSales(),
        *,
        budget: Budget = Budget(),
    ):
        if pool.name not in {"k_executor", "k_results"}:
            raise ValueError("Expected a receipt service")
        self.pool = pool
        self.policy = policy
        self.budget = budget
        self.stats = Measurements()

    @contextmanager
    def session(
        self, p: Principal, *, write=False, cancel: Cancellation | None = None
    ) -> Iterator[Connection]:
        if write and self.pool.name != "k_executor":
            raise PermissionError("materialization_denied")
        if not p.allows("read_result") or p.expires_at <= datetime.now(UTC):
            raise PermissionError("source_unavailable")
        with (
            self.pool.connection() as c,
            cancel.attached(c) if cancel else nullcontext(),
            c.transaction(),
        ):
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
        if not p.allows("analyze"):
            raise PermissionError("analysis_denied")
        compile_sales(plan)
        with self.session(p) as c:
            current = c.execute(
                """SELECT captured_at,expires_at,scope_version,clock_timestamp()
                FROM certified.scope_versions WHERE snapshot_id=%s AND country=%s""",
                (plan.snapshot, plan.country),
            ).fetchone()
            if not current:
                raise PermissionError("source_unavailable")
            captured, until, version, now = current
            if filters := plan.products or plan.excluded:
                self._check_products(c, plan, filters)
            expiry = self.policy.result_expiry(now=now, captured_at=captured, source_expiry=until)
            if plan.cohort:
                group = self.group(c, p, plan)
                expiry = min(expiry, group.expires_at)
            return Source(
                plan=plan,
                as_of=captured,
                expires_at=expiry,
                scope_version=version,
                policy_revision=p.policy_revision,
            )

    def permits_market(self, p: Principal, plan: SalesPlan, country: str) -> bool:
        """A scoped metadata check. No facts or alternate markets are returned."""
        if not p.allows("analyze"):
            return False
        with self.session(p) as c:
            return bool(
                c.execute(
                    """SELECT 1 FROM certified.scope_versions
                WHERE snapshot_id=%s AND country=%s AND expires_at>clock_timestamp()""",
                    (plan.snapshot, country),
                ).fetchone()
            )

    def require_products(self, p: Principal, plan: SalesPlan, codes: tuple[str, ...]):
        """At most twenty explicitly named codes. Return no catalogue or fact rows."""
        if not p.allows("analyze") or not 1 <= len(codes) <= 20 or len(set(codes)) != len(codes):
            raise PermissionError("product_unavailable")
        with self.session(p) as c:
            self._check_products(c, plan, codes)

    @staticmethod
    def _check_products(c, plan, codes):
        missing = c.execute(
            """SELECT 1 FROM unnest(%s::text[]) AS wanted(code)
            WHERE NOT EXISTS (
                SELECT FROM certified.available_products d WHERE d.snapshot_id=%s AND d.country=%s
                AND d.product_id=wanted.code COLLATE "C"
            ) LIMIT 1""",
            (list(codes), plan.snapshot, plan.country),
        ).fetchone()
        if missing:
            raise PermissionError("product_unavailable")

    @staticmethod
    def group(c, p, plan):
        from .cohorts import resolve

        group = resolve(c, p, plan.cohort, plan.snapshot, plan.country)
        if any(k in plan.excluded or (plan.products and k not in plan.products) for k in group.members):
            raise PermissionError("cohort_unavailable")
        return group

    @staticmethod
    def verify(c, p, source):
        if (
            p.expires_at <= datetime.now(UTC)
            or p.policy_revision != source.policy_revision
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

        if source.plan.cohort:
            group = Warehouse.group(c, p, source.plan)
            if source.expires_at > group.expires_at or source.scope_version != group.scope_version:
                raise PermissionError("cohort_unavailable")
            return group.members
        return ()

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
                  AND r.request->>'policy_revision'=%s AND """
                    + PARENT_VISIBLE
                    + " LIMIT 300",
                    (p.tenant_id, list(ids), p.policy_revision),
                )
            }

    def preflight(self, p: Principal, source: Source, deadline: datetime, cancel=None):
        if not p.allows("analyze"):
            raise PermissionError("analysis_denied")
        query = compile_sales(source.plan)
        deadline = min(deadline, p.expires_at, source.expires_at)
        with self.session(p, cancel=cancel) as c:
            self.verify(c, p, source)
            return inspect_plan(c, query, deadline, self.budget, self.stats, "preflight")

    def compute(self, c, source: Source, deadline: datetime, *, members=()):
        query = compile_sales(source.plan)
        cost = inspect_plan(c, query, deadline, self.budget, self.stats, "materialize")
        return stream(c, query, deadline, self.stats, cost, members)

    def receipt(
        self, p: Principal, op: UUID, source: Source, *, action="lookup", deadline=None, cancel=None
    ) -> Receipt:
        if action not in ("submit", "lookup", "stop_if_absent") or (
            action == "submit" and deadline is None
        ):
            raise ValueError("invalid_action")
        if action == "submit" and not p.allows("analyze"):
            raise PermissionError("analysis_denied")
        if action == "submit":
            deadline = min(deadline, p.expires_at, source.expires_at)
        doc = source.model_dump(mode="json")
        encode(doc, 65535)
        key = (p.tenant_id, op)
        with self.session(p, write=action != "lookup", cancel=cancel) as c:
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
                    members = self.verify(c, p, source)
                    rows = (
                        self.compute(c, source, deadline, members=members)
                        if members
                        else self.compute(c, source, deadline)
                    )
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
                       revoked_at IS NULL AND expires_at>clock_timestamp(),
                       CASE WHEN request#>>'{plan,population}' IN ('rank','fixed')
                         THEN (SELECT sum((item->>1)::numeric) FROM jsonb_array_elements(payload) AS item)
                       END
                FROM kestrel_jobs.receipts WHERE tenant_id=%s AND operation_id=%s""",
                key,
            ).fetchone()
            if row is None:
                return Receipt("unknown")
            request, status, result, rows, expires, active, total = row
            if request != doc or expires != source.expires_at:
                raise ValueError("intent_mismatch")
            if status == "stopped":
                return Receipt(status)
            if not active:
                raise PermissionError("result_unavailable")
            self.verify(c, p, source)
            if status != "ready":
                return Receipt("unknown")
            return Receipt(status, result, rows, amount(total))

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
                  AND r.request->>'policy_revision'=%s AND """
                + PARENT_VISIBLE,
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
