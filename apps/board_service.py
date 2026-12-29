"""Private, single-writer K29 adapter. The caller can supply no BI payload or SQL."""

import fcntl
import os
import signal
import socket
import stat
import struct
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from apps.board_acl import gate
from apps.board_bi import PERMIT, Native, active, observer
from checks.bi_visibility import Unverified
from checks.identities import INDIA, TENANT
from src.kestrel.adapters.board_socket import SOCKET, Call, mode
from src.kestrel.adapters.layout import request
from src.kestrel.control.dashboards import compare, manifests
from src.kestrel.deployment import require_runtime
from src.kestrel.domain.dashboard import STEPS, Conflict, Pending
from src.kestrel.http.routes import Problem
from src.kestrel.store import bind, service_pool, transaction
from src.kestrel.worker.revisions import Journal
from warehouse.sales import Warehouse


def read_request(uid, data):
    if uid not in (11001, 11002) or len(data) > 1024 or not data.endswith(b"\n"):
        raise PermissionError
    call = Call.model_validate_json(data)
    if (
        (uid != 11002 and call.verb not in ("binding", "verify"))
        or (call.verb == "binding") != (call.marker is None)
        or (call.verb == "issue") != (call.lease is not None)
    ):
        raise PermissionError
    return call


def inspect(control, uid, call):
    """Reconstruct the intent under RLS. Never hold database locks over a BI request."""
    with transaction(control) as c:
        actor = bind(c, TENANT, INDIA, datetime.max.replace(tzinfo=UTC))
        if (
            actor.policy_revision != str(call.policy)
            or actor.scope_ref != "india:v1"
            or actor.role != "business_analyst"
            or not actor.allows("read_result")
            or not actor.allows("view_dashboard")
        ):
            raise PermissionError
        if call.verb == "binding":
            return actor, None, None
        row = c.execute(
            """SELECT t.turn_id,t.thread_id,t.status,
           t.lease_token=%s AND t.lease_until>clock_timestamp() AND t.deadline_at>clock_timestamp()
           AND t.cancel_requested_at IS NULL AND t.status='running' AND o.status='dispatching'
           AND kestrel.current_sales_evidence(t.catalogue_id),
           kestrel.sales_evidence(t.catalogue_id)
           FROM operations o JOIN turns t USING(tenant_id,thread_id,turn_id)
           JOIN threads h USING(tenant_id,thread_id)
           WHERE o.operation_id=%s AND t.admitted_policy=%s AND t.admitted_scope=%s
           AND h.archived_at IS NULL""",
            (call.lease, call.marker, actor.policy_revision, actor.scope_ref),
        ).fetchone()
        if not row:
            raise PermissionError
        turn, thread, status, can_send, readable = row
        log = Journal.read(c, turn)
        if call.verb == "verify":
            if (
                tuple(log.completed) != STEPS
                or log.completed["layout"].intent.marker != call.marker
                or (uid == 11001 and status != "succeeded")
                or status not in ("succeeded", "running")
                or readable is not True
            ):
                raise PermissionError
        elif (
            not actor.allows("edit_dashboard")
            or not log.pending
            or log.pending.marker != call.marker
            or (call.verb == "issue" and can_send is not True)
        ):
            raise PermissionError
        spec = log.spec
        return actor, log, manifests(c, thread, spec.cohort, spec.result)


def dispatch(control, warehouse, native, uid, call, window):
    actor, log, pages = inspect(control, uid, call)
    with observer() as meta:
        link, ranked, fixed = active(meta)
        if log is None:
            return link
        spec = log.spec
        if (link, ranked, fixed) != (spec.binding, spec.cohort, spec.result):
            raise PermissionError
        saved = compare(warehouse, actor, ranked, fixed, pages)
        native.sessions(link)
        if inspect(control, uid, call) != (actor, log, pages) or active(meta) != (link, ranked, fixed):
            raise PermissionError
        saved.current()
        if call.verb == "issue":
            intent = log.pending
            wire = request(spec, intent.step, intent.marker, log.completed)
            if wire.digest != intent.wire:
                raise PermissionError
            if not intent.read:
                # Re-bind the exact lease and pin at the receiver's permission
                # check, after preparing the request and before consuming it.
                def current():
                    return inspect(control, uid, call) == (actor, log, pages)

                with window.issuing(current):
                    native.issue(intent, log.completed, wire)
        elif call.verb == "observe":
            return native.observe(meta, log.pending, log.completed, saved)
        elif call.verb == "verify":
            native.verify(meta, log.completed, saved)
            if active(meta) != (link, ranked, fixed):
                raise PermissionError
        else:
            raise PermissionError


def process(conn, control, warehouse, native, window):
    _, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    conn.settimeout(2)
    with conn.makefile("rb") as f:
        raw = f.readline(1025)
    if raw == b"ping\n" and uid == 11001:
        return b"ok\n"
    try:
        call = read_request(uid, raw)
        answer = dispatch(control, warehouse, native, uid, call, window)
        return (answer.model_dump_json() if answer is not None else "ok").encode() + b"\n"
    except (PermissionError, ValidationError):
        return b"denied\n"
    except Problem as exc:
        return b"denied\n" if exc.status in (401, 403, 404) else b"pending\n"
    except Conflict:
        return b"conflict\n"
    except Pending:
        return b"pending\n"
    except Exception as exc:
        native.close()
        # Fixed type, adapter locations and local codes only. Never print a remote exception body.
        trace = exc.__traceback__
        while trace.tb_next:
            trace = trace.tb_next
        print(
            "Private BI unavailable",
            type(exc).__name__,
            Path(trace.tb_frame.f_code.co_filename).name,
            trace.tb_lineno,
            str(exc) if isinstance(exc, Unverified) else "",
            file=sys.stderr,
        )
        return b"pending\n"


def serve():
    os.umask(0o077)
    stopped = False

    def halt(*_):
        nonlocal stopped
        stopped = True

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, halt)
    with (
        open(SOCKET.with_suffix(".lock"), "a") as lock,
        socket.socket(socket.AF_UNIX) as listener,
        closing(Native()) as native,
        service_pool("k_api", size=1) as control,
        service_pool("k_results", size=1) as results,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if SOCKET.exists() or SOCKET.is_symlink():
            info = SOCKET.lstat()
            if info.st_uid != 11001 or not stat.S_ISSOCK(info.st_mode):
                raise PermissionError
            SOCKET.unlink()
        for path in (PERMIT, PERMIT.with_suffix(".new")):
            path.unlink(missing_ok=True)
        listener.bind(str(SOCKET))
        os.chown(SOCKET, -1, 11002)
        os.chmod(SOCKET, 0o660)
        listener.settimeout(0.5)
        listener.listen(8)
        warehouse = Warehouse(results)
        try:
            with gate(control, warehouse) as window:
                while not stopped:
                    try:
                        conn, _ = listener.accept()
                    except TimeoutError:
                        continue
                    with conn:
                        try:
                            conn.sendall(process(conn, control, warehouse, native, window))
                        except OSError:
                            pass
        finally:
            SOCKET.unlink(missing_ok=True)


def main():
    require_runtime(11001)
    if mode() is None:
        raise RuntimeError("Private QA only")
    if sys.argv[1:] == ["health"]:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(3)
            conn.connect(str(SOCKET))
            conn.sendall(b"ping\n")
            if conn.recv(8) != b"ok\n":
                raise RuntimeError("Adapter unavailable")
    elif not sys.argv[1:]:
        serve()
    else:
        raise ValueError("Unknown mode")


if __name__ == "__main__":
    main()
