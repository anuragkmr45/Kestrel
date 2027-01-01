"""One LISTEN connection per process. Notification loss is repaired by a bounded ledger read."""

import asyncio
from contextlib import suppress

import psycopg

from ..http.contract import WORKFLOW
from ..http.routes import Call, Problem
from ..store import scoped, service_socket
from . import access
from .pages import instant

TERMINAL = frozenset(WORKFLOW["terminal"])


class Streams:
    def __init__(self, pool, results=None):
        self.pool = pool
        self.results = results
        self.watching: set[asyncio.Event] = set()
        self.listener = None
        self.heartbeat = 5.0
        self.retry_at = 0.0
        self.wakes = 0

    def wake(self):
        for waiting in self.watching:
            waiting.set()

    async def wait_for_progress(self, signal):
        """Group empty wakeups. An event in the ledger is never delayed on replay."""
        loop = asyncio.get_running_loop()
        # NOTIFY deliberately carries no identity. A burst of writes to one
        # turn should not consume every DB slot rechecking unrelated idle
        # turns. Bound the delay and never restart it on further notifications.
        delay = min(self.heartbeat, 0.20, 0.015 * max(0, len(self.watching) - 1))
        earliest = loop.time() + delay
        await asyncio.wait_for(signal.wait(), timeout=self.heartbeat)
        if (left := earliest - loop.time()) > 0:
            await asyncio.sleep(left)

    async def listen(self):
        try:
            async with await psycopg.AsyncConnection.connect(
                host=str(service_socket("k_api")),
                port=54717,
                dbname="kestrel_control",
                user="k_api",
                application_name="kestrel-notify",
                autocommit=True,
                connect_timeout=2,
            ) as conn:
                await conn.execute("LISTEN kestrel_progress")
                self.wake()  # close the gap between snapshot and LISTEN
                async for _ in conn.notifies():
                    self.wakes += 1
                    self.wake()
        except psycopg.Error:
            # Already-connected clients re-check on heartbeat. A new subscriber restarts LISTEN.
            self.retry_at = asyncio.get_running_loop().time() + self.heartbeat
            self.wake()

    def read(self, call: Call, after: int):
        # Read only stage metadata. Recheck grants before each event. Never buffer a second event across a yield.
        with scoped(self.pool, call.principal, call.operation) as c:
            rows = c.execute(
                f"""SELECT t.status,t.event_seq,
                    EXISTS(SELECT FROM ({access.CITATIONS}) refs WHERE refs.id IS NOT NULL),
                    e.event_id,e.status,e.stage,e.created_at
                FROM turns t LEFT JOIN LATERAL (
                   SELECT event_id,status,stage,created_at FROM turn_events
                   WHERE tenant_id=t.tenant_id AND turn_id=t.turn_id AND event_id>%s
                   ORDER BY event_id LIMIT 1
                ) e ON true WHERE t.tenant_id=%s AND t.turn_id=%s AND {access.VISIBLE}
                ORDER BY e.event_id""",
                (after, call.principal.tenant_id, call.args["turn_id"]),
            ).fetchall()
            if not rows:
                raise Problem(404, "not_found")
            status, last, cited = rows[0][:3]
            if after > last:
                raise Problem(409, "event_ahead")
            events = []
            for _, _, _, seq, phase, stage, created in rows:
                if seq is None and after == last:
                    break
                if seq != after + len(events) + 1:
                    raise Problem(410, "event_window_expired")
                events.append(
                    dict(
                        turn_id=call.args["turn_id"],
                        event_id=seq,
                        status=phase,
                        stage=stage,
                        occurred_at=instant(created),
                    )
                )
        # The authorized snapshot already tells us whether there is anything
        # to check at the warehouse. Do not reopen a second control transaction
        # just to discover an empty set on every idle notification.
        if self.results and cited:
            self.results.check(call, call.args["turn_id"])
        return events, status in TERMINAL and last == after + len(events)

    async def open(self, call: Call):
        after = call.args.get("last_event_id", 0)
        # Check access and cursor errors before sending HTTP headers.
        first, done = await asyncio.to_thread(self.read, call, after)
        if done and not first:
            return None
        if len(self.watching) >= 20:
            raise Problem(429, "admission_limited")
        return self._stream(call, after)

    async def _stream(self, call, after):
        if len(self.watching) >= 20:
            return
        signal = asyncio.Event()
        self.watching.add(signal)
        try:
            while True:
                signal.clear()
                events, done = await asyncio.to_thread(self.read, call, after)
                for event in events:
                    yield event
                    after = event["event_id"]
                if done:
                    return
                if events:
                    continue
                if (
                    self.listener is None or self.listener.done()
                ) and asyncio.get_running_loop().time() >= self.retry_at:
                    self.listener = asyncio.create_task(self.listen())
                try:
                    await self.wait_for_progress(signal)
                except TimeoutError:
                    yield None
        except (Problem, psycopg.Error):
            # After headers the only safe response to revocation or a gap is a closed stream.
            return
        finally:
            self.watching.discard(signal)
            if not self.watching and self.listener is not None:
                worker, self.listener = self.listener, None
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker
