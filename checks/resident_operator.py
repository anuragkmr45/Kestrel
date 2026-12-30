"""Foreground resident operator for the isolated developer workspaces.

No SSH server or enrollment secrets here. The reviewed host supplies the restricted
stream, short credential source, independent stop check and protected event sink.
"""

import asyncio
import os
import select
import time
from contextlib import suppress
from hashlib import sha256

from apps.interactive.wire import receipt_bytes
from checks.continuous import Control, Window
from checks.interactive_journey import checked_rows, start_browser
from checks.interactive_operator import Pipe, exchange
from checks.ordered import require
from src.kestrel.http.contract import decode


def browser_step(process, seconds=18):
    require(select.select([process.stdout], [], [], seconds)[0])
    line = process.stdout.readline(1025)
    require(line.endswith(b"\n"))
    return decode(line[:-1], 1023)


async def browser_end(process):
    require(await asyncio.to_thread(process.wait, 20) == 0 and process.stdout.read(1) == b"")


async def renew(connection, operator, pipe=None, *, proof=False):
    async def issue():
        credentials, expiry = operator.issue(connection.epoch + 1, connection.window.end)
        runtime = await connection.issue(credentials, expiry)
        return operator.bind(runtime, connection.current)

    task = asyncio.create_task(issue())
    try:
        while not task.done():
            await asyncio.wait([task], timeout=5)
            if not task.done() and pipe is not None:
                require(pipe.call("waiting_proof" if proof else "paused") == {"event": "paused"})
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


async def one(pipe, frame, connection, operator, credentials):
    # Exactly one pair per budget. Never retain a six-hour list in the worker.
    grant, identity = credentials
    ordinal = connection.ledger.count + 1
    epoch = connection.epoch
    receipts = []

    def record(event):
        operator.record("exchange", {**event, "position": ordinal, "epoch": epoch})

    async def confirm_rejection(key):
        require(key == frame["correlation"])
        await connection.rejected(key, ordinal, epoch)

    row, latency = await exchange(
        pipe,
        grant,
        identity,
        frame,
        receipts,
        time.monotonic() + min(27, connection.window.remaining()),
        record=record,
        confirm_rejection=confirm_rejection if connection.committed else None,
    )
    require(len(receipts) == 2 and row[0] == frame["correlation"])
    if row[2] != "rejected":
        connection.ledger.add(row[0])
    require(connection.ledger.count == ordinal and connection.ledger.previous == row[0])
    return row, latency


async def validate(connection, operator, app, cases, credentials):
    require(
        len(cases) == 2 and not cases[0]["follow"] and cases[1]["follow"] and cases[1]["requireFilter"]
    )
    evidence = []
    seen = []
    observations = []
    with Pipe(app.name) as pipe:
        remaining = connection.window.remaining()
        require(remaining > 100)
        until = min(
            int(connection.observation.expires_at.timestamp()) - 5,
            int(time.time() + min(550, remaining - 15)),
        )
        pipe.attach(connection.run, until, 2)
        read, write = os.pipe()
        try:
            process = await asyncio.to_thread(start_browser, app, cases, rotation=read)
            os.close(read)
            read = None
            try:
                for i in range(2):
                    end = time.monotonic() + 50
                    while True:
                        require(
                            process.poll() is None and connection.current() and time.monotonic() < end
                        )
                        frame = pipe.call("next")
                        if frame != {"event": "idle"}:
                            break
                        await asyncio.sleep(0.17)
                    require(frame["event"] == "request")
                    row, latency = await one(pipe, frame, connection, operator, credentials)
                    seen.append(row)
                    observations.append((row[2], row[4], row[5], latency))
                    observation = await asyncio.to_thread(browser_step, process)
                    evidence.append(observation)
                    require(checked_rows(evidence) == observations)
                    operator.record("browser", observation)
                    require(
                        row[2] == "answered"
                        and all(observation[name] for name in ("correct", "sql", "source", "table"))
                    )
                    if i == 0:
                        require(pipe.call("pause_proof") == {"event": "paused"})
                        credentials = await renew(connection, operator, pipe, proof=True)
                        require(pipe.call("resume_proof") == {"event": "resumed"})
                        require(os.write(write, b"resumed") == 7)
                        os.close(write)
                        write = None
                    else:
                        require(observation["filter"])
                require(
                    await asyncio.to_thread(browser_step, process) == {"complete": True, "positions": 2}
                )
                await browser_end(process)
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=8)
                process.stdout.close()
            require(pipe.call("close") == {"event": "retired", "receipts": seen})
        finally:
            for fd in (read, write):
                if fd is not None:
                    os.close(fd)
    with await asyncio.to_thread(start_browser, app, cases, reopen=True) as again:
        try:
            require(await asyncio.to_thread(browser_step, again) == {"reopened": True})
            await browser_end(again)
        finally:
            if again.poll() is None:
                again.terminate()
    require(len(observations) == 2 and connection.epoch == 2)
    await connection.commit({"browser": True, "sql": True, "follow_up": True, "reopened": True})
    return credentials


async def personal(connection, operator, credentials):
    window = connection.window
    require(connection.committed and window.end)
    operator.arm(window.start, window.end)
    # The service begins at the agreed wall time. A small clock offset only reduces access.
    while window.utc() < window.start:
        require(connection.current())
        await asyncio.sleep(0.2)
    with Pipe("kestrel-live") as pipe:
        run = str(connection.run)
        require(
            pipe.call(
                "resident",
                mode="live",
                runtime=run,
                start=window.start.isoformat(),
                end=window.end.isoformat(),
                epoch=connection.epoch,
                until=int(connection.observation.expires_at.timestamp()),
            )
            == {"event": "attached"}
        )
        digest = sha256()
        delivered = 0
        operator.record("attached", {"epoch": connection.epoch})
        reason = "expired"
        while window.remaining() > 6:
            if operator.stopped():
                reason = "withdrawn"
                break
            require(connection.current())
            leaf = connection.observation.expires_at
            if (leaf - window.utc()).total_seconds() < 215 and leaf < window.end:
                drained = pipe.call("drain")
                if drained == {"event": "drained"}:
                    credentials = await renew(connection, operator, pipe)
                    require(
                        pipe.call(
                            "renew",
                            epoch=connection.epoch,
                            runtime=run,
                            until=int(connection.observation.expires_at.timestamp()),
                        )
                        == {"event": "renewed"}
                    )
                    operator.record("renewed", {"epoch": connection.epoch, "delivered": delivered})
                    continue
                require(drained == {"event": "pending"})
            frame = pipe.call("next")
            if frame == {"event": "idle"}:
                await asyncio.sleep(0.55)
                continue
            if frame in (
                {"event": "skipped", "phase": "failed"},
                {"event": "skipped", "phase": "cancelled"},
            ):
                operator.record("local", {"phase": frame["phase"]})
                continue
            require(frame["event"] == "request")
            row, _ = await one(pipe, frame, connection, operator, credentials)
            digest.update(receipt_bytes(row[0], rejected=row[2] == "rejected"))
            delivered += 1
        report = pipe.call("retire", reason=reason)
        require(
            report
            == {
                "event": "retired",
                "reason": reason,
                "dispatched": delivered,
                "accounted": delivered,
                "pairs_sha256": digest.hexdigest(),
            }
        )
    require(connection.ledger.count == delivered + 2)
    await connection.ping(idle=True)
    if reason == "withdrawn":
        await connection.revoke()
    operator.record("finished", {"delivered": delivered, "reason": reason, "epoch": connection.epoch})


async def heartbeat(connection, operator, finished):
    while not finished.is_set():
        try:
            await asyncio.wait_for(finished.wait(), timeout=5)
        except TimeoutError:
            if not finished.is_set():
                await connection.ping()
                operator.heartbeat(connection.ledger.last, connection.epoch)


async def run(stream, opener, operator, app, cases, ceiling):
    window = Window(ceiling)
    control = Control(stream, opener, window, operator.permitted)
    finished = asyncio.Event()
    try:
        credentials = await renew(control, operator)
        await control.ping(idle=True)
        operator.heartbeat(control.ledger.last, control.epoch)
        async with asyncio.TaskGroup() as group:
            group.create_task(heartbeat(control, operator, finished))
            try:
                credentials = await validate(control, operator, app, cases, credentials)
                await personal(control, operator, credentials)
            finally:
                finished.set()
    finally:
        control.active = False
        operator.withdraw()
