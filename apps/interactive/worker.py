"""Private worker container. No model client, network, database credentials or listener.

The approved foreground bridge owns execution while attached. This process
keeps readiness and fences abandoned claims, never dispatching or retrying.
"""

import os
import signal
import time
from datetime import UTC, datetime, timedelta
from threading import Event

import psycopg

from apps.health import PULSE
from apps.interactive.install import operator_id, profile
from apps.runtime import connected
from src.kestrel.deployment import require_runtime
from src.kestrel.http.routes import Problem
from src.kestrel.store import bind, service_pool, transaction


def retire_lost(pool):
    with transaction(pool) as c:
        bind(c, *operator_id(c), datetime.now(UTC) + timedelta(seconds=5))
        c.execute("""UPDATE kestrel.live_sessions SET available=false
                     WHERE available AND (expires_at<=clock_timestamp()
                      OR seen_at<clock_timestamp()-interval '45 seconds')""")
        c.execute("""UPDATE kestrel.live_requests SET
               phase=CASE WHEN dispatched AND NOT accounted THEN 'unknown' ELSE 'failed' END,
               message=CASE WHEN dispatched AND NOT accounted
                THEN 'Connection interrupted. Generation is unresolved. Do not repeat this request.'
                ELSE 'This request expired. The last verified analysis is unchanged.' END,
               finished_at=clock_timestamp()
             WHERE finished_at IS NULL AND deadline < clock_timestamp() - interval '5 seconds'""")


def serve():
    require_runtime(11002)
    profile()
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    with service_pool("k_worker", size=1) as control, service_pool("k_executor") as warehouse:
        while not stop.is_set():
            try:
                if not connected(control, warehouse):
                    raise RuntimeError("Unavailable stores")
                retire_lost(control)
                PULSE.write_text(str(time.monotonic()))
            except (OSError, RuntimeError, psycopg.Error, Problem):
                PULSE.unlink(missing_ok=True)
            stop.wait(5)
    PULSE.unlink(missing_ok=True)


if __name__ == "__main__":
    os.umask(0o077)
    serve()
