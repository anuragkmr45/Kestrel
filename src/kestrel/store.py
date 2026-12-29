"""Short, scoped PostgreSQL transactions and explicit bounded connection pools."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep
from uuid import UUID

from psycopg import Connection, OperationalError
from psycopg_pool import ConnectionPool, NullConnectionPool, PoolTimeout, TooManyRequests

from .domain.identity import Principal
from .http.routes import Problem

DATABASES = {
    "k_api": ("kestrel_control", 3),  # The fourth login is reserved for LISTEN.
    "k_worker": ("kestrel_control", 4),
    "k_reader": ("kestrel_warehouse", 2),
    "k_executor": ("kestrel_warehouse", 2),
    "k_results": ("kestrel_warehouse", 1),
}
READ = frozenset({"listThreads", "getThread", "listBranches", "listTurns", "getTurn", "getTurnEvents"})
ACTIONS = {
    **{op: "history" for op in READ},
    **{
        op: "analyze"
        for op in ("createThread", "createBranch", "createTurn", "clarifyTurn", "cancelTurn")
    },
    "submitFeedback": "history",
    "getResult": "read_result",
    "getDashboard": "view_dashboard",
    "reviseDashboard": "edit_dashboard",
}
FLAGS = ("analyze", "read_result", "view_dashboard", "edit_dashboard")


class LocalAdmission(Connection):
    """Wait briefly for a previous local backend to release its slot. Never repeat SQL."""

    @classmethod
    def connect(cls, *args, **kwargs):
        # The Compose database has two sessions total and each reader has one.
        # A socket close can precede the server's decrement of the role count.
        # libpq startup errors may omit SQLSTATE. Restrict that case to the
        # pinned English PG17 connection-limit diagnostic on the local socket.
        end = monotonic() + 0.25
        for pause in (0.012, 0.024, 0.048, 0.096, None):
            try:
                return super().connect(*args, **kwargs)
            except OperationalError as exc:
                full = exc.sqlstate == "53300" or (
                    exc.sqlstate is None and "too many connections for" in str(exc)
                )
                if not full or pause is None or monotonic() + pause >= end:
                    raise
                sleep(pause)


def _reset(c: Connection):
    # Also clears session-level state in case a failed integration set it by mistake.
    c.execute("DISCARD ALL")


def service_socket(role: str) -> Path:
    if os.environ.get("KESTREL_RUNTIME") == "compose_synthetic":
        from .deployment import socket_path

        return socket_path(role)
    socket = Path(os.environ.get("PGHOST", ""))
    if (
        not socket.is_absolute()
        or not socket.name.startswith("kestrel-pg-")
        or socket.is_symlink()
        or socket.stat().st_uid != os.getuid()
        or socket.stat().st_mode & 0o077
        or any(k in os.environ for k in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS"))
    ):
        raise RuntimeError("Synthetic service requires a private local socket")
    return socket


def service_pool(role: str, *, size: int | None = None) -> ConnectionPool:
    name, limit = DATABASES[role]
    transient = name == "kestrel_warehouse" and os.environ.get("KESTREL_RUNTIME") == "compose_synthetic"
    if transient:
        # The API and worker each hold at most one slot. Release it while idle so BI can read.
        limit = 1
    if size is None:
        size = limit
    if type(size) is not int or not 1 <= size <= limit:
        raise ValueError("Pool exceeds pilot limits")
    socket = service_socket(role)
    pool = NullConnectionPool if transient else ConnectionPool
    return pool(
        connection_class=LocalAdmission if transient else Connection,
        kwargs=dict(
            host=str(socket),
            port=54717,
            user=role,
            dbname=name,
            autocommit=True,
            prepare_threshold=None,
            connect_timeout=3,
            application_name="kestrel-" + role,
        ),
        min_size=0,
        max_size=size,
        max_waiting=20,
        timeout=2.0,
        open=False,
        reset=_reset,
        check=ConnectionPool.check_connection,
        name=role,
    )


@contextmanager
def transaction(pool: ConnectionPool) -> Iterator[Connection]:
    try:
        with pool.connection() as conn, conn.transaction():
            if conn.info.user != pool.name or conn.info.dbname != DATABASES[pool.name][0]:
                raise RuntimeError("Unexpected service binding")
            # Fixed SQL only. One exchange sets all four transaction-local
            # bounds before any operation or principal is bound.
            conn.execute(
                "SET LOCAL statement_timeout = '3s';"
                "SET LOCAL lock_timeout = '1s';"
                "SET LOCAL transaction_timeout = '5s';"
                "SET LOCAL TIME ZONE 'UTC'",
                prepare=False,
            )
            yield conn
    except (PoolTimeout, TooManyRequests):
        raise Problem(503, "service_busy", retry_after=2) from None


def bind(conn: Connection, tenant_id: UUID, principal_id: UUID, expires_at: datetime) -> Principal:
    if expires_at <= datetime.now(UTC):
        raise Problem(401, "unauthenticated")
    conn.execute(
        """SELECT set_config('kestrel.tenant_id',%s,true),
                           set_config('kestrel.principal_id',%s,true)""",
        (str(tenant_id), str(principal_id)),
    )
    row = conn.execute("SELECT * FROM kestrel.current_grants()").fetchone()
    if not row:
        raise Problem(403, "action_denied")
    role, scope, revision, *enabled = row
    allowed = {name for name, value in zip(FLAGS, enabled, strict=True) if value}
    if role != "business_analyst":
        allowed -= {"analyze", "edit_dashboard"}
    # A history can include prior answer text. Require access to results independently
    # of dashboard access, even when a client knows every object identifier.
    if "read_result" in allowed:
        allowed.add("history")
    else:
        allowed -= {"analyze", "edit_dashboard"}
    conn.execute(
        """SELECT set_config('kestrel.scope_ref',%s,true),
                           set_config('kestrel.policy_revision',%s,true),
                           set_config('kestrel.view_dashboard',%s,true)""",
        (scope, revision, "true" if "view_dashboard" in allowed else "false"),
    )
    return Principal(tenant_id, principal_id, role, scope, revision, expires_at, frozenset(allowed))


def require(actor: Principal, operation: str):
    if not actor.allows(ACTIONS.get(operation, "")):
        raise Problem(403, "action_denied")


@contextmanager
def scoped(pool: ConnectionPool, actor: Principal, operation: str, *, lease: UUID | None = None):
    """Re-read current policy under shared row locks on each work unit and replay."""
    with transaction(pool) as c:
        actual = bind(c, actor.tenant_id, actor.principal_id, actor.expires_at)
        if actual != actor:
            raise Problem(403, "authorization_changed")
        require(actual, operation)
        if lease is not None:
            if pool.name != "k_worker":
                raise Problem(403, "action_denied")
            c.execute("SELECT set_config('kestrel.lease_token',%s,true)", (str(lease),))
        yield c
        if actor.expires_at <= datetime.now(UTC):
            raise Problem(401, "unauthenticated")
