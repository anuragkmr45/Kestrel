"""K09/K29. Drop committed replies only inside a loopback Chrome test."""

import asyncio
import os
import re
import subprocess

from scripts.validation.compose_boards import OVERLAYS, fixture, totals
from scripts.validation.compose_core import require, session
from scripts.validation.compose_drafts import sql
from scripts.validation.project import ROOT, disposable, loopback


async def verify(trial):
    run = trial.compose
    async with fixture(trial) as (api, prior, saved):
        credential = session(trial, "analyst")
        origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
        result = await asyncio.to_thread(
            subprocess.run,
            ["node", "scripts/admission.mjs", origin],
            cwd=ROOT / "apps/web",
            input=credential.encode("ascii"),
            env={
                k: v for k, v in os.environ.items() if k in {"HOME", "TMPDIR", "PATH", "LANG", "LC_ALL"}
            },
            capture_output=True,
            timeout=95,
            check=False,
        )
        if result.returncode:
            failed = re.fullmatch(
                rb"HELD ((?:create|edit)-(?:submit|drop|retry|preview|totals)|startup|retire)",
                result.stderr.strip(),
            )
            if failed:
                print("HELD", failed[1].decode("ascii"))
        require(
            result.returncode == 0 and result.stdout.strip() == b"PASS admission replay",
            "Chrome dashboard receipts",
        )
        totals(run, 2)
        require(
            sql(
                run,
                "control",
                """SELECT count(*),count(DISTINCT t.turn_id),count(DISTINCT i.request_key),
                  count(DISTINCT t.dashboard_id),count(DISTINCT i.action),
                  bool_and(i.http_status=202 AND t.status='succeeded')
                FROM kestrel.turns t JOIN kestrel.idempotency i
                  ON i.tenant_id=t.tenant_id AND i.receipt->>'turn_id'=t.turn_id::text
                WHERE t.dashboard_id IS NOT NULL AND t.branch_id=:'branch'""",
                branch=prior["branch_id"],
            )
            == b"2|2|2|1|2|t",
            "exact admission effects",
        )
        require(
            (await api.getTurn(turn_id=prior["turn_id"]))["result_id"] == str(saved.fixed),
            "preserved cohort",
        )
        require(
            credential.encode() not in run("logs", "--no-color", "api", "worker", "web").stdout,
            "no private credential in logs",
        )
        print(
            "PASS two lost 202 replies, two identical replays, one private dashboard, two revisions, INR 350/180"
        )


if __name__ == "__main__":
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as active:
        asyncio.run(verify(active))
