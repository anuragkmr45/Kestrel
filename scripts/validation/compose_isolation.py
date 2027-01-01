"""R13 warm, excluded and withdrawn access in a disposable Compose deployment."""

import asyncio
import json
import re
from asyncio.subprocess import DEVNULL, PIPE
from contextlib import asynccontextmanager

from checks.identities import INDIA
from checks.journey import frozen
from scripts.portable.inputs import trusted
from scripts.validation.compose_boards import OVERLAYS, fixture, totals
from scripts.validation.compose_core import client, finished, key, rejected, require, session
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_edits import private
from scripts.validation.project import ROOT, disposable, loopback


@asynccontextmanager
async def observer(*args, cwd=ROOT):
    process = await asyncio.create_subprocess_exec(
        *args, cwd=cwd, stdin=PIPE, stdout=PIPE, stderr=DEVNULL, limit=4096
    )

    async def wait(target, message=None):
        async with asyncio.timeout(45):
            if message is not None:
                process.stdin.write(message + b"\n")
                await process.stdin.drain()
            value = await process.stdout.readline()
            if re.fullmatch(rb"failure [a-z_]{1,36} [0-9]{1,5}\n", value):
                raise RuntimeError(value.decode().strip())
            if target == b"checked" and re.fullmatch(rb"checked [0-9]{5}\n", value):
                return int(value.split()[1])
            if target == b"cleared" and re.fullmatch(rb"cleared [0-9]{1,5}\n", value):
                return int(value.split()[1])
            require(value == target + b"\n", "observer " + target.decode())

    try:
        yield wait
        await wait(b"done", b"end")
        require(await asyncio.wait_for(process.wait(), 10) == 0, "observer exit")
    finally:
        if process.returncode is None:
            process.stdin.close()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                process.terminate()
                await process.wait()


async def create(api, prior, saved, before_edit=None):
    sample = frozen()["turns"][4]
    thread, branch = prior["thread_id"], prior["branch_id"]
    created = await finished(
        api,
        await api.createTurn(
            thread_id=thread,
            idempotency_key=key(),
            body={
                "text": sample["input"],
                "branch_id": branch,
                "expected_version": 4,
                "referenced_result_id": str(saved.fixed),
            },
        ),
    )
    board = created["dashboard_id"]
    first = await api.getDashboard(dashboard_id=board)
    if before_edit:
        await before_edit(first["url_path"])
    edited = await finished(
        api,
        await api.reviseDashboard(
            dashboard_id=board,
            idempotency_key=key(),
            body={
                "thread_id": thread,
                "branch_id": branch,
                "text": sample["edit"],
                "expected_version": 5,
                "base_revision": 1,
            },
        ),
    )
    current = await api.getDashboard(dashboard_id=board)
    require(
        first["revision"] == 1
        and edited["dashboard_id"] == board
        and current["revision"] == 2
        and first["url_path"] == current["url_path"],
        "current revision",
    )
    return board, (created["turn_id"], edited["turn_id"])


def native(trial):
    cid = trial.compose("ps", "-q", "bi-adapter").stdout.strip().decode()
    require(re.fullmatch("[a-f0-9]{64}", cid), "test adapter")
    code = trusted("scripts/validation/native_access.py").decode("utf-8")
    return observer("docker", "exec", "-i", cid, "python", "-B", "-u", "-c", code)


def owner_role(run, restore):
    sql_body = (
        """WITH prior AS (DELETE FROM qa_write.detached RETURNING id,user_id,role_id)
          INSERT INTO ab_user_role(id,user_id,role_id)
          SELECT id,user_id,role_id FROM prior RETURNING 1"""
        if restore
        else """BEGIN;
          CREATE TABLE qa_write.detached (LIKE ab_user_role);
          WITH prior AS (DELETE FROM ab_user_role a USING ab_user u, ab_role r
          WHERE a.user_id=u.id AND a.role_id=r.id AND u.username='kestrel_india'
          AND r.name='KestrelIndia' RETURNING a.id,a.user_id,a.role_id)
          INSERT INTO qa_write.detached(id,user_id,role_id)
          SELECT id,user_id,role_id FROM prior RETURNING 1;
          COMMIT;"""
    )
    require(sql(run, "bi-db", sql_body) == b"1", "native role")
    require(
        sql(run, "bi-db", "SELECT count(*) FROM qa_write.active") == str(int(restore)).encode(), "active"
    )


def application_role(run, restore):
    flag = "true" if restore else "false"
    require(
        sql(
            run,
            "control",
            f"""UPDATE kestrel.entitlements
              SET view_dashboard={flag},edit_dashboard={flag}
              WHERE principal_id=:'owner' AND view_dashboard<>{flag} RETURNING 1""",
            owner=INDIA,
        )
        == b"1",
        "application role",
    )


async def inaccessible(api, board, turns, saved, status):
    await rejected(api.getDashboard(dashboard_id=board), status)
    for turn_id in turns:
        await rejected(api.getTurn(turn_id=turn_id), 404)
    for result in (saved.rank, saved.fixed):
        await rejected(api.getResult(result_id=str(result)), 404)


async def expired(trial, *, warehouse):
    """Withdraw the original rank upstream or let its control receipt expire."""
    run = trial.compose
    async with fixture(trial) as (api, prior, saved):
        board, turns = await create(api, prior, saved)
        async with native(trial) as check:
            await check(b"ready")
            changed = sql(
                run,
                "warehouse" if warehouse else "control",
                """UPDATE kestrel_jobs.receipts SET revoked_at=clock_timestamp()
                    WHERE result_id=:'key' AND revoked_at IS NULL RETURNING 1"""
                if warehouse
                else """UPDATE kestrel.results SET expires_at=clock_timestamp()
                    WHERE result_id=:'key' AND expires_at>clock_timestamp() RETURNING 1""",
                key=saved.rank,
            )
            require(changed == b"1", "source withdrawn")
            await check(b"revoked", b"revoked")
            await rejected(api.getDashboard(dashboard_id=board), 404)
            for key_ in (*turns, prior["turn_id"]):
                await rejected(api.getTurn(turn_id=key_), 404)
            await rejected(api.getResult(result_id=str(saved.rank)), 404 if warehouse else 410)
            await rejected(api.getResult(result_id=str(saved.fixed)), 404)
            await rejected(
                api.reviseDashboard(
                    dashboard_id=board,
                    idempotency_key=key(),
                    body={
                        "thread_id": prior["thread_id"],
                        "branch_id": prior["branch_id"],
                        "text": "Change the product chart to a vertical bar chart.",
                        "expected_version": 6,
                        "base_revision": 2,
                    },
                ),
                404,
            )
            totals(run, 2)
            print(
                "PASS R13 both revisions and dependent result hidden after",
                "warehouse withdrawal" if warehouse else "cohort expiry",
                flush=True,
            )


async def verify(trial):
    run = trial.compose
    async with fixture(trial) as (api, prior, saved):
        board, turns = await create(api, prior, saved)
        totals(run, 2)
        private(run)
        origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
        async with client(origin, session(trial, "viewer")) as viewer:
            await inaccessible(viewer, board, turns, saved, 404)
            require((await viewer.listThreads())["items"] == [], "active viewer")
        print("PASS R13 application viewer authenticated, both turns and results denied", flush=True)
        await withdraw(trial, api, board, turns, saved)


async def withdraw(trial, api, board, turns, saved):
    """Exercise both authorities against one restored or newly created comparison."""
    run = trial.compose
    async with native(trial) as check:
        await check(b"ready")
        print(
            "PASS R13 native owner, excluded and owner repeat. Four ordered data reads. Closed cache routes.",
            flush=True,
        )
        owner_role(run, False)
        await check(b"revoked", b"revoked")
        await rejected(api.getDashboard(dashboard_id=board), 404)
        owner_role(run, True)
        await check(b"owner", b"owner")
        require((await api.getDashboard(dashboard_id=board))["revision"] == 2, "fresh native grant")
        print("PASS R13 native withdrawal and restoration in same sessions", flush=True)
        application_role(run, False)
        await check(b"revoked", b"revoked")
        await inaccessible(api, board, turns, saved, 403)
        application_role(run, True)
        await check(b"revoked", b"revoked")
        await inaccessible(api, board, turns, saved, 404)
        print("PASS R13 policy withdrawal, fresh grant cannot revive prior results", flush=True)
    totals(run, 2)


async def browser(trial):
    run = trial.compose
    async with (
        fixture(trial) as (api, prior, saved),
        observer("node", "scripts/viewer.mjs", cwd=ROOT / "apps/web") as check,
    ):

        async def original(path):
            await check(
                b"first",
                json.dumps(
                    {
                        "origin": "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"],
                        "path": path,
                        "owner": session(trial, "analyst"),
                        "viewer": session(trial, "viewer"),
                    }
                ).encode(),
            )

        await create(api, prior, saved, original)
        await check(b"warm", b"second")
        print(
            "PASS R13 previous link, current link, account switch and history with Chrome caching enabled",
            flush=True,
        )
        await check(b"held", b"delay")
        application_role(run, False)
        elapsed = await check(b"cleared", b"revoke")
        require(0 < elapsed < 30000, "withdrawal checks")
        print("PASS R13 withdrawal through history and refused login in", elapsed, "ms", flush=True)
        application_role(run, True)
        await check(b"stale", b"restore")
        totals(run, 2)
        print(
            "PASS R13 active viewer withdrawal and delayed result cleared, stale grant rejected",
            flush=True,
        )


async def pending(trial):
    run = trial.compose
    async with fixture(trial) as (api, prior, saved):
        await create(api, prior, saved)
        async with observer("node", "scripts/pending.mjs", cwd=ROOT / "apps/web") as check:
            await check(
                b"history",
                json.dumps(
                    {
                        "origin": "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"],
                        "owner": session(trial, "analyst"),
                    }
                ).encode(),
            )
            elapsed = await check(b"checked")
            require(10000 < elapsed < 23000, "revalidation")
            print(
                "PASS R13 history cancellation and failed revalidation, held after",
                elapsed,
                "ms",
                flush=True,
            )
            await check(b"hidden")
            application_role(run, False)
            await check(b"released", b"revoked")
            application_role(run, True)
            await check(b"clear", b"restored")
        totals(run, 2)
        print(
            "PASS R13 held final responses discarded before and after regrant, zero panel insertions or writes",
            flush=True,
        )


if __name__ == "__main__":
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as project:
        asyncio.run(verify(project))
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as project:
        asyncio.run(browser(project))
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as project:
        asyncio.run(pending(project))
    for upstream in (False, True):
        with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as project:
            asyncio.run(expired(project, warehouse=upstream))
