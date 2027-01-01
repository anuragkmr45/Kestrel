"""K31 and K32 Chrome against loopback web, worker, PostgreSQL and private Superset."""

import argparse
import asyncio
import json
import os
import re
import subprocess
from uuid import UUID

import httpx

from checks.journey import frozen
from scripts.validation.compose_boards import OVERLAYS, fixture, totals
from scripts.validation.compose_core import boundary, posture, require, session
from scripts.validation.compose_drafts import sql
from scripts.validation.project import ROOT, disposable, loopback
from src.kestrel.domain.plan import SalesPlan
from src.kestrel.http.contract import OPERATIONS


def chrome(trial, phase):
    require(phase in {"analysis", "boards", "journey", "desktop", "check", "period"}, "browser mode")
    args = dict(
        owner=session(trial, "analyst"),
        viewer=session(trial, "viewer") if phase in {"boards", "journey", "period"} else None,
        origin="http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"],
        phase=phase,
        operations=[
            (name, op.method, re.sub(r"\{[a-z_]+\}", "{}", op.path), op.status)
            for name, op in OPERATIONS.items()
        ],
    )
    result = subprocess.run(
        ["node", "scripts/period.mjs" if phase == "period" else "scripts/boards.mjs"],
        cwd=ROOT / "apps/web",
        input=json.dumps(args).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=645 if phase == "desktop" else 60 if phase == "period" else 150,
        # Never inherit a debugging, recording, tracing or remote browser configuration.
        env={k: v for k, v in os.environ.items() if k in {"HOME", "TMPDIR", "PATH", "LANG", "LC_ALL"}},
        check=False,
    )
    routes = set()
    for line in result.stdout.splitlines():
        if re.fullmatch(rb"(PASS|FAIL) K31 [a-zA-Z0-9 /.-]{1,96}", line):
            print(line.decode(), flush=True)
        if re.fullmatch(rb"ROUTE [a-zA-Z]{1,32}", line):
            name = line[6:].decode()
            require(name in OPERATIONS, "operation")
            routes.add(name)
    require(result.returncode == 0 and result.stdout.endswith(b"PASS K31 Chrome complete\n"), "browser")
    if phase == "journey":
        require(
            result.stdout.splitlines().count(b"PASS K31 bars 125 rejected swaps 15") == 1,
            "chart coverage",
        )
    return routes


async def approved_pair(api):
    """Identify exactly one synthetic root in this new QA project, never using browser IDs."""
    threads = await api.listThreads(limit=2)
    require(len(threads["items"]) == 1 and "next_cursor" not in threads, "single thread")
    thread = threads["items"][0]
    history = await api.listTurns(
        thread_id=thread["thread_id"], branch_id=thread["root_branch_id"], limit=5
    )
    turns = history["items"]
    require(len(turns) == 4 and "next_cursor" not in history, "four turns")
    require(
        len({t["turn_id"] for t in turns}) == 4
        and len({t.get("result_id") for t in turns if t.get("result_id")}) == 4,
        "separate receipts",
    )
    plans = (
        SalesPlan(),
        SalesPlan(comparison="prior_year"),
        SalesPlan(population="rank", top_n=5),
        SalesPlan(population="fixed", year=2024, cohort=UUID(turns[2]["result_id"])),
    )
    for turn, case, plan in zip(turns, frozen()["turns"][:4], plans, strict=True):
        gold = case["expected"]
        require(
            turn["thread_id"] == thread["thread_id"]
            and turn["branch_id"] == thread["root_branch_id"]
            and turn["status"] == "succeeded"
            and turn["expected_version"] + 1 == turn["committed_version"] == gold["version"]
            and turn["analysis"] == plan.analysis()
            and turn["text"] == case["input"]
            and "dashboard_id" not in turn,
            "root " + case["id"],
        )
        result = await api.getResult(result_id=turn["result_id"])
        rows = gold["rows"] if "rows" in gold else [[gold["total"]]]
        require(
            result["result_id"] == turn["result_id"]
            and result["analysis"] == turn["analysis"]
            and result["columns"] == plan.columns()
            and result["rows"] == rows
            and "next_cursor" not in result,
            "verified " + case["id"],
        )
    return turns[2]["turn_id"], turns[3]["turn_id"]


async def paired_boundary(origin):
    """The packaged core test pins the simulator. Require a distinct paired QA stack here."""
    async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=6) as http:
        require((await http.get("/healthz")).json() == {"status": "ready"}, "health")
        require(
            (await http.get("/readyz")).json()
            == {"ready": True, "synthetic": True, "inference": "paired-qa"},
            "paired profile",
        )
        home = await http.get("/")
        policy = home.headers["content-security-policy"]
        require(
            "script-src 'self' 'sha256-" in policy
            and "unsafe-eval" not in policy
            and "frame-ancestors 'none'" in policy
            and "form-action 'none'" in policy
            and 'name="session"' not in home.text
            and 'aria-busy="true"' in home.text,
            "sign in",
        )
        for path in (
            "/operator",
            "/development/session",
            "/docs",
            "/openapi.json",
            "/bi",
            "/.env",
            "/v1/chat/completions",
        ):
            require((await http.get(path)).status_code == 404, "private route")
        for headers in (
            {"Host": "external.invalid"},
            {"Origin": "https://external.invalid"},
            {"Sec-Fetch-Site": "cross-site"},
        ):
            require((await http.get("/readyz", headers=headers)).status_code == 403, "loopback")
        denied = await http.get("/v1/threads")
        require(
            denied.status_code == 401 and "no-store" in denied.headers["cache-control"],
            "credential required",
        )
        duplicate = await http.get(
            "/v1/threads", headers=[("Authorization", "no"), ("Authorization", "no")]
        )
        require(duplicate.status_code == 400, "ambiguous identity")
        require((await http.post("/v1/threads", content=b"0" * 65537)).status_code == 413, "body cap")


async def verify(trial, *, journey=False, period=None):
    require(period is None or journey, "complete paired journey")
    routes = set()

    async def start(project, api):
        posture(project.compose)
        check = paired_boundary if period is not None else boundary
        await check("http://127.0.0.1:" + project.env["KESTREL_WEB_PORT"])
        routes.update(chrome(project, "analysis"))
        pair = await approved_pair(api)
        print("PASS K32 T1-T4 via Chrome, signed out, ordered results confirmed through API", flush=True)
        return pair

    async with fixture(trial, browser_start=start if journey else None) as (api, prior, saved):
        routes.update(chrome(trial, "journey" if journey else "boards"))
        totals(trial.compose, 3)
        require(
            sql(
                trial.compose,
                "control",
                """SELECT count(*) FROM kestrel.turns WHERE status='succeeded'
           AND dashboard_id IS NOT NULL""",
            )
            == b"3",
            "three verified revisions",
        )
        require(
            (await api.getTurn(turn_id=prior["turn_id"]))["result_id"] == str(saved.fixed),
            "unchanged source",
        )
        if journey:
            missing = set(OPERATIONS) - routes
            require(
                len(routes) == 15 and not missing,
                "missing browser operations " + " ".join(sorted(missing)),
            )
            print(
                "PASS K32 Docker T1-T7, fresh rank, edit, conflict, 15/15 browser operations. "
                "Model delivery requires separate application and service receipts."
            )
        if period is not None:
            return await period(trial, api)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--journey", action="store_true", help="Start with browser T1-T4 and verify every v1 route"
    )
    args = parser.parse_args()
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as trial:
        asyncio.run(verify(trial, journey=args.journey))
