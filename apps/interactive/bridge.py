"""Foreground worker for one operator attachment. Communicate over private exec pipes only."""

import os
import select
import sys
from datetime import UTC, datetime, timedelta
from uuid import UUID

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from apps.interactive.alias_projection_v5 import bridge_payload as model_payload_v5
from apps.interactive.catalogue import permit, source
from apps.interactive.context import context
from apps.interactive.install import operator_id, profile
from apps.interactive.planning import answer
from apps.interactive.wire import Completion
from src.kestrel.deployment import require_runtime
from src.kestrel.http.contract import decode, encode
from src.kestrel.store import bind, scoped, service_pool, transaction
from warehouse.execution import Cancellation
from warehouse.sales import Warehouse


class Bridge:
    resident = False

    def __init__(self, control, warehouse, frame):
        self.pool = control
        self.warehouse = warehouse
        self.mode = profile()
        permit(
            set(frame) == {"action", "runtime", "until", "mode", "maximum"}
            and frame["action"] == "attach"
            and self.mode == frame["mode"]
            and type(frame["until"]) is int
            and type(frame["maximum"]) is int
            and 1 <= frame["maximum"] <= 10
        )
        self.runtime = UUID(frame["runtime"])
        self.until = datetime.fromtimestamp(frame["until"], UTC)
        self.maximum = frame["maximum"]
        permit(
            self.runtime.version == 4 and 25 < (self.until - datetime.now(UTC)).total_seconds() <= 900
        )
        self.claim = None
        self.count = 0
        self.actor = None
        self.pending = None
        self.pending_snapshot = None
        self.cancel = Cancellation()
        with transaction(control) as c:
            self.owner = operator_id(c)
            actor = bind(c, *self.owner, self.until)
            permit(actor.allows("analyze"))
            c.execute("SELECT pg_advisory_xact_lock(196023,56)")
            self.release = source(warehouse, actor).release
            permit(
                c.execute(
                    "SELECT kestrel.live_attachable(%s,%s)",
                    (self.runtime, self.resident),
                ).fetchone()
                == (True,)
            )
            permit(
                c.execute(
                    """INSERT INTO kestrel.live_sessions
                (tenant_id,owner_id,runtime_id,mode,expires_at,catalogue_id,available)
                VALUES (%s,%s,%s,%s,%s,%s,true) ON CONFLICT(tenant_id,owner_id) DO UPDATE SET
                    runtime_id=excluded.runtime_id,expires_at=excluded.expires_at,
                    seen_at=clock_timestamp(),catalogue_id=excluded.catalogue_id,available=true
                WHERE NOT live_sessions.available AND live_sessions.runtime_id<>excluded.runtime_id
                      AND live_sessions.mode=excluded.mode""",
                    (*self.owner, self.runtime, self.mode, self.until, self.release),
                ).rowcount
                == 1
            )

            self.opened(c)

    def opened(self, c):
        pass

    def room(self):
        return self.count < self.maximum

    def beat(self, c, *, available=True):
        permit(
            c.execute(
                """UPDATE kestrel.live_sessions SET seen_at=clock_timestamp(),available=%s
          WHERE runtime_id=%s AND mode=%s AND expires_at>clock_timestamp() AND available
             AND catalogue_id=%s""",
                (available, self.runtime, self.mode, self.release),
            ).rowcount
            == 1
        )

    def next(self):
        permit(not self.claim and self.room())
        with transaction(self.pool) as c:
            bind(c, *self.owner, self.until)
            self.beat(c)
            with c.cursor(row_factory=dict_row) as cur:
                row = cur.execute(
                    """UPDATE kestrel.live_requests SET phase='preparing'
                   WHERE runtime_id=%s AND phase='queued' AND mode=%s RETURNING *""",
                    (self.runtime, self.mode),
                ).fetchone()
        if not row:
            return {"event": "idle"}
        self.claim = row
        if row["cancel_requested"]:
            return self.skip("cancelled")
        with transaction(self.pool) as c:
            self.actor = bind(c, *self.owner, row["auth_until"])
            permit(
                str(self.actor.policy_revision) == str(row["policy_revision"])
                and row["catalogue_id"] == self.release
                and self.actor.allows("analyze")
            )
        try:
            self.pending = context(self.pool, self.warehouse, self.actor, row)
            payload = self.model_payload()
        except ValueError:
            return self.skip("failed")
        if not self.transition("preparing", "probing"):
            return self.skip("cancelled")
        return {
            "event": "request",
            "correlation": str(row["correlation_id"]),
            "payload": payload,
        }

    def model_payload(self):
        """Serialize only the bounded model view; retain original Mac request and Fragment."""
        permit(self.pending and len(self.pending) == 2)
        request, fragment = self.pending
        envelope = model_payload_v5(request, fragment)
        trusted = getattr(getattr(fragment.access, "release", None), "hex", None)
        if type(trusted) is not str or envelope.expected_snapshot != request.snapshot or trusted != request.snapshot:
            raise ValueError("alias_bridge_snapshot")
        self.pending_snapshot = envelope.expected_snapshot
        return envelope.body.decode("utf-8")

    def transition(self, old, new):
        source(self.warehouse, self.actor, self.claim)
        with scoped(self.pool, self.actor, "createTurn") as c:
            self.beat(c)
            return c.execute(
                """UPDATE kestrel.live_requests SET phase=%s,dispatched=%s
                WHERE command_id=%s AND runtime_id=%s AND phase=%s
                  AND NOT cancel_requested AND deadline>clock_timestamp()+interval '20 seconds'
                RETURNING command_id""",
                (new, new == "generating", self.claim["command_id"], self.runtime, old),
            ).fetchone()

    def status(self):
        source(self.warehouse, self.actor, self.claim)
        with scoped(self.pool, self.actor, "createTurn") as c:
            self.beat(c)
            active = c.execute(
                """SELECT NOT cancel_requested AND deadline>clock_timestamp()
                         FROM kestrel.live_requests WHERE runtime_id=%s AND command_id=%s
                         AND phase='generating'""",
                (self.runtime, self.claim["command_id"]),
            ).fetchone()
        return {"event": "active" if active and active[0] else "cancel"}

    def dispatch(self):
        permit(self.claim and self.pending and self.pending_snapshot == self.pending[0].snapshot
               and self.pending_snapshot == self.pending[1].access.release.hex)
        if not self.transition("probing", "generating"):
            return self.stop("cancelled")
        self.count += 1
        return {"event": "reserved", "attempt": str(self.claim["command_id"])}

    def commit(self, frame):
        permit(
            self.claim
            and self.pending
            and set(frame) == {"action", "correlation", "elapsed_ms", "reply"}
            and type(frame["elapsed_ms"]) is int
            and 0 <= frame["elapsed_ms"] <= 120000
        )
        request, saved = self.pending
        proposal, usage = Completion.read(encode(frame["reply"], 16384), request)
        key = self.claim["command_id"]
        with transaction(self.pool) as c:
            bind(c, *self.owner, self.until)
            marker = c.execute(
                """UPDATE kestrel.live_requests SET accounted=true,
                input_tokens=%s,output_tokens=%s,model_ms=%s
                WHERE command_id=%s AND phase='generating' AND runtime_id=%s AND NOT accounted
                RETURNING cancel_requested""",
                (usage.prompt_tokens, usage.completion_tokens, frame["elapsed_ms"], key, self.runtime),
            ).fetchone()
            permit(marker)
        if marker[0]:
            return self.stop("cancelled")
        with scoped(self.pool, self.actor, "createTurn") as c:
            self.beat(c)
            ok = c.execute(
                """UPDATE kestrel.live_requests SET phase='executing'
                WHERE command_id=%s AND runtime_id=%s AND phase='generating' AND accounted
                  AND NOT cancel_requested AND deadline>clock_timestamp()""",
                (key, self.runtime),
            ).rowcount
        if not ok:
            return self.stop("cancelled")
        # A context change invalidates even an otherwise valid model reply.
        current = context(self.pool, self.warehouse, self.actor, self.claim)
        permit(current == self.pending and self.pending_snapshot == request.snapshot
               and self.pending_snapshot == current[1].access.release.hex)
        result = answer(
            proposal,
            request,
            saved,
            self.warehouse,
            self.actor,
            scope=self.claim["scope_version"],
            cancel=self.cancel,
        )
        source(self.warehouse, self.actor, self.claim)
        with scoped(self.pool, self.actor, "createTurn") as c:
            self.beat(c, available=self.room())
            ok = c.execute(
                """UPDATE kestrel.live_requests SET phase=%s,message=%s,result=%s,hold_code=%s,
              finished_at=clock_timestamp() WHERE command_id=%s AND runtime_id=%s AND phase='executing'
              AND accounted AND NOT cancel_requested AND deadline>clock_timestamp()""",
                (
                    result.phase,
                    result.message,
                    Jsonb(result.result) if result.result else None,
                    result.hold_code,
                    key,
                    self.runtime,
                ),
            ).rowcount
        if not ok:
            return self.stop("cancelled")
        self.clear()
        return {
            "event": "done",
            "phase": result.phase,
            "input": usage.prompt_tokens,
            "output": usage.completion_tokens,
        }

    def clear(self):
        self.pending = None
        self.pending_snapshot = None
        self.actor = None
        self.claim = None

    def skip(self, phase):
        permit(self.claim and not self.claim["dispatched"] and self.claim["phase"] == "preparing")
        message = (
            "The question and available schema could not fit a verified model request. "
            "Select one data source or narrow the question. Nothing was sent to the model."
        )
        stopped = self.stop(phase, hint=message)
        permit(stopped["phase"] == phase)
        return {"event": "skipped", "phase": phase}

    def stop(self, phase, *, hint=None):
        with transaction(self.pool) as c:
            bind(c, *self.owner, datetime.now(UTC) + timedelta(seconds=5))
            item = c.execute(
                """UPDATE kestrel.live_requests SET
                   phase=CASE WHEN dispatched AND NOT accounted THEN 'unknown' ELSE %s END,
                   message=CASE WHEN dispatched AND NOT accounted THEN
                       'Inference stopped without confirmation. Do not repeat this request.'
                       WHEN cancel_requested THEN 'Cancelled. Your prior analysis is unchanged.'
                       ELSE COALESCE(%s, 'The live request could not be verified. Check your connection and session.') END,
                   finished_at=clock_timestamp()
                   WHERE runtime_id=%s AND command_id=%s AND finished_at IS NULL RETURNING phase""",
                (phase, hint, self.runtime, self.claim["command_id"]),
            ).fetchone()
        self.clear()
        return {"event": "done", "phase": item[0] if item else "failed"}

    def close(self):
        with transaction(self.pool) as c:
            bind(c, *self.owner, datetime.now(UTC) + timedelta(seconds=5))
            c.execute("SELECT pg_advisory_xact_lock(196023,56)")
            c.execute(
                "UPDATE kestrel.live_sessions SET available=false WHERE runtime_id=%s", (self.runtime,)
            )
            c.execute(
                """UPDATE kestrel.live_requests SET phase='failed',finished_at=clock_timestamp(),
                message='The supervised session has ended.' WHERE runtime_id=%s AND phase='queued'""",
                (self.runtime,),
            )
            return self.retirement(c)

    def retirement(self, c):
        rows = c.execute(
            """SELECT correlation_id,command_id,phase,accounted,input_tokens,output_tokens
                FROM kestrel.live_requests WHERE runtime_id=%s AND dispatched
                ORDER BY admitted_at,position LIMIT 11""",
            (self.runtime,),
        ).fetchall()
        return {
            "event": "retired",
            "receipts": [[str(k), str(command), s, ok, i, o] for k, command, s, ok, i, o in rows],
        }

    def step(self, frame):
        permit(type(frame) is dict)
        if frame == {"action": "waiting_proof"}:
            permit(
                not self.claim
                and self.count == 1
                and self.maximum == 2
                and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-proof-")
            )
            return {"event": "paused"}
        if frame in ({"action": "pause_proof"}, {"action": "resume_proof"}):
            permit(
                not self.claim
                and self.count == 1
                and self.maximum == 2
                and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-proof-")
            )
            on = frame["action"] == "resume_proof"
            with transaction(self.pool) as c:
                bind(c, *self.owner, self.until)
                c.execute("SELECT pg_advisory_xact_lock(196023,56)")
                permit(
                    not c.execute(
                        "SELECT 1 FROM kestrel.live_requests WHERE finished_at IS NULL LIMIT 1"
                    ).fetchone()
                )
                permit(
                    c.execute(
                        """UPDATE kestrel.live_sessions SET available=%s,seen_at=clock_timestamp()
                    WHERE runtime_id=%s AND available<>%s AND expires_at>clock_timestamp()+interval '25 seconds'
                    AND catalogue_id=%s""",
                        (on, self.runtime, on, self.release),
                    ).rowcount
                    == 1
                )
            return {"event": "resumed" if on else "paused"}
        if frame == {"action": "next"}:
            return self.next()
        permit(self.claim and frame.get("correlation") == str(self.claim["correlation_id"]))
        if frame["action"] == "status" and len(frame) == 2:
            return self.status()
        if frame["action"] == "dispatch" and len(frame) == 2:
            return self.dispatch()
        if frame["action"] == "commit":
            return self.commit(frame)
        raise ValueError("unexpected_frame")


def read(seconds):
    permit(select.select([sys.stdin], [], [], max(0, min(35, seconds)))[0])
    data = sys.stdin.buffer.readline(65537)
    permit(0 < len(data) <= 65536 and data.endswith(b"\n"))
    return decode(data)


def send(item):
    sys.stdout.buffer.write(encode(item) + b"\n")
    sys.stdout.buffer.flush()


def run():
    require_runtime(11002)
    with service_pool("k_worker", size=2) as control, service_pool("k_executor") as readers:
        initial = read(15)
        if initial.get("action") == "resident":
            from apps.interactive.resident import Resident

            bridge = Resident(control, Warehouse(readers), initial)
        else:
            bridge = Bridge(control, Warehouse(readers), initial)
        try:
            send({"event": "attached"})
            while True:
                frame = read((bridge.until - datetime.now(UTC)).total_seconds())
                if frame.get("action") == "retire" and initial["action"] == "resident":
                    bridge.finish(frame)
                    break
                if frame == {"action": "close"}:
                    permit(bridge.claim is None)
                    break
                send(bridge.step(frame))
        finally:
            if bridge.claim:
                bridge.stop("failed")
            summary = bridge.close()
        send(summary)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        run()
    except Exception:  # noqa: BLE001 - never send private worker diagnostics to the operator.
        raise SystemExit(1) from None
