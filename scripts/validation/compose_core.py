"""K11/K18. Disposable Docker deployment with real API, worker, warehouse, SSE and Chrome."""

import asyncio
import json
import subprocess
from uuid import uuid4

import httpx

from checks.journey import frozen
from scripts.validation.project import ROOT, disposable, docker, loopback
from src.kestrel.http.generated.client import KestrelClient
from src.kestrel.http.transport import APIError


def key():
    return str(uuid4())


def require(value, label="core"):
    if not value:
        raise RuntimeError("Docker acceptance failed at " + label)


def session(trial, role):
    token = (
        trial.compose("exec", "-T", "api", "python", "-B", "-m", "apps.session", role)
        .stdout.strip()
        .decode("ascii")
    )
    require(token.count(".") == 2 and len(token) <= 4096, "temporary identity")
    return token


async def rejected(request, status):
    try:
        await request
    except APIError as exc:
        require(exc.status == status, "denial " + str(exc.status))
        return
    raise RuntimeError("Unexpected access")


def client(origin, token):
    return KestrelClient(origin, lambda: token)


async def finished(api, ticket, expected="succeeded"):
    async with asyncio.timeout(25):
        while True:
            turn = await api.getTurn(turn_id=ticket["turn_id"])
            if turn["status"] not in ("running", "queued", "reconciling"):
                require(turn["status"] == expected, "turn " + turn["status"])
                return turn
            await asyncio.sleep(0.12)


async def ask(api, thread, version, text, branch=None, expected="succeeded"):
    args = dict(
        thread_id=thread["thread_id"],
        idempotency_key=key(),
        body={
            "branch_id": branch or thread["root_branch_id"],
            "expected_version": version,
            "text": text,
        },
    )
    ticket = await api.createTurn(**args)
    require(ticket == await api.createTurn(**args), "ticket replay")
    return await finished(api, ticket, expected)


async def series(api, thread, items):
    turns = []
    for n, item in enumerate(items):
        turn = await ask(api, thread, n, item["input"])
        page = await api.getResult(result_id=turn["result_id"])
        data = item["expected"]
        require(turn["committed_version"] == n + 1 and turn["analysis"] == page["analysis"], "state")
        rows = data["rows"] if "rows" in data else [[data["total"]]]
        require(page["rows"] == rows and "next_cursor" not in page, item["id"])
        if "total" in data:
            require("INR " + data["total"] in turn["answer"], "total")
        turns.append(turn)
    return turns


async def boundary(origin):
    async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=6) as http:
        require((await http.get("/healthz")).json() == {"status": "ready"})
        require(
            (await http.get("/readyz")).json() == {"ready": True, "synthetic": True, "inference": "mock"}
        )
        response = await http.get("/")
        csp = response.headers["content-security-policy"]
        require(
            "script-src 'self' 'sha256-" in csp
            and "unsafe-eval" not in csp
            and "frame-ancestors 'none'" in csp
            and "form-action 'none'" in csp
            and 'name="session"' not in response.text
            and 'aria-busy="true"' in response.text,
            "static sign-in guard",
        )
        for name in ["/docs", "/development/session", "/openapi.json", "/operator", "/bi", "/.env"]:
            require((await http.get(name)).status_code == 404, "no privileged path")
        for header in (
            {"Host": "external.invalid"},
            {"Origin": "https://external.invalid"},
            {"Sec-Fetch-Site": "cross-site"},
        ):
            require((await http.get("/readyz", headers=header)).status_code == 403, "loopback")
        bad = await http.get("/v1/threads")
        require(bad.status_code == 401 and "no-store" in bad.headers["Cache-Control"], "no identity")
        dup = await http.get("/v1/threads", headers=[("Authorization", "no"), ("Authorization", "no")])
        require(dup.status_code == 400, "duplicate authorization")
        require((await http.post("/v1/threads", content=b"0" * 65537)).status_code == 413, "limit")


def posture(run):
    for name in ("api", "worker", "control", "warehouse", "web"):
        ref = run("ps", "-q", name).stdout.strip().decode()
        (record,) = json.loads(docker("inspect", ref).stdout)
        host = record["HostConfig"]
        require(
            record["Config"]["User"] not in ("", "0", "root")
            and host["ReadonlyRootfs"]
            and host["CapDrop"] == ["ALL"]
            and host["PidsLimit"] <= 160
            and host["Memory"] > 0
            and host["LogConfig"]["Type"] == "local",
            "isolation",
        )
        if name == "web":
            (binding,) = record["NetworkSettings"]["Ports"]["3080/tcp"]
            require(binding["HostIp"] == "127.0.0.1", "private ingress")
        else:
            require(host["NetworkMode"] == "none" and not host["PortBindings"], "no IP")
        require(all(not m["Destination"].endswith("docker.sock") for m in record["Mounts"]))


async def verify(trial):
    origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
    run = trial.compose
    run("up", "-d", "--wait", "web", "worker")
    posture(run)
    await boundary(origin)
    require(
        run("exec", "-T", "api", "python", "-B", "-m", "apps.session", "other", check=False).returncode
        != 0
    )
    owner = session(trial, "analyst")
    viewer = session(trial, "viewer")
    data = frozen()
    async with client(origin, owner) as api, client(origin, viewer) as excluded:
        thread = await api.createThread(body={"title": "Private sales"}, idempotency_key=key())
        await rejected(excluded.getThread(thread_id=thread["thread_id"]), 404)
        await rejected(excluded.createThread(body={"title": "Restricted"}, idempotency_key=key()), 403)
        turns = await series(api, thread, data["turns"][:4])
        t1, t2, rank, same = turns
        require(same["analysis"]["cohort"]["result_id"] == rank["result_id"], "membership")
        await rejected(excluded.getResult(result_id=t1["result_id"]), 404)
        async with api.getTurnEvents(turn_id=rank["turn_id"]) as res:
            raw = await res.aread()
            require(b"event: turn" in raw and b"succeeded" in raw and len(raw) < 65536, "SSE")
        fork = await api.createBranch(
            thread_id=thread["thread_id"], body={"from_turn_id": rank["turn_id"]}, idempotency_key=key()
        )
        fresh = await ask(api, thread, 0, data["paired"][0]["input"], fork["branch_id"])
        require(
            "INR 270.00" in fresh["answer"] and "cohort" not in fresh["analysis"], "independent rank"
        )
        # A fresh scalar question cannot silently clear this branch's ranking.
        reset = await ask(api, thread, 1, data["turns"][0]["input"], fork["branch_id"], "denied")
        require("result_id" not in reset and "answer" not in reset, "implicit reset")
        empty = await api.createBranch(thread_id=thread["thread_id"], body={}, idempotency_key=key())
        run("stop", "worker")

        def queued():
            return api.createTurn(
                thread_id=thread["thread_id"],
                idempotency_key=key(),
                body={
                    "branch_id": empty["branch_id"],
                    "expected_version": 0,
                    "text": data["turns"][0]["input"],
                },
            )

        discarded = await queued()
        await api.cancelTurn(turn_id=discarded["turn_id"], idempotency_key=key())
        await finished(api, discarded, "cancelled")
        pending = await queued()
        require((await api.getTurn(turn_id=pending["turn_id"]))["status"] == "queued", "worker stopped")
        run("down", "--timeout", "20")
        run("up", "-d", "--wait", "worker", "web")
    async with client(origin, owner) as stale:
        await rejected(stale.listThreads(), 401)
    replacement = session(trial, "analyst")
    async with client(origin, replacement) as api:
        completed = await finished(api, pending)
        require("INR 400.00" in completed["answer"], "resumed query")
        for old in (t1, t2, rank, same):
            require(old == await api.getTurn(turn_id=old["turn_id"]), "version recovery")
        history = await api.listTurns(thread_id=thread["thread_id"], branch_id=thread["root_branch_id"])
        require(len(history["items"]) == 4, "history")
    print(
        "PASS private loopback, denial, T1–4, independent 270, SSE, replay, cancel, cold restart and reauthentication"
    )
    result = subprocess.run(
        ["node", "scripts/live.mjs", origin, "t1"],
        cwd=ROOT / "apps/web",
        input=replacement.encode("ascii"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=90,
    )
    require(result.returncode == 0 and b"PASS K11 real browser" in result.stdout, "Chrome")
    logs = run("logs", "--no-color", "web", "api", "worker").stdout
    require(
        not any(
            word.encode() in logs
            for word in [owner, viewer, replacement, "INR", "Private sales", data["turns"][0]["input"]]
        ),
        "logs",
    )
    print("PASS Chrome analysis, reload, sign out and service log controls")


if __name__ == "__main__":
    with disposable(KESTREL_WEB_PORT=loopback()) as trial:
        asyncio.run(verify(trial))
