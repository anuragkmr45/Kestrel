"""Kill only this disposable project's worker and private observer at two confirmed cuts."""

import asyncio
from time import monotonic

from checks.identities import INDIA
from checks.journey import frozen
from scripts.validation.compose_boards import OVERLAYS, fixture, totals
from scripts.validation.compose_core import key, rejected, require
from scripts.validation.compose_drafts import counts, sql
from scripts.validation.project import disposable, loopback


def select(run, side):
    require(side in ("before", "after"), "test boundary")
    run(
        "exec",
        "-T",
        "bi-adapter",
        "python",
        "-B",
        "-c",
        "from pathlib import Path; Path('/tmp/" + side + "-draft').touch()",
    )


async def interrupt(run, ticket, *, after):
    turn = ticket["turn_id"]
    async with asyncio.timeout(20):
        while run("exec", "-T", "bi-adapter", "test", "-e", "/tmp/interrupt", check=False).returncode:
            await asyncio.sleep(0.16)
    run("kill", "-s", "SIGKILL", "worker", "bi-adapter")
    require(
        sql(
            run,
            "control",
            """SELECT o.status,t.status FROM kestrel.operations o JOIN kestrel.turns t USING(tenant_id,thread_id,turn_id)
        WHERE o.turn_id=:'turn' AND o.step_key='bi.v1.draft'""",
            turn=turn,
        )
        == b"dispatching|running",
        "durable dispatch",
    )
    require(counts(run) == (b"3|1|0|2" if after else b"5|1|0|2"), "one private dashboard")
    require(
        sql(run, "bi-db", "SELECT count(*) FROM qa_write.commands WHERE step='draft'") == b"1",
        "one durable BI permit",
    )
    run("up", "--no-deps", "-d", "--wait", "bi-adapter", "worker")


def escalations(run, turn):
    return sql(
        run,
        "control",
        """SELECT count(*) FROM kestrel.audit WHERE turn_id=:'turn'
      AND action='reconcile_dashboard' AND decision='review_required'""",
        turn=turn,
    )


async def verify(trial):
    run = trial.compose
    async with fixture(trial) as (api, prior, saved):
        sample = frozen()["turns"][4]
        thread, branch = prior["thread_id"], prior["branch_id"]
        select(run, "after")
        cmd = dict(
            thread_id=thread,
            body=dict(text=sample["input"], branch_id=branch, expected_version=4),
            idempotency_key=key(),
        )
        ticket = await api.createTurn(**cmd)
        start = monotonic()
        await interrupt(run, ticket, after=True)
        require(await api.createTurn(**cmd) == ticket, "surviving key")
        async with asyncio.timeout(55):
            while True:
                created = await api.getTurn(turn_id=ticket["turn_id"])
                if created["status"] == "succeeded":
                    break
                require(
                    created["status"] in ("queued", "running", "reconciling"), "interrupted creation"
                )
                await asyncio.sleep(0.4)
        totals(run, 1)
        require(
            created["result_id"] == str(saved.fixed) and created["committed_version"] == 5,
            "original comparison",
        )
        print(
            "PASS K29 SIGKILL after native draft commit, one verified promotion in",
            round(monotonic() - start, 1),
            "s",
            flush=True,
        )
        board = created["dashboard_id"]
        select(run, "before")
        edit = dict(
            dashboard_id=board,
            idempotency_key=key(),
            body=dict(
                thread_id=thread,
                branch_id=branch,
                text=sample["edit"],
                expected_version=5,
                base_revision=1,
            ),
        )
        changed = await api.reviseDashboard(**edit)
        await interrupt(run, changed, after=False)
        require(changed == await api.reviseDashboard(**edit), "retained edit key")
        turn = changed["turn_id"]
        async with asyncio.timeout(180):
            while escalations(run, turn) == b"0":
                await asyncio.sleep(3)
        attempt = int(
            sql(run, "control", "SELECT attempt FROM kestrel.turns WHERE turn_id=:'turn'", turn=turn)
        )
        require(attempt >= 4, "repeated inspection")
        async with asyncio.timeout(45):
            while (
                int(
                    sql(
                        run,
                        "control",
                        "SELECT attempt FROM kestrel.turns WHERE turn_id=:'turn'",
                        turn=turn,
                    )
                )
                == attempt
            ):
                await asyncio.sleep(2)
        require(escalations(run, turn) == b"1", "single escalation")
        require((await api.getTurn(turn_id=turn))["status"] == "reconciling", "unknown preserved")
        require((await api.getDashboard(dashboard_id=board))["revision"] == 1, "no second promotion")
        require(counts(run) == b"5|1|0|2", "no retry")
        require(
            sql(
                run,
                "control",
                """UPDATE kestrel.entitlements SET edit_dashboard=false,view_dashboard=false
           WHERE principal_id=:'owner' AND edit_dashboard RETURNING 1""",
                owner=INDIA,
            )
            == b"1",
            "withdrawn",
        )
        await rejected(api.getDashboard(dashboard_id=board), 403)
        require(
            sql(
                run,
                "control",
                """SELECT status,reason_code,lease_token IS NULL FROM kestrel.turns WHERE turn_id=:'turn'""",
                turn=turn,
            )
            == b"reconciling|scope_denied|t",
            "fenced",
        )
        require(
            sql(run, "control", "SELECT count(*) FROM kestrel.dashboard_revisions") == b"1",
            "only initial revision",
        )
        require(
            counts(run) == b"5|1|0|2" and escalations(run, turn) == b"1", "no repeat after revocation"
        )
        print(
            "PASS K29 SIGKILL before draft send, repeated unknown, one escalation, access revoked and no replay",
            flush=True,
        )


if __name__ == "__main__":
    with disposable(*OVERLAYS, "compose.interrupt.yaml", KESTREL_WEB_PORT=loopback()) as trial:
        asyncio.run(verify(trial))
