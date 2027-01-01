"""Private interactive service attachment. The absolute deadline never follows a leaf."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import monotonic

from apps.interactive.bridge import Bridge
from apps.interactive.catalogue import permit, source
from apps.interactive.wire import SettledRejection, receipt_bytes
from src.kestrel.store import bind, scoped, transaction


def stamp(text):
    permit(type(text) is str)
    value = datetime.fromisoformat(text)
    permit(value.utcoffset() == timedelta() and value.isoformat() == text)
    return value


class Resident(Bridge):
    resident = True

    def __init__(self, control, warehouse, frame):
        permit(
            set(frame) == {"action", "mode", "runtime", "start", "end", "until", "epoch"}
            and frame["action"] == "resident"
            and type(frame["epoch"]) is int
            and frame["epoch"] >= 1
            and type(frame["until"]) is int
        )
        self.start = stamp(frame["start"])
        self.end = stamp(frame["end"])
        now = datetime.now(UTC)
        permit(
            self.end - self.start == timedelta(hours=6)
            and -30 <= (now - self.start).total_seconds() <= 60
            and frame["until"] <= self.end.timestamp()
        )
        self.epoch = frame["epoch"]
        self.pause = False
        self.close_reason = "interrupted"
        self.limit = monotonic() + min(21600, (self.end - now).total_seconds())
        # Share the private actor binding. Admission in this class is time-based.
        super().__init__(
            control,
            warehouse,
            {
                "action": "attach",
                "runtime": frame["runtime"],
                "mode": frame["mode"],
                "until": frame["until"],
                "maximum": 1,
            },
        )

    def opened(self, c):
        c.execute(
            """INSERT INTO kestrel.live_service
                (tenant_id,owner_id,runtime_id,started_at,ends_at,epoch,state)
                VALUES(%s,%s,%s,%s,%s,%s,'connected')""",
            (*self.owner, self.runtime, self.start, self.end, self.epoch),
        )

    def room(self):
        return not self.pause and monotonic() < self.limit and datetime.now(UTC) < self.until <= self.end

    def beat(self, c, *, available=True):
        permit(self.room())
        super().beat(c, available=available)

    def rotate(self):
        permit(self.room() and not self.claim)
        with transaction(self.pool) as c:
            bind(c, *self.owner, self.until)
            c.execute("SELECT pg_advisory_xact_lock(196023,56)")
            if c.execute(
                "SELECT 1 FROM kestrel.live_requests WHERE finished_at IS NULL LIMIT 1"
            ).fetchone():
                return {"event": "pending"}
            self.beat(c, available=False)
            permit(
                c.execute(
                    """UPDATE kestrel.live_service SET state='rotating',changed_at=clock_timestamp()
                    WHERE runtime_id=%s AND state='connected' AND epoch=%s""",
                    (self.runtime, self.epoch),
                ).rowcount
                == 1
            )
        self.pause = True
        return {"event": "drained"}

    def renew(self, frame):
        permit(
            self.pause
            and not self.claim
            and monotonic() < self.limit
            and set(frame) == {"action", "epoch", "until", "runtime"}
            and type(frame["epoch"]) is int
            and frame["epoch"] == self.epoch + 1
            and type(frame["until"]) is int
            and frame["runtime"] == str(self.runtime)
        )
        fresh = datetime.fromtimestamp(frame["until"], UTC)
        now = datetime.now(UTC)
        permit(now < self.until < fresh <= self.end and 25 < (fresh - now).total_seconds() <= 900)
        with transaction(self.pool) as c:
            actor = bind(c, *self.owner, fresh)
            permit(actor.allows("analyze") and source(self.warehouse, actor).release == self.release)
            c.execute("SELECT pg_advisory_xact_lock(196023,56)")
            permit(
                c.execute(
                    """UPDATE kestrel.live_service SET state='connected',
                    epoch=epoch+1,changed_at=clock_timestamp()
                    WHERE runtime_id=%s AND state='rotating' AND epoch=%s AND ends_at=%s
                    AND changed_at>clock_timestamp()-interval '48 seconds'""",
                    (self.runtime, self.epoch, self.end),
                ).rowcount
                == 1
            )
            permit(
                c.execute(
                    """UPDATE kestrel.live_sessions SET available=true,seen_at=clock_timestamp(),
                    expires_at=%s WHERE runtime_id=%s AND NOT available AND catalogue_id=%s
                    AND expires_at>clock_timestamp()""",
                    (fresh, self.runtime, self.release),
                ).rowcount
                == 1
            )
        self.until = fresh
        self.epoch += 1
        self.pause = False
        return {"event": "renewed"}

    def step(self, frame):
        if frame == {"action": "drain"}:
            return self.rotate()
        if frame.get("action") == "renew":
            return self.renew(frame)
        if self.pause and frame == {"action": "paused"}:
            permit(monotonic() < self.limit and datetime.now(UTC) < self.until)
            return {"event": "paused"}
        permit(self.room())
        return super().step(frame)

    def commit(self, frame):
        reply = frame.get("reply")
        if type(reply) is not dict or reply.get("status") != "rejected":
            return super().commit(frame)
        # Only the resident operator can confirm this receipt, after the idle
        # transcript agrees. Never route rejected output through the planner.
        permit(
            self.room()
            and self.claim
            and self.pending
            and set(frame) == {"action", "correlation", "elapsed_ms", "reply"}
            and type(frame["elapsed_ms"]) is int
            and 0 <= frame["elapsed_ms"] <= 120000
            and frame["correlation"] == str(self.claim["correlation_id"])
        )
        usage = SettledRejection.read(reply, self.pending[0]).usage
        source(self.warehouse, self.actor, self.claim)
        with scoped(self.pool, self.actor, "createTurn") as c:
            self.beat(c)
            permit(
                c.execute(
                    """UPDATE kestrel.live_requests SET phase='failed',model_rejected=true,
                    accounted=true,input_tokens=%s,output_tokens=%s,model_ms=%s,
                    message='The AI could not produce a valid analysis. No analytical query ran. Your previous result is unchanged.',
                    finished_at=clock_timestamp()
                    WHERE command_id=%s AND correlation_id=%s AND runtime_id=%s
                    AND phase='generating' AND dispatched AND NOT accounted
                    AND NOT cancel_requested AND deadline>clock_timestamp()""",
                    (
                        usage.prompt_tokens,
                        usage.completion_tokens,
                        frame["elapsed_ms"],
                        self.claim["command_id"],
                        self.claim["correlation_id"],
                        self.runtime,
                    ),
                ).rowcount
                == 1
            )
        self.clear()
        return {
            "event": "done",
            "phase": "rejected",
            "input": usage.prompt_tokens,
            "output": usage.completion_tokens,
        }

    def finish(self, frame):
        permit(
            not self.claim
            and set(frame) == {"action", "reason"}
            and frame["reason"] in {"expired", "withdrawn", "unsettled", "interrupted"}
        )
        if frame["reason"] == "expired":
            permit(self.end - datetime.now(UTC) <= timedelta(seconds=8) or self.limit - monotonic() <= 8)
        self.close_reason = frame["reason"]

    def retirement(self, c):
        digest = sha256()
        issued = complete = 0
        with c.cursor(name="settled_service_calls") as rows:
            rows.itersize = 32
            rows.execute(
                """SELECT correlation_id,accounted,model_rejected FROM kestrel.live_requests
                    WHERE runtime_id=%s AND dispatched ORDER BY admitted_at,position""",
                (self.runtime,),
            )
            for correlation, accounted, rejected in rows:
                issued += 1
                if accounted:
                    complete += 1
                    digest.update(receipt_bytes(str(correlation), rejected=rejected))
        reason = self.close_reason if issued == complete else "unsettled"
        permit(
            c.execute(
                """UPDATE kestrel.live_service SET state=%s,changed_at=clock_timestamp()
                    WHERE runtime_id=%s AND state IN ('connected','rotating')""",
                (reason, self.runtime),
            ).rowcount
            == 1
        )
        return {
            "event": "retired",
            "reason": reason,
            "dispatched": issued,
            "accounted": complete,
            "pairs_sha256": digest.hexdigest(),
        }
