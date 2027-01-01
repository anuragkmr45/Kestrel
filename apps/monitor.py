"""K33 optional operator observations inside one synthetic service container."""

import asyncio
import os
import socket
import stat
import struct
import sys
from collections import Counter
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from apps.qa_load import owners as load_owners
from src.kestrel.deployment import require_runtime
from src.kestrel.http.contract import decode, encode
from src.kestrel.http.routes import Problem
from src.kestrel.observations import Observations
from src.kestrel.store import bind, require, transaction

SOCKET = Path("/tmp/kestrel-observations.sock")
CAP = 16384
USERS = {"api": 11001, "worker": 11002}

# Bound rows and use only the current actor's visible work. The queued event is
# newer than the original turn when a clarification has just been answered.
ACTIVE = """
    SELECT t.status, t.lease_until < statement_timestamp(),
           greatest(0, floor(extract(epoch FROM
             (statement_timestamp() - coalesce(e.created_at,t.created_at)))*1000))::bigint
    FROM turns t LEFT JOIN turn_events e ON
        (e.tenant_id,e.turn_id,e.event_id) = (t.tenant_id,t.turn_id,t.event_seq)
    WHERE t.tenant_id=%s AND t.status IN ('queued','running','needs_input','reconciling')
    LIMIT 21"""
UNSETTLED = """
    SELECT status, greatest(0, floor(extract(epoch FROM (statement_timestamp()-updated_at))*1000))::bigint
    FROM operations
    WHERE tenant_id=%s AND status IN ('dispatching','unknown')
    ORDER BY updated_at LIMIT 21"""
MODEL = """
    SELECT status, greatest(0, floor(extract(epoch FROM (statement_timestamp()-started_at))*1000))::bigint
    FROM inference_attempts
    WHERE tenant_id=%s AND status IN ('issued','unknown') LIMIT 2"""


def workload(pool, owners):
    """Return aggregate warnings only. No new role, connection pool, warehouse read or DB write."""
    permitted = load_owners()
    if pool.name not in ("k_api", "k_worker") or (
        owners != permitted if permitted else not 1 <= len(owners) <= 3
    ):
        raise ValueError("unexpected_scope")
    counts, ages = Counter(), Counter()
    for tenant, user in owners:
        with transaction(pool) as db:
            db.execute("SET LOCAL statement_timeout='300ms'")
            db.execute("SET LOCAL lock_timeout='75ms'")
            try:
                actor = bind(db, tenant, user, datetime.max.replace(tzinfo=UTC))
                require(actor, "listTurns")
            except Problem as exc:
                if exc.status != 403:
                    raise
                counts["inaccessible"] += 1
                continue
            for state, stale, elapsed in db.execute(ACTIVE, (tenant,)):
                counts[state] += 1
                if stale:
                    counts["stale_lease"] += 1
                ages[state] = max(ages[state], elapsed)
            for state, elapsed in db.execute(UNSETTLED, (tenant,)):
                counts[state] += 1
                ages[state] = max(ages[state], elapsed)
            if pool.name == "k_worker":
                for state, elapsed in db.execute(MODEL, (tenant,)):
                    key = "model_" + state
                    counts[key] += 1
                    ages[key] = max(ages[key], elapsed)
    return workload_report(counts, ages)


def workload_report(counts, ages):
    alerts = []
    active = sum(counts[k] for k in ("queued", "running", "needs_input", "reconciling"))
    if counts["inaccessible"]:
        alerts.append("partial_scope")
    if active >= 16 or ages["queued"] >= 5000:
        alerts.append("queue_pressure")
    if counts["stale_lease"]:
        alerts.append("lease_expired")
    # A dead sender can leave the attempt issued. The next worker takes a
    # reconciliation lease before the attempt has a terminal disposition.
    # The API can see the turn even when it cannot inspect private attempts.
    if counts["reconciling"] or counts["unknown"] or counts["model_unknown"]:
        alerts.append("reconcile")
    if max(ages[k] for k in ("unknown", "dispatching", "model_unknown", "model_issued")) >= 120000:
        alerts.append("operator_required")
    return dict(counts=dict(counts), oldest_ms=dict(ages), alerts=alerts)


def lookup(command: bytes):
    if command == b"summary\n":
        return None
    if len(command) == 37 and command[-1:] == b"\n":
        request_id = UUID(command[:-1].decode("ascii"))
        if request_id.version == 4 and (str(request_id) + "\n").encode() == command:
            return request_id
    raise ValueError("invalid_lookup")


def same_user(sock):
    _, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid():
        raise PermissionError("private_observer")


async def receive(reader):
    # The client half-closes. A short read is not proof of end of request.
    try:
        await reader.readexactly(38)
    except asyncio.IncompleteReadError as exc:
        return lookup(exc.partial)
    raise ValueError("oversize_request")


@asynccontextmanager
async def observe(role, pool, owners, mode):
    enabled = os.environ.get("KESTREL_OBSERVE", "off")
    if enabled == "off":
        yield None
        return
    if enabled != "local" or mode not in ("mock", "remote-unavailable", "paired-qa"):
        raise ValueError("invalid_monitor")
    require_runtime(USERS[role])
    traces = Observations()
    lock = asyncio.Lock()

    async def report(reader, writer):
        try:
            same_user(writer.get_extra_info("socket"))
            if lock.locked():
                return
            async with lock:
                async with asyncio.timeout(1):
                    selector = await receive(reader)
                snapshot = traces.report(selector)
                # Operator observation failures must never trigger a workflow retry.
                try:
                    work = await asyncio.to_thread(workload, pool, owners)
                except Exception:
                    work = {"alerts": ["snapshot_unavailable"]}
                data = encode(dict(service=role, mode=mode, events=snapshot, work=work), CAP)
            async with asyncio.timeout(1):
                writer.write(data)
                await writer.drain()
        except (TimeoutError, OSError, ValueError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_unix_server(report, path=SOCKET, backlog=2, limit=64)
    SOCKET.chmod(0o600)
    async with server:
        yield traces


def read(command):
    role = next((name for name, uid in USERS.items() if uid == os.getuid()), None)
    if role is None or os.environ.get("KESTREL_OBSERVE") != "local":
        raise PermissionError
    require_runtime(USERS[role])
    info = SOCKET.lstat()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError
    lookup(command)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(6)
        sock.connect(str(SOCKET))
        same_user(sock)
        sock.sendall(command)
        sock.shutdown(socket.SHUT_WR)
        with sock.makefile("rb") as stream:
            report = decode(stream.read(CAP + 1), CAP)
    if report["service"] != role:
        raise ValueError("wrong_server")
    return report


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["summary"]:
            command = b"summary\n"
        elif sys.argv[1:] == ["match"]:
            command = sys.stdin.buffer.read(38)
            if lookup(command) is None:
                raise ValueError
        else:
            raise ValueError
        print(encode(read(command), CAP).decode())
    except Exception:
        raise SystemExit("Observation unavailable") from None
