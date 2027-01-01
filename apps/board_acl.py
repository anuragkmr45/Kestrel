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
from threading import Event, Lock, Thread

from apps.board_bi import PERMIT, active, observer
from checks.identities import INDIA, TENANT
from src.kestrel.control.access import evidence, found
from src.kestrel.store import bind, transaction

SOCKET = PERMIT.with_name("access.sock")


class WriteWindow:
    """The adapter is single-writer. The receiver never supplies an operation ID."""

    def __init__(self):
        self._lock = Lock()
        self._pending = None

    @contextmanager
    def issuing(self, check):
        with self._lock:
            if self._pending is not None or not callable(check):
                raise PermissionError
            self._pending = (check,)
        try:
            yield
        finally:
            with self._lock:
                self._pending = None

    def current(self):
        with self._lock:
            active = self._pending
        # Never retain the mutex across database I/O or let a delayed
        # decision authorize a later issue. The receiver still checks its
        # exact-body permit and consumes the marker in the BI database.
        if active is None or active[0]() is not True:
            return False
        with self._lock:
            return self._pending is active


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


def answer(conn, control, warehouse, pair, window):
    _, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != 1000:
        return False
    conn.settimeout(0.5)
    with conn.makefile("rb") as src:
        action = src.read(7)
    writing = action == b"write\n"
    return (
        action in (b"read\n", b"write\n")
        and granted(control, warehouse, pair, writing)
        and (not writing or window.current())
    )


def listen(listener, stop, control, warehouse, pair, window):
    while not stop.is_set():
        try:
            conn, _ = listener.accept()
        except TimeoutError:
            continue
        with conn:
            try:
                ok = answer(conn, control, warehouse, pair, window)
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
        window = WriteWindow()
        task = Thread(
            target=listen,
            args=(listener, stop, control, warehouse, (ranked, fixed), window),
            daemon=True,
        )
        task.start()
        try:
            yield window
        finally:
            stop.set()
            task.join(3)
            SOCKET.unlink(missing_ok=True)
