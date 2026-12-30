"""K09/K29. Drop committed replies only inside a loopback Chrome test."""

import asyncio
import json
import os
import re
import subprocess
from hashlib import sha256

from checks.identities import INDIA, TENANT
from scripts.validation.compose_boards import OVERLAYS, fixture, totals
from scripts.validation.compose_core import require, session
from scripts.validation.compose_drafts import sql
from scripts.validation.project import ROOT, disposable, loopback
from src.kestrel.http.contract import decode


def compare(positions, commitments):
    """Check in browser order. Never include local IDs or commitments in errors."""
    require(len(positions) == len(commitments) == 2, "two admissions")
    require(
        len({p["dashboard"] for p in positions}) == 1
        and len({p["turn"] for p in positions}) == len({p["key"] for p in positions}) == 2,
        "distinct admissions",
    )
    for n, op in enumerate(("createTurn", "reviseDashboard"), 1):
        row = positions[n - 1]
        require(
            row["tenant"] == str(TENANT)
            and row["principal"] == str(INDIA)
            and row["action"] == op
            and row["revision"] == n
            and row["version"] == n + 3
            and row["base"] == (None if n == 1 else 1)
            and row["settled"] is True,
            "admission owner, action and revision",
        )
        fields = [op, n, row["key"], row["thread"], row["branch"], row["turn"]]
        wire = json.dumps(fields, separators=(",", ":")).encode("ascii")
        require(sha256(wire).hexdigest().encode("ascii") == commitments[n - 1], "browser position")


def positions(run, prior):
    # Preserve missing joins and reject extras. A successful operation on the
    # other turn, or an unrelated revision on this dashboard, cannot qualify.
    raw = sql(
        run,
        "control",
        """SELECT jsonb_build_object(
            'tenant',t.tenant_id, 'principal',i.principal_id, 'action',i.action,
            'key',i.request_key, 'thread',t.thread_id, 'branch',t.branch_id, 'turn',t.turn_id,
            'dashboard',t.dashboard_id, 'version',t.expected_version, 'base',t.base_revision,
            'revision',r.revision, 'settled',t.status='succeeded' AND i.http_status=202
              AND h.owner_id=i.principal_id AND o.status='succeeded'
              AND t.thread_id=:'thread' AND t.branch_id=:'branch'
              AND i.receipt->>'thread_id'=t.thread_id::text
              AND i.receipt->>'branch_id'=t.branch_id::text)
        FROM kestrel.turns t JOIN kestrel.threads h USING(tenant_id,thread_id)
        LEFT JOIN kestrel.idempotency i ON i.tenant_id=t.tenant_id
          AND i.receipt->>'turn_id'=t.turn_id::text
        LEFT JOIN kestrel.operations o ON (o.tenant_id,o.thread_id,o.turn_id)=
          (t.tenant_id,t.thread_id,t.turn_id) AND o.step_key='bi.v1.layout'
        LEFT JOIN kestrel.dashboard_revisions r ON
          (r.tenant_id,r.thread_id,r.dashboard_id,r.operation_id)=
          (t.tenant_id,t.thread_id,t.dashboard_id,o.operation_id)
        WHERE t.dashboard_id IS NOT NULL ORDER BY t.expected_version LIMIT 3""",
        thread=prior["thread_id"],
        branch=prior["branch_id"],
    )
    return [decode(line, 2048) for line in raw.splitlines()]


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
        require(result.returncode == 0, "Chrome dashboard receipts")
        totals(run, 2)
        compare(positions(run, prior), result.stdout.splitlines())
        require(
            (await api.getTurn(turn_id=prior["turn_id"]))["result_id"] == str(saved.fixed),
            "preserved cohort",
        )
        require(
            credential.encode() not in run("logs", "--no-color", "api", "worker", "web").stdout,
            "no private credential in logs",
        )
        print(
            "PASS two lost 202 replies, two identical replays bound to owner, key, turn and revision, "
            "one private dashboard, INR 350/180"
        )


if __name__ == "__main__":
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as active:
        asyncio.run(verify(active))
