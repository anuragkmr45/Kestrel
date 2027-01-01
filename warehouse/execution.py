"""Cancellable PostgreSQL work with bounded, redacted local measurements."""

from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from threading import Lock
from time import perf_counter_ns

import psycopg

from src.kestrel.http.contract import MAX_PAGE, encode

from .compiler import Budget, Query


class Cancellation:
    """Owned by one worker attempt. Never target a connection after checkout ends."""

    def __init__(self):
        self._lock = Lock()
        self._connection = None
        self._cancelled = False

    @property
    def cancelled(self):
        with self._lock:
            return self._cancelled

    @contextmanager
    def attached(self, c):
        with self._lock:
            if self._cancelled:
                raise InterruptedError("cancelled")
            if self._connection is not None:
                raise RuntimeError("duplicate_checkout")
            self._connection = c
        try:
            yield
        finally:
            with self._lock:
                self._connection = None
                if self._cancelled:
                    # A delayed PostgreSQL cancel must never reach another borrower.
                    c.close()

    def cancel(self):
        with self._lock:
            self._cancelled = True
            if self._connection is not None and not self._connection.closed:
                try:
                    self._connection.cancel_safe(timeout=1)
                except psycopg.Error:
                    self._connection.close()


@dataclass(frozen=True, slots=True)
class Measurement:
    shape: str
    stage: str
    cost: float
    rows: int
    size: int
    elapsed_ms: int
    outcome: str


class Measurements:
    def __init__(self):
        self._lock = Lock()
        self._events = deque(maxlen=256)

    def record(self, query, stage, cost, rows, size, start, outcome="ok"):
        with self._lock:
            self._events.append(
                Measurement(
                    query.shape,
                    stage,
                    round(cost, 2),
                    rows,
                    size,
                    (perf_counter_ns() - start) // 1_000_000,
                    outcome,
                )
            )

    def snapshot(self):
        with self._lock:
            return tuple(self._events)


def amount(number):
    if number is None:
        return None
    if (
        not isinstance(number, Decimal)
        or not number.is_finite()
        or number.adjusted() > 23
        or number != number.quantize(Decimal("0.01"))
    ):
        raise ValueError("invalid_amount")
    return format(number, ".2f")


def time_limit(c, deadline: datetime, cap_ms: int):
    ms = int((deadline - datetime.now(UTC)).total_seconds() * 1000)
    if ms <= 0:
        raise TimeoutError("deadline_expired")
    c.execute("SELECT set_config('statement_timeout',%s,true)", (str(min(cap_ms, ms)),))


def daily_scan_bound(c) -> int:
    # Fixed, immutable PG17 synthetic heap only. Each stored heap tuple needs a
    # 23-byte header plus a line pointer. Ignore all other space for an upper bound.
    result = c.execute("""
        SELECT pg_catalog.pg_relation_size(r.oid)
        FROM pg_catalog.pg_class r
        JOIN pg_catalog.pg_namespace n ON n.oid=r.relnamespace
        JOIN pg_catalog.pg_am a ON a.oid=r.relam
        WHERE n.nspname='sales_source' AND r.relname='daily'
          AND r.relkind='r' AND NOT r.relispartition AND NOT r.relhassubclass
          AND a.amname='heap'
    """).fetchone()
    if not result or type(result[0]) is not int or result[0] < 0:
        raise ValueError("missing_scan_bound")
    return result[0] // 24


def inspect_plan(c, query: Query, deadline: datetime, budget: Budget, stats: Measurements, stage: str):
    start = perf_counter_ns()
    cost = 0
    try:
        time_limit(c, deadline, 2000)
        plan = c.execute("EXPLAIN (FORMAT JSON) " + query.sql, query.args).fetchone()[0][0]["Plan"]
        cost = budget.check(plan, fact_bound=lambda: daily_scan_bound(c))
    except Exception:
        stats.record(query, stage, cost, 0, 0, start, "rejected")
        raise
    stats.record(query, stage, cost, 0, 0, start)
    return cost


def product(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 128:
        raise ValueError("invalid_product")
    return value


def convert(query, raw, offset, members):
    match query.shape:
        case "total":
            (value,) = raw
            return [amount(value)]
        case "monthly":
            month, current, prior, growth = raw
            if month != date(query.args["year"], offset + 1, 1):
                raise ValueError("invalid_month")
            if growth is not None:
                if not isinstance(growth, Decimal) or not growth.is_finite() or growth.adjusted() > 30:
                    raise ValueError("invalid_growth")
                growth = format(growth, "f")
                if "." in growth:
                    growth = growth.rstrip("0").rstrip(".")
            return [month.isoformat(), amount(current), amount(prior), growth]
        case "rank" | "fixed":
            code, value = raw
            if query.shape == "fixed" and (offset >= len(members) or members[offset] != code):
                raise PermissionError("cohort_unavailable")
            return [product(code), amount(value)]
        case _:
            raise ValueError("invalid_shape")


def stream(c, query: Query, deadline: datetime, stats: Measurements, cost: float, members: tuple = ()):
    start = perf_counter_ns()
    deadline = min(deadline, datetime.now(UTC) + timedelta(seconds=15))
    rows = []
    size = 2
    try:
        time_limit(c, deadline, 15000)
        with c.cursor(name="bounded_sales") as cursor:
            cursor.execute(query.sql, query.args)
            while True:
                time_limit(c, deadline, 15000)
                batch = cursor.fetchmany(min(8, query.row_cap + 1 - len(rows)))
                if not batch:
                    break
                for raw in batch:
                    if len(rows) >= query.row_cap:
                        raise ValueError("invalid_result_size")
                    row = convert(query, raw, len(rows), members)
                    size += len(encode(row, MAX_PAGE)) + int(bool(rows))
                    if size > MAX_PAGE:
                        raise ValueError("result_too_large")
                    rows.append(row)
        if query.shape == "fixed" and len(rows) != len(members):
            raise PermissionError("cohort_unavailable")
        if not rows or query.shape == "monthly" and len(rows) != 12:
            raise ValueError("incomplete_result")
    except Exception:
        stats.record(query, "query", cost, len(rows), size, start, "stopped")
        raise
    stats.record(query, "query", cost, len(rows), size, start)
    return rows
