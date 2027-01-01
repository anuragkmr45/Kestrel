"""K09 / K32. Validate version skew on one isolated store through the web boundary."""

import argparse
import asyncio
import json
import os
import subprocess
import tempfile
from pathlib import Path

from scripts.validation.compose_core import client, key, rejected, require, session
from scripts.validation.compose_restore import CURRENT, OLD, image
from scripts.validation.project import ROOT, disposable, docker, loopback
from src.kestrel.http.transport import APIError

TITLE = "Admission history"
SIZE = 100


def select(trial, tag):
    trial.env["KESTREL_QA_HISTORY_IMAGE"] = tag
    trial.compose("up", "-d", "--wait", "--pull", "never", "--no-build", "web")
    identity = trial.compose("ps", "-q", "api").stdout.decode().strip()
    installed = docker("inspect", "-f", "{{.Image}}", identity).stdout.decode().strip()
    require(installed == tag, "history image")


async def admit(api, target, item):
    ticket = await api.createTurn(
        thread_id=target["thread_id"],
        idempotency_key=key(),
        body={
            "branch_id": target["branch_id"],
            "text": f"Stored question {item:03d}",
            "expected_version": 0,
        },
    )
    await api.cancelTurn(turn_id=ticket["turn_id"], idempotency_key=key())
    return ticket["turn_id"]


async def read(api, target, order, ids):
    args = target | ({"order": order} if order else {})
    first = None
    for offset in range(0, SIZE, 25):
        page = await api.listTurns(**args)
        require([t["turn_id"] for t in page["items"]] == ids[offset : offset + 25], "order")
        require(all(t["status"] == "cancelled" for t in page["items"]), "stored status")
        if offset == 0:
            first = page["next_cursor"]
        if offset + 25 < SIZE:
            args["cursor"] = page["next_cursor"]
        else:
            require("next_cursor" not in page, "end of history")
    return first


def browser(trial, origin, phase):
    probe = subprocess.run(
        ["node", "scripts/history.mjs", origin, phase],
        cwd=ROOT / "apps/web",
        input=session(trial, "analyst").encode("ascii"),
        env={k: v for k, v in os.environ.items() if k in {"HOME", "TMPDIR", "PATH", "LANG", "LC_ALL"}},
        capture_output=True,
        check=False,
        timeout=60,
    )
    require(
        probe.returncode == 0 and probe.stdout.strip() == f"PASS history {phase}".encode(),
        "Chrome " + phase,
    )
    print("PASS Chrome private history", phase)


async def verify(trial, current, prior, chrome):
    origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
    select(trial, current)
    owner = session(trial, "analyst")
    viewer = session(trial, "viewer")
    async with client(origin, owner) as api, client(origin, viewer) as other:
        thread = await api.createThread(body={"title": TITLE}, idempotency_key=key())
        target = {"thread_id": thread["thread_id"], "branch_id": thread["root_branch_id"]}
        ids = [await admit(api, target, i) for i in range(SIZE)]
        await read(api, target, None, ids)
        newest = await read(api, target, "newest", ids[::-1])
        await rejected(api.listTurns(**target, cursor=newest), 400)
        await rejected(other.listTurns(**target, order="newest", cursor=newest), 404)
    print("PASS 100 private admissions, both directions, 25 per page, viewer and cursor denied")
    if chrome:
        browser(trial, origin, "before")

    select(trial, prior)
    async with client(origin, session(trial, "analyst")) as old:
        try:
            await old.listTurns(**target, order="newest")
        except APIError as exc:
            require(
                (exc.status, exc.problem["code"]) == (400, "unknown_parameter"),
                "previous release discriminator",
            )
        else:
            raise RuntimeError("Wrong rollback client boundary")
        await read(old, target, None, ids)
        if chrome:
            browser(trial, origin, "prior")
        last = await admit(old, target, SIZE)
    print("PASS compatible rollback, explicit opt-in refusal, complete default history, one new turn")

    select(trial, current)
    async with client(origin, session(trial, "analyst")) as renewed:
        await rejected(renewed.listTurns(**target, cursor=newest, order="newest"), 400)
        page = await renewed.listTurns(**target, order="newest")
        require([t["turn_id"] for t in page["items"]] == [last, *ids[:-25:-1]], "latest")
    if chrome:
        browser(trial, origin, "after")
    logs = trial.compose("logs", "--no-color", "api", "web").stdout
    require(all(word.encode() not in logs for word in (TITLE, owner, viewer, newest, "Stored question")))
    print("PASS return to current API, old cursor retired, latest 25 of 101, private logs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="store_true")
    options = parser.parse_args()
    current, prior = image(CURRENT), image(OLD)
    with tempfile.TemporaryDirectory() as private:
        path = Path(private) / "reader.yaml"
        path.write_text(json.dumps({"services": {"api": {"image": "${KESTREL_QA_HISTORY_IMAGE:?}"}}}))
        with disposable(
            str(path), KESTREL_WEB_PORT=loopback(), KESTREL_QA_HISTORY_IMAGE=current
        ) as trial:
            asyncio.run(verify(trial, current, prior, options.browser))


if __name__ == "__main__":
    main()
