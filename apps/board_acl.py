"""One local, fail-closed grant check for the registered private comparison.

The receiver can request one bit about the existing pair. It never picks a
principal or resource and receives no application cookie or database handle.
"""

import os
import socket
import stat
import struct
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Event, Thread

from apps.board_bi import PERMIT, active, observer
from checks.identities import INDIA, TENANT
from src.kestrel.control.access import evidence, found
from src.kestrel.store import bind, transaction

SOCKET = PERMIT.with_name("access.sock")


def granted(control, warehouse, pair, editing):
    with transaction(control) as c:
        actor = bind(c, TENANT, INDIA, datetime.max.replace(tzinfo=UTC))
        if (
            actor.scope_ref != "india:v1"
            or actor.role != "business_analyst"
            or not actor.allows("view_dashboard")
            or not actor.allows("read_result")
            or (editing and not actor.allows("edit_dashboard"))
        ):
            return False
        ranked, fixed = pair
        (thread,) = found(
            c.execute(
                """SELECT r.thread_id FROM results r JOIN threads h USING(tenant_id,thread_id)
             WHERE r.result_id=%s AND h.archived_at IS NULL
               AND r.manifest#>>'{analysis,cohort,result_id}'=%s""",
                (fixed, str(ranked)),
            ).fetchone()
        )
        evidence(c, thread, ranked)
        evidence(c, thread, fixed)
    keys = {ranked, fixed}
    return warehouse.visible(actor, keys) == keys


def answer(conn, control, warehouse, pair):
    _, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != 1000:
        return False
    conn.settimeout(0.5)
    with conn.makefile("rb") as src:
        action = src.read(7)
    return action in (b"read\n", b"write\n") and granted(control, warehouse, pair, action == b"write\n")


def listen(listener, stop, control, warehouse, pair):
    while not stop.is_set():
        try:
            conn, _ = listener.accept()
        except TimeoutError:
            continue
        with conn:
            try:
                ok = answer(conn, control, warehouse, pair)
            except Exception:
                # A missing, expired, revoked or unobservable receipt is never a grant.
                ok = False
            try:
                conn.sendall(b"ok\n" if ok else b"no\n")
            except OSError:
                pass


@contextmanager
def gate(control, warehouse):
    # The adapter's process lock is already held. One listener and one existing
    # control slot are enough since native reads execute outside control transactions.
    with observer() as meta:
        _, ranked, fixed = active(meta)
    with socket.socket(socket.AF_UNIX) as listener:
        if SOCKET.exists() or SOCKET.is_symlink():
            info = SOCKET.lstat()
            if info.st_uid != 11001 or not stat.S_ISSOCK(info.st_mode):
                raise PermissionError
            SOCKET.unlink()
        listener.bind(str(SOCKET))
        os.chmod(SOCKET, 0o660)
        listener.listen(2)
        listener.settimeout(0.25)
        stop = Event()
        task = Thread(
            target=listen, args=(listener, stop, control, warehouse, (ranked, fixed)), daemon=True
        )
        task.start()
        try:
            yield
        finally:
            stop.set()
            task.join(3)
            SOCKET.unlink(missing_ok=True)
