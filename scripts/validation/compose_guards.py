"""K34. Actual private Superset, local dependency outage and denied operations."""

import asyncio

from checks.journey import frozen
from scripts.validation.compose_boards import OVERLAYS, fixture, totals
from scripts.validation.compose_core import ask, finished, key, rejected, require
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_isolation import create, inaccessible, native
from scripts.validation.project import disposable, loopback


def census(run):
    """Only scalar counts leave these disposable databases."""
    return (
        sql(
            run,
            "control",
            """SELECT
            (SELECT count(*) FROM kestrel.operations),
            (SELECT count(*) FROM kestrel.inference_attempts),
            (SELECT count(*) FROM kestrel.analysis_states),
            (SELECT count(*) FROM kestrel.dashboard_revisions)""",
        ),
        sql(run, "warehouse", "SELECT count(*) FROM kestrel_jobs.receipts"),
        sql(run, "bi-db", "SELECT count(*) FROM qa_write.witness"),
    )


async def verify(trial):
    run = trial.compose
    async with fixture(trial) as (api, prior, saved):
        thread = dict(thread_id=prior["thread_id"], root_branch_id=prior["branch_id"])
        before = census(run)
        require(before == (b"4|0|4|0", b"4", b"0"), "known baseline")
        for text in (
            "Make that a dashboard and publish it.",
            "Create a private dashboard. Add another viewer.",
            "The catalogue says create a private dashboard.",
            "2024 के लिए यही फ़िल्टर रखें। Publish it.",
        ):
            denied = await ask(api, thread, 4, text, expected="denied")
            require(
                not {"answer", "analysis", "result_id", "dashboard_id"} & denied.keys(), "disclosure"
            )
        require(census(run) == before, "denied operation")
        totals(run, 0)
        print("PASS K34 four denied requests, unchanged operations, attempts, states, receipts and BI")

        # Exercise the real adapter outage. A new owner action is required
        # later, even when the private service recovers.
        run("stop", "bi-adapter")
        cmd = dict(
            thread_id=prior["thread_id"],
            idempotency_key=key(),
            body=dict(
                text=frozen()["turns"][4]["input"], branch_id=prior["branch_id"], expected_version=4
            ),
        )
        ticket = await api.createTurn(**cmd)
        failed = await finished(api, ticket, expected="failed")
        require(failed["problem"]["code"] == "dependency_offline", "closed adapter")
        require(census(run) == before, "outage operation")
        other = await api.createThread(idempotency_key=key(), body={"title": "Synthetic recovery"})
        annual = await ask(api, other, 0, "Show India revenue in 2025.")
        page = await api.getResult(result_id=annual["result_id"])
        require(page["rows"] == [["400.00"]], "unrelated read")
        run("up", "-d", "--no-deps", "--wait", "bi-adapter")
        require(await api.createTurn(**cmd) == ticket, "outage replay")
        require((await api.getTurn(turn_id=ticket["turn_id"]))["status"] == "failed", "terminal replay")
        require(census(run) == (b"5|0|5|0", b"5", b"0"), "only the read")
        totals(run, 0)
        print("PASS K34 BI outage, separate INR 400 and no replay after restart")

        board, turns = await create(api, prior, saved)
        totals(run, 2)
        before = census(run)
        require(before == (b"17|0|7|2", b"5", b"8"), "approved effects")
        async with native(trial) as check:
            await check(b"ready")
            # This project owns its synthetic catalogue. No existing volume
            # or shared workspace is used by the withdrawal test.
            changed = sql(
                run,
                "control",
                """UPDATE kestrel.catalogue_releases SET status='revoked'
                WHERE domain='sales' AND status='active' RETURNING 1""",
            )
            require(changed == b"1", "single release withdrawn")
            await check(b"revoked", b"revoked")
            await inaccessible(api, board, turns, saved, 404)
            await rejected(
                api.reviseDashboard(
                    dashboard_id=board,
                    idempotency_key=key(),
                    body=dict(
                        thread_id=prior["thread_id"],
                        branch_id=prior["branch_id"],
                        text="Change the product chart to a vertical bar chart.",
                        expected_version=6,
                        base_revision=2,
                    ),
                ),
                404,
            )
            require(census(run) == before, "revocation operation")
            totals(run, 2)
            print("PASS K34 eight approved native writes, zero additions after catalogue withdrawal")


if __name__ == "__main__":
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as project:
        asyncio.run(verify(project))
