"""One foreground, supervised interactive attachment. No credential provisioning or CLI."""

import asyncio
import re
import select
import subprocess
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import monotonic, time
from uuid import UUID, uuid4

from apps.interactive.wire import Completion, Context, SettledRejection
from checks.one_turn import SingleTurn
from checks.ordered import TrialGrant, require, uuid4_text
from checks.paired_model import observation
from checks.paired_retirement import frame
from checks.positive_delivery import Delivery, Receipt
from src.kestrel.adapters.inference.private import TurnBudget, Unavailable
from src.kestrel.adapters.inference.projection import LIVE_HEALTH
from src.kestrel.http.contract import decode, encode


def dynamic_runtime(raw, *, expires, policy):
    """Bind the reviewed decoder policy independently of the runtime supplied by the gateway."""
    info = frame(raw, ("run_id", "runtime", "sampler_sha256"))
    require(
        uuid4_text(info["run_id"])
        and type(policy) is str
        and re.fullmatch("[a-f0-9]{64}", policy)
        and info["sampler_sha256"] == policy
    )
    runtime = observation(encode(info["runtime"], 2048), trusted_run=UUID(info["run_id"]))
    require(
        420 < (runtime.expires_at - datetime.now(UTC)).total_seconds() <= 450
        and runtime.expires_at + timedelta(seconds=40) < expires
    )
    return runtime


class VariableDelivery(Delivery):
    """Explicit clean end can be any positive prefix. A held prefix is never a clean end."""

    __slots__ = ()

    @property
    def positions(self):
        return max(1, (len(self.receipts) + 1) // 2)

    def _array(self):
        require(type(self.matched) is bool and len(self.receipts) <= 20)
        rows = Delivery(self.run, self.receipts, False)._array()
        if self.matched:
            require(0 < len(rows) == 2 * self.positions and self.receipts[-1].status == "answered")
        return rows


class Pipe:
    """A short, synchronous, bounded command per boundary. Never run a remote shell."""

    def __init__(self, project):
        require(re.fullmatch(r"kestrel-live(?:-(?:check|proof)-[a-f0-9]{12})?", project))
        self.mode = "local_test" if project.startswith("kestrel-live-check-") else "live"
        self.project = project
        self.process = None

    def __enter__(self):
        require(self.process is None)
        self.process = subprocess.Popen(
            [
                "docker",
                "exec",
                "-i",
                self.project + "-worker-1",
                "python",
                "-B",
                "-m",
                "apps.interactive.bridge",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        return self

    def __exit__(self, *exc):
        p = self.process
        p.stdin.close()
        try:
            p.wait(timeout=8)
        except subprocess.TimeoutExpired:
            p.terminate()
            p.wait(timeout=5)
            raise
        finally:
            p.stdout.close()
        if not exc[0]:
            require(p.returncode == 0)

    def call(self, action, **data):
        p = self.process
        packet = encode({"action": action, **data}, 65535) + b"\n"
        require(p.poll() is None and p.stdin.write(packet) == len(packet))
        require(select.select([p.stdout], [], [], 10)[0])
        raw = p.stdout.readline(65537)
        require(0 < len(raw) <= 65536 and raw.endswith(b"\n"))
        value = decode(raw)
        require(type(value) is dict and type(value.get("event")) is str)
        return value

    def attach(self, run, until, maximum):
        require(type(run) is UUID and run.version == 4)
        require(
            self.call("attach", runtime=str(run), until=until, maximum=maximum, mode=self.mode)
            == {"event": "attached"}
        )


class Channel(SingleTurn):
    def _received(self, raw):
        return raw


class Journal:
    """Fence one analysis before the request leaves the host. No repair, no automatic retries."""

    def __init__(self, pipe, receipts, run, correlation):
        self.pipe = pipe
        self.receipts = receipts
        self.run = run
        self.correlation = correlation
        self.index = len(receipts)
        require(
            self.index % 2 == 0
            and self.index < 20
            and not any(r.correlation == correlation for r in receipts)
        )

    def begin(self, generation):
        require(len(self.receipts) == self.index + int(generation))
        attempt = uuid4()
        if generation:
            ready = self.pipe.call("dispatch", correlation=str(self.correlation))
            require(ready["event"] == "reserved")
            attempt = UUID(ready["attempt"])
        record = Receipt(
            self.index // 2 + 1,
            1 + int(generation),
            "analysis" if generation else "health",
            "issued" if generation else "probe",
            self.correlation,
            self.run,
            attempt,
        )
        record.private()
        self.receipts.append(record)
        return attempt

    def finish(self, key, status):
        require(
            len(self.receipts) == self.index + 2
            and self.receipts[-1].attempt == key
            and self.receipts[-1].status == "issued"
        )
        self.receipts[-1] = replace(self.receipts[-1], status=status)
        self.receipts[-1].private()


def healthy(raw):
    doc = decode(raw, 1024)
    require(doc == LIVE_HEALTH and doc["ready"] is True and doc["synthetic"] is False)


# Only bounded transport and decision categories may cross this observation boundary.
# Never serialize exception text, scoped IDs, proposal data, private frames or request digests.
_FAILURES = frozenset(
    [
        "capacity",
        "unavailable",
        "deadline",
        "invalid_completion",
        "invalid_correlation",
        "identity_retired",
        "incomplete",
        "unexpected_status",
        "transport_denied",
        "connect_deadline",
        "trial_held",
        "reconciliation_required",
        "application_withdrawn",
    ]
)


def failure_kind(error):
    if isinstance(error, BaseExceptionGroup):
        outcomes = {failure_kind(child) for child in error.exceptions}
        return next(iter(outcomes)) if len(outcomes) == 1 else "multiple_failures"
    if isinstance(error, PermissionError):
        return "authorization"
    if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):
        return "deadline"
    if isinstance(error, asyncio.CancelledError):
        return "cancelled"
    if isinstance(error, Unavailable) and str(error) in _FAILURES:
        return str(error)
    return "unverified"


def decision_summary(proposal, ctx):
    prior = ctx.state
    return {
        "intent": proposal.intent,
        "follow": proposal.follow_up,
        "measure_change": bool(prior and proposal.measures and proposal.measures != prior.measures),
        "predicates": len(proposal.filters),
        "groups": len(proposal.dimensions),
        "relationships": len(proposal.links),
        "edit": proposal.edit,
    }


async def exchange(pipe, grant, identity, frame, receipts, stop, *, record=None, confirm_rejection=None):
    """A held request keeps an ordered, content-free prefix and the failing boundary."""
    position = len(receipts) // 2 + 1
    require(len(receipts) % 2 == 0 and 1 <= position <= 10)
    stage = "context"

    def mark(next_stage, /, **counts):
        nonlocal stage
        stage = next_stage
        if record is not None:
            record({"position": position, "stage": stage, **counts})

    try:
        return await _exchange(pipe, grant, identity, frame, receipts, stop, confirm_rejection, mark)
    except BaseException as error:
        try:
            mark("held", boundary=stage, kind=failure_kind(error))
        except Exception as audit_error:
            # Preserve the original boundary even if the protected sink fails too.
            raise error from audit_error
        raise


def read_terminal(raw, ctx, *, personal):
    reply = decode(raw, 16384)
    if personal and type(reply) is dict and reply.get("status") == "rejected":
        return reply, SettledRejection.read(reply, ctx).usage, {"intent": "rejected"}
    proposed, usage = Completion.read(raw, ctx)
    return reply, usage, decision_summary(proposed, ctx)


async def _exchange(pipe, grant, identity, frame, receipts, stop, confirm_rejection, mark):
    require(
        set(frame) == {"event", "correlation", "payload"}
        and frame["event"] == "request"
        and type(grant) is TrialGrant
        and pipe.mode == "live"
    )
    run = grant.check().run_id
    key = UUID(frame["correlation"])
    body = frame["payload"].encode("utf-8")
    ctx = Context.read(body)
    require(monotonic() + 21 < stop)
    channel = Channel(grant, identity, key, request_digest=sha256(body + b"\n").digest())
    journal = Journal(pipe, receipts, run, key)
    budget = TurnBudget(key, min(monotonic() + 21, stop), journal=journal)
    mark(
        "probe",
        tables=len(ctx.tables),
        columns=len(ctx.columns),
        metrics=len(ctx.metrics),
        prior=bool(ctx.state),
    )
    await channel._call(budget, None, monotonic() + 3, healthy)
    require(
        channel.phase == "healthy"
        and grant.check().run_id == run
        and channel.observed(("resolve", "ok"))
    )

    def parse(raw):
        try:
            return read_terminal(raw, ctx, personal=confirm_rejection is not None)
        except ValueError:
            raise Unavailable("invalid_completion") from None

    mark("inference")
    start = monotonic()
    async with asyncio.TaskGroup() as tasks:
        delivery = tasks.create_task(
            channel._call(budget, body, min(start + 15, budget.deadline), parse)
        )
        while not delivery.done():
            pending = await asyncio.wait([delivery], timeout=0.45)
            if not pending[0]:
                require(grant.check().run_id == run)
                if pipe.call("status", correlation=str(key)) != {"event": "active"}:
                    raise Unavailable("application_withdrawn")
    reply, usage, summary = delivery.result()
    elapsed = int((monotonic() - start) * 1000)
    require(
        channel.phase == "complete"
        and channel.returned
        and not channel.unsettled
        and not budget.uncertain
        and budget.attempts == 2
        and budget.answered == receipts[-1].attempt
        and channel.observed(("resolve", "ok"), ("execute", "ok"))
        and grant.check().run_id == run
    )
    rejected = summary["intent"] == "rejected"
    if rejected:
        require(confirm_rejection is not None and monotonic() < budget.deadline)
        await confirm_rejection(str(key))
        require(grant.check().run_id == run and monotonic() < budget.deadline)
    mark(
        "application",
        input=usage.prompt_tokens,
        output=usage.completion_tokens,
        latency=elapsed,
        **summary,
    )
    result = pipe.call("commit", correlation=str(key), elapsed_ms=elapsed, reply=reply)
    require(
        result["event"] == "done"
        and result["phase"] in (("rejected",) if rejected else ("answered", "clarify", "unsupported"))
        and result["input"] == usage.prompt_tokens
        and result["output"] == usage.completion_tokens
    )
    require(grant.check().run_id == run)
    mark(
        "complete",
        phase=result["phase"],
        local_clarification=(result["phase"] == "clarify" and summary["intent"] != "clarify"),
    )
    return [
        str(key),
        str(budget.answered),
        result["phase"],
        True,
        result["input"],
        result["output"],
    ], elapsed


async def supervise(
    project,
    grant,
    identity,
    *,
    input_stop,
    deadline,
    finished,
    attached,
    receipts,
    observations,
    maximum=10,
    record=None,
):
    """The operator supplies an independently reviewed grant and an explicit end event."""
    require(
        type(grant) is TrialGrant
        and not receipts
        and not observations
        and type(maximum) is int
        and 1 <= maximum <= 10
        and 0 < input_stop - monotonic() <= 360
        and input_stop + 25 <= deadline
        and deadline - monotonic() <= 420
    )
    runtime = grant.check()
    expected = []
    with Pipe(project) as worker:
        require(worker.mode == "live")
        # The API admits only while more than 25 seconds remain. Reserve that time
        # for settling the last request, without advertising the later close deadline.
        until = min(
            int(runtime.expires_at.timestamp()),
            int(time() + input_stop - monotonic() + 25),
        )
        worker.attach(runtime.run_id, until, maximum)
        attached()
        skipped = 0
        while len(expected) < maximum and not finished():
            require(monotonic() < input_stop and grant.check() == runtime)
            frame = worker.call("next")
            if frame == {"event": "idle"}:
                await asyncio.sleep(0.22)
                continue
            if frame in (
                {"event": "skipped", "phase": "failed"},
                {"event": "skipped", "phase": "cancelled"},
            ):
                # No health check, dispatch or model receipt. Local refusals are
                # terminal and visible in history. Never resubmit them automatically.
                skipped += 1
                require(skipped <= 10)
                continue
            row, elapsed = await exchange(
                worker, grant, identity, frame, receipts, deadline, record=record
            )
            expected.append(row)
            observations.append((row[2], row[4], row[5], elapsed))
        require(worker.call("close") == {"event": "retired", "receipts": expected})
    require(expected and monotonic() < deadline and grant.check() == runtime)
    delivery = VariableDelivery(runtime.run_id, tuple(receipts), True)
    delivery.packet()
    return delivery
