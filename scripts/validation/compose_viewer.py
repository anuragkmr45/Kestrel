"""K31 Chrome against loopback production web build, private worker and Superset."""

import asyncio
import json
import re
import subprocess

from scripts.validation.compose_boards import OVERLAYS, fixture, totals
from scripts.validation.compose_core import require, session
from scripts.validation.compose_drafts import sql
from scripts.validation.project import ROOT, disposable, loopback


async def verify(trial):
    async with fixture(trial) as (api, prior, saved):
        args = dict(
            owner=session(trial, "analyst"),
            viewer=session(trial, "viewer"),
            origin="http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"],
        )
        result = subprocess.run(
            ["node", "scripts/boards.mjs"],
            cwd=ROOT / "apps/web",
            input=json.dumps(args).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=140,
            check=False,
        )
        # Only stage names from the local test program may cross this boundary.
        for line in result.stdout.splitlines():
            if re.fullmatch(rb"(PASS|FAIL) K31 [a-zA-Z0-9 /.-]{1,96}", line):
                print(line.decode(), flush=True)
        require(
            result.returncode == 0 and result.stdout.endswith(b"PASS K31 Chrome complete\n"), "browser"
        )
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


if __name__ == "__main__":
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as trial:
        asyncio.run(verify(trial))
