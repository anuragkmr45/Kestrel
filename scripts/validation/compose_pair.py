"""K32. Independent permission and attempt readback from the disposable stack."""

import asyncio
import re
from functools import partial
from uuid import UUID

from checks.browser_operator import Operator
from checks.identities import INDIA, TENANT
from checks.positive_delivery import Receipt
from scripts.validation.compose_core import client, posture, rejected, require, session
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_viewer import chrome
from src.kestrel.domain.plan import SalesPlan
from src.kestrel.http.contract import decode


def inspect(run, turn, key, final, *, owner=INDIA):
    """Only typed IDs enter this read-only check, via stdin. Never accept raw SQL."""
    require(type(final) is bool and all(type(i) is UUID for i in (turn, key, owner)), "scope")
    state = (
        """t.status='succeeded' AND b.version=2
        AND (SELECT count(*) FROM kestrel.operations o
             WHERE (o.tenant_id,o.turn_id)=(t.tenant_id,t.turn_id))=1
        AND EXISTS (SELECT FROM kestrel.operations o
             WHERE (o.tenant_id,o.turn_id)=(t.tenant_id,t.turn_id)
               AND o.kind='query' AND o.status='succeeded')"""
        if final
        else """
        t.status='running' AND t.stage='plan' AND t.lease_token IS NOT NULL AND b.version=1
        AND t.lease_until>clock_timestamp() AND t.deadline_at>clock_timestamp()
        AND NOT EXISTS (SELECT FROM kestrel.operations o
             WHERE (o.tenant_id,o.turn_id)=(t.tenant_id,t.turn_id))"""
    )
    data = sql(
        run,
        "control",
        f"""
        BEGIN READ ONLY;
        SET LOCAL ROLE k_control_owner;
        SET LOCAL statement_timeout='1000ms';
        SELECT json_agg(item ORDER BY ordinal) FROM (
          SELECT a.transport AS ordinal,
            json_build_array(a.transport,a.call_kind,a.status,a.correlation_id,a.runtime_id,
               a.attempt_id,a.lease_attempt=t.attempt AND a.call_attempt=1,
               t.checkpoint#>'{{attempts,transport}}',t.checkpoint->>'proposal_ref') AS item
          FROM kestrel.turns t JOIN kestrel.threads h USING (tenant_id,thread_id)
          JOIN kestrel.branches b USING (tenant_id,thread_id,branch_id)
          JOIN kestrel.inference_attempts a ON (a.tenant_id,a.turn_id)=(t.tenant_id,t.turn_id)
          JOIN kestrel.principals p ON (p.tenant_id,p.principal_id)=(t.tenant_id,h.owner_id)
          JOIN kestrel.entitlements e ON (e.tenant_id,e.principal_id)=(t.tenant_id,h.owner_id)
          JOIN kestrel.catalogue_releases c ON (c.tenant_id,c.catalogue_id)=(t.tenant_id,t.catalogue_id)
          WHERE current_user='k_control_owner'
            AND t.tenant_id='{TENANT}'::uuid AND t.turn_id='{turn}'::uuid
            AND h.owner_id='{owner}'::uuid AND t.correlation_id='{key}'::uuid
            AND p.disabled_at IS NULL AND e.role_name='business_analyst'
            AND e.can_analyze AND e.read_result AND e.scope_ref='india:v1'
            AND (e.scope_ref,e.policy_revision::text)=(t.admitted_scope,t.admitted_policy)
            AND c.domain='sales' AND c.status='active' AND c.source_revision='synthetic-sales-v2'
            AND t.expected_version=1 AND t.attempt=1 AND t.cancel_requested_at IS NULL
            AND {state}
          ORDER BY a.transport LIMIT 3
        ) question;
        COMMIT;""",
    )
    items = decode(data, 2048)
    require(type(items) is list and 1 <= len(items) <= 2, "admission")
    result = []
    for row in items:
        ordinal, action, status, corr, runtime, challenge, current, count, prop = row
        require(current is True and count == len(items), "position")
        if not final and len(items) == 2:
            require(prop == items[1][5], "proposal binding")
        result.append(Receipt(1, ordinal, action, status, UUID(corr), UUID(runtime), UUID(challenge)))
    return tuple(result)


async def readback(trial, api, turn):
    """Bind both authenticated browser reads to their stored versions and distinct receipts."""
    requested = await api.getTurn(turn_id=str(turn))
    history = await api.listTurns(
        thread_id=requested["thread_id"], branch_id=requested["branch_id"], limit=3
    )
    items = history["items"]
    require(
        len(items) == 2
        and "next_cursor" not in history
        and items[1]["turn_id"] == str(turn)
        and len({item["result_id"] for item in items}) == 2,
        "paired history",
    )
    base = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
    async with client(base, session(trial, "viewer")) as viewer:
        for n, (item, year, amount) in enumerate(
            zip(items, (2025, 2024), ("350.00", "180.00"), strict=True), 1
        ):
            page = await api.getResult(result_id=item["result_id"])
            require(
                item["status"] == "succeeded"
                and item["expected_version"] + 1 == item["committed_version"] == n
                and item["answer"] == f"India net revenue in {year} excluding F was INR {amount}."
                and item["analysis"]
                == page["analysis"]
                == SalesPlan(year=year, excluded=("F",)).analysis()
                and item["result_id"] == page["result_id"]
                and page["rows"] == [[amount]]
                and "next_cursor" not in page,
                "period result",
            )
            await rejected(viewer.getTurn(turn_id=item["turn_id"]), 404)
            await rejected(viewer.getResult(result_id=item["result_id"]), 404)
    require(
        sql(trial.compose, "control", "SELECT count(*) FROM kestrel.inference_attempts") == b"2",
        "exclusive transport count",
    )


async def forward(operator, proc):
    while line := await proc.stdout.readline():
        require(1 < len(line) <= 513 and line.endswith(b"\n"), "operator frame")
        response = await operator.respond(line[:-1])
        proc.stdin.write(response + b"\n")
        await proc.stdin.drain()


async def attached(trial, operator, execute, *, limit=70):
    """One fixed exec stream and one browser action, always joined or held."""
    require(type(limit) is int and limit in (70, 110), "browser cutoff")
    run = trial.compose
    require(re.fullmatch("kestrel-qa-[a-f0-9]{16}", trial.name), "disposable project")
    ref = run("ps", "-q", "worker").stdout.strip().decode("ascii")
    require(re.fullmatch("[a-f0-9]{64}", ref), "one worker")
    process = await asyncio.create_subprocess_exec(
        "docker",
        "exec",
        "-i",
        ref,
        "python",
        "-B",
        "-m",
        "checks.browser_worker",
        "attach",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=514,
        env=trial.env,
    )
    try:
        async with asyncio.timeout(limit):
            require(
                await asyncio.wait_for(process.stdout.readline(), 10) == b"attached\n", "worker channel"
            )
            bridge = asyncio.create_task(forward(operator, process))
            try:
                browser = asyncio.create_task(execute())
                done, _ = await asyncio.wait((bridge, browser), return_when=asyncio.FIRST_COMPLETED)
                if bridge in done:
                    await bridge
                    raise RuntimeError("Browser channel ended early")
                observed = await browser
                process.stdin.close()
                await asyncio.wait_for(bridge, 5)
                require(await asyncio.wait_for(process.wait(), 5) == 0, "closed operator")
            finally:
                if not bridge.done():
                    bridge.cancel()
                if not browser.done():
                    browser.cancel()
                await asyncio.gather(bridge, browser, return_exceptions=True)
            return observed
    finally:
        process.stdin.close()
        if process.returncode is None:
            try:
                await asyncio.wait_for(process.wait(), 3)
            except TimeoutError:
                process.terminate()
                await process.wait()


async def period(trial, api, grant, identity):
    """Called once, only from a reviewed operator, on the original QA worker."""
    run = trial.compose
    require(re.fullmatch("kestrel-qa-[a-f0-9]{16}", trial.name), "disposable project")
    posture(run)
    require(
        sql(run, "control", "SELECT count(*) FROM kestrel.inference_attempts") == b"0", "no prior calls"
    )
    operator = Operator(grant, identity, partial(inspect, run))
    await attached(trial, operator, lambda: asyncio.to_thread(chrome, trial, "period"))
    await readback(trial, api, operator.turn)
    return operator.finish()
