"""K36. Ephemeral IDs stay in private pipes and join only to trusted server records."""

import asyncio
import json
import subprocess
from contextlib import asynccontextmanager, suppress
from uuid import UUID

from scripts.validation.compose_core import require
from scripts.validation.load_fixture import origin, sessions
from scripts.validation.project import ROOT
from src.kestrel.http.contract import decode

CASES = ("T1", "T2", "T3", "T4", "exclude", "simulation")
CAP = 65536


def uid(value):
    try:
        return isinstance(value, str) and len(value) == 36 and str(UUID(value, version=4)) == value
    except ValueError:
        return False


class Browser:
    def __init__(self, node, count):
        self.node = node
        self.count = count
        self.step = 0
        self.ended = False

    async def send(self, message):
        self.node.stdin.write(json.dumps(message, separators=(",", ":")).encode() + b"\n")
        await asyncio.wait_for(self.node.stdin.drain(), 10)

    async def read(self, stage):
        row = await asyncio.wait_for(self.node.stdout.readline(), 125)
        require(row and len(row) < CAP, "browser response bound")
        data = decode(row, CAP)
        if data.get("stage") == "held" and isinstance(data.get("stopped"), dict):
            extra = data["stopped"]
            if extra.get("phase") in (
                "landing",
                "login",
                "thread",
                "question",
                "new-thread",
                "old-cards",
                "composer",
                "ask-ready",
            ):
                counts = [extra.get(k) for k in ("ordinal", "failure", "errors", "brokenAssets")]
                if all(v is None or type(v) is int and 0 <= v <= 999 for v in counts):
                    print(
                        "OBS setup held",
                        extra["phase"],
                        "user/http/errors/assets",
                        *counts,
                        "timeout",
                        extra.get("timeout") is True,
                        "reset",
                        extra.get("reset") is True,
                        flush=True,
                    )
        require(data.get("stage") == stage, "browser " + stage)
        return data

    async def open(self, tokens):
        await self.send(tokens)
        require((await self.read("ready"))["users"] == self.count, "signed in")

    async def prepare(self, case):
        require(not self.ended and self.step < len(CASES) and case == CASES[self.step], "step ordering")
        await self.send(case)
        if case == "exclude":
            await self.confirm_threads()
        require((await self.read("prepared"))["task"] == case, "prepared step")

    async def confirm_threads(self):
        rows = (await self.read("threads"))["rows"]
        require(len(rows) == self.count, "thread observations")
        expected = {"create": 201, "list": 200, "branches": 200, "history": 200}
        failures = {}
        for key, status in expected.items():
            for row in rows:
                value = row[key]
                require(type(value) is int and 0 <= value < 600, "thread status")
                if value != status:
                    tag = key + "." + str(value)
                    failures[tag] = failures.get(tag, 0) + 1
        done = sum(r["confirmed"] is True and r["repeated"] == 0 for r in rows)
        print("OBS thread confirmations", done, "of", self.count, "failures", failures, flush=True)
        require(not failures and done == self.count, "confirmed thread replacement")

    async def submit(self):
        await self.send("go")
        data = await self.read("observed")
        require(
            data["task"] == CASES[self.step] and data["external"] == 0 and data["broken"] is False,
            "browser isolation",
        )
        rows = data["rows"]
        require(
            type(rows) is list and [r["ordinal"] for r in rows] == list(range(1, self.count + 1)),
            "offered users",
        )
        for row in rows:
            require(
                all(
                    row[field] is None or uid(row[field])
                    for field in ("ticket", "result", "correlation", "request", "thread")
                ),
                "opaque ticket",
            )
        self.step += 1
        self.ended = self.step == len(CASES) or any(r["status"] != "succeeded" for r in rows)
        return rows, data["elapsed_ms"], data.get("host_cpu")

    async def signout(self):
        if not self.ended:
            await self.send("stop")
        require(
            await self.read("closed")
            == {"stage": "closed", "external": 0, "broken": False, "errors": 0},
            "sign out",
        )
        self.node.stdin.close()
        require(await asyncio.wait_for(self.node.wait(), 20) == 0, "Chrome cleanup")


@asynccontextmanager
async def browser(trial, count):
    tokens = sessions(trial, count)
    node = await asyncio.create_subprocess_exec(
        "node",
        "scripts/load.mjs",
        origin(trial),
        cwd=ROOT / "apps/web",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        limit=CAP,
    )
    screen = Browser(node, count)
    try:
        await screen.open(tokens)
        yield screen
        await screen.signout()
    finally:
        if node.returncode is None:
            node.stdin.close()
            with suppress(TimeoutError):
                await asyncio.wait_for(node.wait(), 10)
            if node.returncode is None:
                node.terminate()
                await asyncio.wait_for(node.wait(), 10)


# One local operator process per batch. The socket still validates each exact
# server-generated UUID normally, without exposing a new operator protocol.
MATCH = """import json,sys
from apps.monitor import read
for index,line in enumerate(sys.stdin.buffer):
    if index>=20: raise SystemExit(1)
    result=read(line)
    if result["service"]!=sys.argv[1] or result["mode"]!=sys.argv[2]: raise SystemExit(1)
    if "snapshot_unavailable" in result["work"]["alerts"]: raise SystemExit(1)
    print(json.dumps(result["events"],separators=(",",":")))
"""


def observations(run, service, rows, *, paired=False):
    require(service in ("api", "worker") and 1 <= len(rows) <= 20, "match bounds")
    keys = [row["correlation"] for row in rows if row["correlation"]]
    require(len(set(keys)) == len(keys) and all(uid(k) for k in keys), "server correlations")
    if not keys:
        return {}
    result = run(
        "exec",
        "-T",
        service,
        "python",
        "-B",
        "-c",
        MATCH,
        service,
        "paired-qa" if paired else "mock",
        stdin=("\n".join(keys) + "\n").encode(),
        timeout=60,
    )
    require(len(result.stdout) <= CAP and not result.stderr, "bounded operator evidence")
    return dict(zip(keys, [decode(line, 16384) for line in result.stdout.splitlines()], strict=True))


async def switch(trial):
    """Check a burst of committed thread changes without issuing an analysis."""
    from scripts.validation.compose_drafts import sql

    async with browser(trial, 20) as ui:
        await ui.send("threads")
        ui.ended = True
        await ui.confirm_threads()
    require(
        sql(
            trial.compose,
            "control",
            """SELECT count(*),count(DISTINCT owner_id),
        (SELECT count(*) FROM kestrel.turns) FROM kestrel.threads""",
        )
        == b"40|20|0",
        "two private threads per user",
    )


if __name__ == "__main__":
    from scripts.validation.load_fixture import stage
    from scripts.validation.load_resources import host, safe

    baseline = host()
    safe(baseline, baseline)
    with stage(20, worker=False) as trial:
        asyncio.run(switch(trial))
    safe(host(), baseline)
    print("PASS 20 private thread switches, two threads each and no analytical requests")
