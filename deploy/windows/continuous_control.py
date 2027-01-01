"""I06 continuous-run. Control metadata only, carried inside the pinned operator stream."""
from datetime import UTC, datetime
from hashlib import sha256
from math import isfinite
from time import monotonic, time

from . import dynamic_plan, fixture, private_record, trace
from .gpu_kit import require

SECONDS = 6 * 60 * 60
PREPARE = 20 * 60
HEARTBEAT = 60
MAX_LINE = 32768
# Existing protected operator thresholds. This readout grants no authority.
ACTIVATION_RESERVE = 705
SUPERVISOR_MARGIN = 35
CSR_LABEL = b"CERTIFICATE REQUEST"
PROOF = ("browser", "sql", "follow_up", "reopened")
FIELDS = {"issue": {"bundle", "utc"}, "ping": set(), "revoke": set(),
          "commit": {*PROOF, "successes", "pairs_sha256"}}


def utc(seconds):
    return datetime.fromtimestamp(seconds, UTC).isoformat()


def timestamp(value):
    require(type(value) is str and len(value) <= 32, "utc")
    stamp = datetime.fromisoformat(value)
    require(stamp.tzinfo == UTC and stamp.isoformat() == value, "utc")
    return stamp.timestamp()


def setup_budget(requested_utc, *, wall=time):
    """Report the earlier strict arm cutoff without altering a lease or rule."""
    requested = timestamp(requested_utc)
    now = wall()
    require(type(now) in (int, float) and isfinite(now) and now >= requested, "setup_clock")
    end = requested + PREPARE
    arm_before = end - ACTIVATION_RESERVE - SUPERVISOR_MARGIN
    return dict(setup_end=utc(end), activate_before=utc(arm_before),
                remaining_seconds=end - now, activation_remaining_seconds=arm_before - now,
                ready=now < arm_before)


def frame(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_LINE and raw.endswith(b"\n")
            and raw.count(b"\n") == 1 and b"\r" not in raw, "control_line")
    msg = fixture.decode(raw, MAX_LINE)
    op = msg.get("op")
    require(type(op) is str and op in FIELDS and set(msg) == FIELDS[op] | {"op", "epoch"}
            and type(msg["epoch"]) is int, "control_fields")
    return msg


def encode(msg):
    raw = fixture.encode(msg) + b"\n"
    require(len(raw) <= MAX_LINE and raw.count(b"\n") == 1, "control_length")
    return raw


class Lease:
    """One bounded verification phase, then at most one jointly attested six-hour interval."""

    def __init__(self, run, requested, *, wall=time, clock=monotonic):
        self.run_id = private_record.external_id(run)
        self.wall, self.clock = wall, clock
        self.origin, self.tick = wall(), clock()
        require(0 <= self.origin - requested < PREPARE, "stale_permission")
        self.end = requested + PREPARE
        self.deadline = self.tick + (self.end - self.origin)
        self.start = None
        self.epoch = self.health = self.dispatches = self.successes = 0
        self.pairs = sha256()
        self.heartbeat = self.tick + HEARTBEAT
        self.until = self.expiry = None
        self.reason = None
        self.confirmed = False

    def open(self, csr):
        self.check()
        require(not self.epoch and not self.confirmed and type(csr) is bytes and 0 < len(csr) <= 4096
                and csr.startswith(b"-----BEGIN %s-----" % CSR_LABEL)
                and csr.strip().endswith(b"-----END %s-----" % CSR_LABEL), "server_enrollment")
        self.confirmed = True
        return dict(op="open", csr=csr.decode("ascii"), run_id=self.run_id,
                    runtime=dict(private_record.pins(), run_id=self.run_id),
                    sampler_sha256=dynamic_plan.MASK, utc=utc(self.wall()))

    def stop(self, reason):
        self.reason = self.reason or reason

    def check(self):
        now, tick = self.wall(), self.clock()
        if now >= self.end or tick >= self.deadline:
            self.stop("expired" if self.start is not None else "verification_expired")
        elif tick >= self.heartbeat:
            self.stop("heartbeat_lost")
        elif self.epoch and (now >= self.until or tick >= self.expiry):
            self.stop("credential_expired")
        elif abs((now - self.origin) - (tick - self.tick)) > 30:
            self.stop("clock_changed")
        require(self.reason is None, "authority_closed")

    def receive(self, msg, idle):
        self.check()
        op = msg["op"]
        require(self.confirmed and msg["epoch"] == self.epoch + int(op == "issue"), "control_order")
        if op == "revoke":
            self.stop("revoked")
            return dict(op="stopping", epoch=self.epoch)
        if op == "issue":
            require(idle and abs(timestamp(msg["utc"]) - self.wall()) <= 30, "rotation_barrier")
            if self.start is None:
                require(self.epoch <= 1 and self.successes == self.health == self.dispatches == self.epoch,
                        "proof_rotation")
            else:
                require(self.until < self.end and self.until - self.wall() <= 600, "rotation_window")
            return None
        require(self.epoch > 0, "no_epoch")
        if op == "ping":
            self.heartbeat = self.clock() + HEARTBEAT
            return dict(op="pong", epoch=self.epoch, run_id=self.run_id, health=self.health,
                        dispatches=self.dispatches, successes=self.successes, idle=idle,
                        pairs_sha256=self.pairs.hexdigest())
        require(op == "commit" and self.epoch == 2 and self.start is None and idle
                and type(msg["successes"]) is int and msg["successes"] == self.successes
                == self.dispatches == self.health == 2 and all(msg[key] is True for key in PROOF)
                and msg["pairs_sha256"] == self.pairs.hexdigest(), "unconfirmed_browser_proof")
        # Whole UTC seconds keep the final X.509 notAfter and application cutoff identical.
        now = self.wall()
        self.start = int(now)
        self.end = self.start + SECONDS
        self.deadline = self.clock() + (self.end - now)
        return dict(op="active", epoch=self.epoch, start=utc(self.start), end=utc(self.end))

    def online(self, until):
        self.check()
        now = self.wall()
        require(1 <= until - now <= 900 and (self.start is None or until <= self.end),
                "credential_deadline")
        self.until = until
        self.expiry = self.clock() + (until - now)
        self.epoch += 1
        self.heartbeat = self.clock() + HEARTBEAT
        return dict(op="online", epoch=self.epoch, run_id=self.run_id, expires_at=utc(until))

    def success(self, key, *, rejected=False):
        """Authenticated terminal drains. A rejection has its own digest tag and cannot qualify a proof."""
        self.check()
        require(self.successes < self.dispatches <= self.health, "counter_order")
        require(type(rejected) is bool and (not rejected or self.start is not None), "rejection_scope")
        label = "rejected:" if rejected else ""
        self.pairs.update((label + trace.correlation(key) + "\n").encode("ascii"))
        self.successes += 1
