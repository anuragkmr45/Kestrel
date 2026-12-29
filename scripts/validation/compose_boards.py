"""K29 and K30 private workflow on real Superset, SQL and two service identities."""

import asyncio
from contextlib import asynccontextmanager

from checks.journey import frozen
from scripts.validation.compose_core import client, finished, key, rejected, require, session
from scripts.validation.compose_drafts import counts, prepared, sql
from scripts.validation.project import ROOT, disposable, loopback

OVERLAYS = ("compose.drafts.yaml", "compose.boards.yaml")
MOUNTS = ("/opt/kestrel/read_profile.py", "/opt/kestrel/write_profile.py")


def fault(run, *files, clear=False):
    require(
        set(files)
        <= {
            "drop-chart_bar",
            "hold-chart_bar",
            "drop-layout",
            "hold-layout",
            "drop-draft",
            "hold-draft",
        },
        "fault",
    )
    run(
        "exec",
        "-T",
        "bi-adapter",
        "python",
        "-B",
        "-c",
        "import sys,pathlib; [pathlib.Path('/tmp',k)."
        + ("unlink()" if clear else "touch()")
        + " for k in sys.argv[1:]]",
        *files,
    )


@asynccontextmanager
async def fixture(trial, *, browser_start=None):
    run = trial.compose
    # Create the two volume roots with their adapter UID/GID before mounting them read-only.
    run("up", "--no-start", "--no-deps", "bi-adapter")
    async with prepared(trial, MOUNTS, full=True, browser_start=browser_start) as (api, pair, saved):
        root = ROOT / "deploy/docker/superset"
        source = (
            (root / "boards.sql")
            .read_text()
            .replace("-- INSERT REVIEWED AUTHORITY VIEW", (root / "authority.sql").read_text())
        )
        require(
            sql(run, "bi-db", source, ranked=saved.rank, fixed=saved.fixed) == b"1", "single authority"
        )
        run("up", "--no-deps", "--wait", "-d", "bi-adapter")
        prior = await api.getTurn(turn_id=pair[1])
        require(prior["committed_version"] == 4, "T4")
        yield api, prior, saved


async def uncertain(run, api, ticket, step):
    async with asyncio.timeout(18):
        while True:
            turn = await api.getTurn(turn_id=ticket["turn_id"])
            if turn["status"] == "reconciling":
                require(
                    sql(
                        run,
                        "control",
                        """SELECT step_key FROM kestrel.operations
                    WHERE turn_id=:'turn' AND status='unknown'""",
                        turn=ticket["turn_id"],
                    )
                    == b"bi.v1." + step.encode(),
                    "uncertain " + step,
                )
                return
            require(turn["status"] in ("queued", "running"), "unexpected " + turn["status"])
            await asyncio.sleep(0.14)


def totals(run, revisions):
    # bool_and on an empty relation is NULL. Only a zero-write trial may have no witnesses.
    verified = "t" if revisions else ""
    require(counts(run) == f"{2 * revisions + 1}|{revisions}|0|2".encode(), "private native counts")
    require(
        sql(
            run,
            "bi-db",
            """SELECT count(*),count(DISTINCT marker),bool_and(private)
        FROM qa_write.witness""",
        )
        == f"{4 * revisions}|{4 * revisions}|{verified}".encode(),
        "all unique",
    )
    require(
        sql(
            run,
            "control",
            """SELECT count(*),count(DISTINCT native_id),
        count(DISTINCT chart_map#>>'{bar,native}'),count(DISTINCT chart_map#>>'{table,native}')
        FROM kestrel.dashboard_revisions""",
        )
        == "|".join([str(revisions)] * 4).encode(),
        "copy on write",
    )
    require(
        sql(
            run,
            "control",
            """SELECT count(*),count(DISTINCT operation_id),bool_and(status='succeeded')
         FROM kestrel.operations WHERE step_key LIKE 'bi.v1.%'""",
        )
        == f"{6 * revisions}|{6 * revisions}|{verified}".encode(),
        "all settled",
    )


async def verify(trial):
    run = trial.compose
    async with fixture(trial) as (api, prior, saved):
        task = frozen()["turns"][4]
        thread = prior["thread_id"]
        branch = prior["branch_id"]
        fault(run, "drop-chart_bar", "hold-chart_bar")
        cmd = dict(
            thread_id=thread,
            body=dict(text=task["input"], branch_id=branch, expected_version=4),
            idempotency_key=key(),
        )
        ticket = await api.createTurn(**cmd)
        require(ticket == await api.createTurn(**cmd), "duplicate")
        await uncertain(run, api, ticket, "chart_bar")
        run("stop", "worker")
        require(counts(run) == b"2|0|0|2", "one new chart")
        require(
            sql(run, "control", "SELECT count(*) FROM kestrel.dashboard_revisions") == b"0",
            "hidden candidate",
        )
        print(
            "PASS K29 dropped chart response, single private effect and pending control record",
            flush=True,
        )
        fault(run, "hold-chart_bar", clear=True)
        run("up", "--no-deps", "-d", "worker")
        created = await finished(api, ticket)
        board = created["dashboard_id"]
        require(
            created["dashboard_revision"] == 1
            and created["committed_version"] == 5
            and created["result_id"] == str(saved.fixed),
            "T5",
        )
        require(ticket == await api.createTurn(**cmd), "key after completion")
        first = await api.getDashboard(dashboard_id=board)
        require(
            first["revision"] == 1 and first["url_path"] == f"/bi/dashboard/{board}/", "logical link"
        )
        totals(run, 1)
        print(
            "PASS K29 restart, authenticated readback, one revision, 350/180, no duplicate", flush=True
        )
        async with client(
            "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"], session(trial, "viewer")
        ) as viewer:
            await rejected(viewer.getDashboard(dashboard_id=board), 404)
            edit = dict(
                dashboard_id=board,
                idempotency_key=key(),
                body=dict(
                    thread_id=thread,
                    branch_id=branch,
                    text=task["edit"],
                    base_revision=1,
                    expected_version=5,
                ),
            )
            fault(run, "drop-layout", "hold-layout")
            updated = await api.reviseDashboard(**edit)
            await uncertain(run, api, updated, "layout")
            require(await api.getDashboard(dashboard_id=board) == first, "original retained")
            fault(run, "hold-layout", clear=True)
            newer = await finished(api, updated)
            require(
                newer["dashboard_revision"] == 2
                and newer["committed_version"] == 6
                and newer["dashboard_id"] == board,
                "copy",
            )
            require(updated == await api.reviseDashboard(**edit), "duplicate edit")
            await rejected(api.reviseDashboard(**(edit | dict(idempotency_key=key()))), 409)
            await rejected(viewer.getDashboard(dashboard_id=board), 404)
            current = await api.getDashboard(dashboard_id=board)
            require(
                current["revision"] == 2 and current["url_path"] == first["url_path"], "logical revision"
            )
            totals(run, 2)
            print(
                "PASS K30 two disjoint private copies, lost layout, stale refusal and viewer denial",
                flush=True,
            )


if __name__ == "__main__":
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as trial:
        asyncio.run(verify(trial))
