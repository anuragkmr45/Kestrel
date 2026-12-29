"""K30. Interleave an independent native edit with each side of the control commit."""

import asyncio
import re
from uuid import UUID

from checks.journey import frozen
from scripts.validation.compose_boards import OVERLAYS, fault, fixture, totals, uncertain
from scripts.validation.compose_core import finished, key, require
from scripts.validation.compose_drafts import sql
from scripts.validation.project import ROOT, disposable, loopback
from src.kestrel.http.transport import APIError


def original(run):
    return UUID(
        sql(
            run,
            "control",
            """SELECT chart_map#>>'{bar,marker}' FROM kestrel.dashboard_revisions
         WHERE revision=1""",
        ).decode()
    )


def private(run):
    require(
        sql(
            run,
            "control",
            """SELECT count(*),count(DISTINCT metadata#>>'{receipt,version}'),
            min(metadata#>>'{receipt,version}')
            FROM kestrel.operations WHERE kind='preview' AND step_key LIKE 'bi.v1.preview_%'
            AND status='succeeded'""",
        )
        == b"4|1|70a018b7fadd34f2199398ca1ed7a5d669bb76dd70534e65de26eae816bfb1c0",
        "ordered comparison for both tile types and revisions",
    )
    require(
        sql(
            run,
            "bi-db",
            """SELECT count(*),count(DISTINCT native),bool_and(private),bool_and(cardinality(links)=1)
        FROM qa_write.witness WHERE step LIKE 'chart_%'""",
        )
        == b"4|4|t|t",
        "four private charts",
    )
    require(
        sql(
            run,
            "bi-db",
            """SELECT count(*),count(DISTINCT native),bool_and(private),bool_and(cardinality(links)=2)
        FROM qa_write.witness WHERE step='layout'""",
        )
        == b"2|2|t|t",
        "two private dashboards",
    )
    require(
        sql(
            run,
            "bi-db",
            """SELECT string_agg(s.params::jsonb->>'orientation',',' ORDER BY s.id)
        FROM public.slices s JOIN qa_write.witness w ON s.uuid=w.target WHERE w.step='chart_bar'""",
        )
        == b"vertical,horizontal",
        "two orientations",
    )
    require(sql(run, "bi-db", "SELECT count(*) FROM qa_write.commands") == b"8", "exactly eight effects")


def native_change(run):
    private(run)
    marker = original(run)
    source = (
        (ROOT / "scripts/validation/native_edit.py").read_text().replace("OPERATOR_MARKER", str(marker))
    )
    proc = run(
        "exec",
        "-T",
        "superset",
        "/app/.venv/bin/python",
        "-IB",
        "-",
        stdin=source.encode(),
        check=False,
        timeout=45,
    )
    if proc.returncode:
        match = re.fullmatch(rb"refused ([a-zA-Z]+) ([0-9]+)\n", proc.stdout)
        raise RuntimeError(
            "Native control refused " + (match[0].decode().strip() if match else "process")
        )
    require(proc.stdout == b"changed\n", "native owner update")
    changed(run)


def changed(run):
    require(
        sql(
            run,
            "bi-db",
            """SELECT count(*) FROM slices
        WHERE uuid=:'marker' AND description='Private synthetic review'""",
            marker=original(run),
        )
        == b"1",
        "independent edit retained",
    )


async def conflict(request, status):
    try:
        await request
    except APIError as exc:
        require(exc.status == status and exc.problem["code"] == "revision_conflict", "explicit conflict")
        return
    raise RuntimeError("Divergence was silently accepted")


async def verify(trial, *, early=False):
    run = trial.compose
    async with fixture(trial) as (api, prior, saved):
        sample = frozen()["turns"][4]
        thread, branch = prior["thread_id"], prior["branch_id"]
        ticket = await api.createTurn(
            thread_id=thread,
            body=dict(text=sample["input"], branch_id=branch, expected_version=4),
            idempotency_key=key(),
        )
        created = await finished(api, ticket)
        board = created["dashboard_id"]
        require(
            created["committed_version"] == 5 and created["result_id"] == str(saved.fixed), "comparison"
        )

        def edit(rev):
            return dict(
                dashboard_id=board,
                idempotency_key=key(),
                body=dict(
                    thread_id=thread,
                    branch_id=branch,
                    text=sample["edit"]
                    if rev == 1
                    else "Change the product chart to a vertical bar chart.",
                    expected_version=4 + rev,
                    base_revision=rev,
                ),
            )

        cmd = edit(1)
        if early:
            fault(run, "drop-layout", "hold-layout")
        issued = await api.reviseDashboard(**cmd)
        if early:
            await uncertain(run, api, issued, "layout")
            native_change(run)
            fault(run, "hold-layout", clear=True)
            stopped = await finished(api, issued, "failed")
            require(stopped["problem"]["code"] == "revision_conflict", "quarantine")
            revision = 1
        else:
            second = await finished(api, issued)
            require(
                second["committed_version"] == 6 and second["dashboard_revision"] == 2, "copied once"
            )
            totals(run, 2)
            require(issued == await api.reviseDashboard(**cmd), "same edit ticket")
            require((await api.getDashboard(dashboard_id=board))["revision"] == 2, "both verified")
            native_change(run)
            revision = 2
        await conflict(api.getDashboard(dashboard_id=board), 503)
        await conflict(api.reviseDashboard(**edit(revision)), 409)
        require(
            sql(
                run,
                "control",
                """SELECT revision,(SELECT count(*) FROM kestrel.dashboard_revisions),
            (SELECT count(*) FROM kestrel.operations WHERE step_key LIKE 'bi.v1.%') FROM kestrel.dashboards""",
            )
            == f"{revision}|{revision}|12".encode(),
            "no silent rebase",
        )
        private(run)
        changed(run)
        print(
            "PASS K30 native change",
            "before" if early else "after",
            "promotion, revision",
            revision,
            "preserved, conflict and no retry",
            flush=True,
        )


if __name__ == "__main__":
    for before in (False, True):
        with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as trial:
            asyncio.run(verify(trial, early=before))
