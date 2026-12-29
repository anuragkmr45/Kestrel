"""K33 synthetic observer acceptance against a private Docker project."""

import argparse
import asyncio
from uuid import UUID, uuid4

import httpx

from apps.monitor import CAP
from scripts.validation.compose_core import client, finished, key, require, session
from scripts.validation.compose_mock import EXCLUDE, KEEP, evidence, fault_case
from scripts.validation.project import disposable, loopback
from src.kestrel.http.contract import decode


def report(run, role, ident=None):
    args = ("exec", "-T", role, "python", "-B", "-m", "apps.monitor")
    response = run(
        *args,
        "match" if ident else "summary",
        stdin=(str(ident) + "\n").encode() if ident else None,
        check=False,
        timeout=12,
    )
    require(response.returncode == 0 and not response.stderr, "operator read")
    data = decode(response.stdout.strip(), CAP)
    require(data["service"] == role and "snapshot_unavailable" not in data["work"]["alerts"], "snapshot")
    require(
        all(
            label not in response.stdout
            for label in (
                b"Bearer ",
                b"INR ",
                b"synthetic-india",
                EXCLUDE.encode(),
                KEEP.encode(),
                b"correlation_id",
                b"thread_id",
                b"turn_id",
                b"principal_id",
                b"SELECT ",
            )
        )
        and (not ident or str(ident).encode() not in response.stdout),
        "report redaction",
    )
    return data


async def ensure_private(trial):
    origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
    async with httpx.AsyncClient(base_url=origin, trust_env=False) as http:
        for path in ("/metrics", "/observations", "/v1/metrics"):
            require((await http.get(path)).status_code == 404, "no operator HTTP")
        require((await http.get("/v1/threads")).status_code == 401, "denied request")
    args = ("exec", "-T", "api", "python", "-B", "-m", "apps.monitor")
    bad = trial.compose(*args, "match", stdin=b"unexpected\n", check=False)
    require(bad.returncode != 0 and not bad.stdout and b"unexpected" not in bad.stderr, "invalid lookup")


async def verify(trial):
    run = trial.compose
    run("up", "-d", "--wait", "web")
    origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
    await ensure_private(trial)
    owner = session(trial, "analyst")
    forged = uuid4()
    async with client(origin, owner) as api:
        thread = await api.createThread(idempotency_key=key(), body={"title": "Observer"})
        seen = []

        async def accepted(response):
            if response.status_code == 202:
                seen.append(UUID(response.headers["x-request-id"]))

        api._http.event_hooks["response"].append(accepted)
        api._http.headers["X-Request-ID"] = str(forged)

        async def submit(version, question):
            return await api.createTurn(
                thread_id=thread["thread_id"],
                idempotency_key=key(),
                body=dict(branch_id=thread["root_branch_id"], expected_version=version, text=question),
            )

        first = await submit(0, EXCLUDE)
        require(len(seen) == 1 and seen[0] != forged, "server ID")
        require(report(run, "api", forged)["events"]["selected"] == 0, "untrusted ID")
        await asyncio.sleep(5.05)
        stalled = report(run, "api")
        require("queue_pressure" in stalled["work"]["alerts"], "waiting alert")
        require(stalled["events"]["outcomes"]["denied"] >= 1, "denial metric")
        run("up", "-d", "--no-deps", "--wait", "mock", "worker")
        require("INR 350.00" in (await finished(api, first))["answer"], "resumed result")
        a = report(run, "api", seen[0])["events"]
        b = report(run, "worker", seen[0])["events"]
        require(a["http"] == {"createTurn.2xx": 1}, "accepted once")
        require(a["timings"]["authorize"]["samples"] == 1, "authorized once")
        require(b["timings"]["queue"]["max_ms"] >= 5000, "queue delay")
        require(
            {
                "graph.retrieve",
                "graph.preflight",
                "checkpoint.validate",
                "warehouse.execute",
                "graph.verify",
                "graph.complete",
            }
            <= b["timings"].keys(),
            "worker stages",
        )
        require(not a["evicted"] + b["evicted"] + a["dropped"] + b["dropped"], "complete sample")
        print(
            "PASS K33 queue warning, denial, forged ID ignored, matched admission and worker", flush=True
        )
        second = await submit(1, KEEP)
        require("INR 180.00" in (await finished(api, second))["answer"], "simulated result")
        require(evidence(run, second["turn_id"]) == "health/probe,analysis/answered|1|2", "receipts")
        latest = report(run, "worker", seen[1])
        require(
            len(set(seen)) == 2
            and latest["mode"] == "mock"
            and latest["events"]["timings"]["simulation.execute"]["samples"] == 1
            and latest["events"]["timings"]["warehouse.execute"]["samples"] == 1
            and "queue_pressure" not in latest["work"]["alerts"],
            "model and data",
        )
        print("PASS K33 simulated transport, warehouse and durable receipt", flush=True)
        trial.env["KESTREL_MOCK_FAULT"] = "interrupt"
        run("up", "-d", "--no-deps", "--force-recreate", "--wait", "mock")
        await fault_case(api, run, "interrupt")
        paused = report(run, "worker")
        require(
            paused["work"]["counts"].get("model_unknown") == 1
            and "reconcile" in paused["work"]["alerts"]
            and report(run, "worker", seen[0])["events"]["selected"] == 0,
            "durable alert after worker replacement",
        )
        print("PASS K33 interrupted operation outlives the process window", flush=True)
    trial.env["INFERENCE_MODE"] = "remote"
    run("up", "-d", "--wait", "worker", "api", "web")
    require(report(run, "worker")["mode"] == "remote-unavailable", "live path closed")
    async with client(origin, session(trial, "analyst")) as current:
        await fault_case(current, run, "remote")
    require(
        not any(
            label in run("logs", "--tail", "100", "api", "worker").stdout
            for label in (b"Bearer ", b"INR ", EXCLUDE.encode(), str(seen[0]).encode(), owner.encode())
        ),
        "log policy",
    )
    print("PASS K33 private summaries and offline deterministic path", flush=True)


async def dashboards(trial):
    from scripts.validation.compose_drafts import sql
    from scripts.validation.compose_viewer import verify as journey
    from src.kestrel.domain.dashboard import STEPS

    await journey(trial, journey=True)
    marker = sql(
        trial.compose,
        "control",
        """SELECT t.correlation_id
             FROM kestrel.dashboard_revisions d
             JOIN kestrel.operations o USING (tenant_id,thread_id,operation_id)
             JOIN kestrel.turns t USING (tenant_id,thread_id,turn_id)
            WHERE d.revision=1 LIMIT 2""",
    )
    require(len(marker) == 36, "single initial revision")
    trusted = UUID(marker.decode("ascii"))
    api = report(trial.compose, "api", trusted)["events"]
    worker = report(trial.compose, "worker", trusted)["events"]
    require(api["http"] == {"createTurn.2xx": 1}, "dashboard admission")
    require(api["timings"]["authorize"]["samples"] == 1, "dashboard authorization")
    require(
        not api["evicted"] + worker["evicted"] + api["dropped"] + worker["dropped"],
        "complete dashboard sample",
    )
    counts = {key: data["samples"] for key, data in worker["timings"].items()}
    require(
        counts.get("bi.render") == len(STEPS)
        and all(
            counts.get(key) == 1
            for key in ("queue", "bi.resolve", "bi.verify", "bi.compose", "bi.complete")
        ),
        "dashboard sequence",
    )
    print("PASS K33 trusted dashboard admission through every BI stage, no event loss")


if __name__ == "__main__":
    from scripts.validation.compose_boards import OVERLAYS

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--boards", action="store_true", help="Trace the browser journey through private Superset"
    )
    args = parser.parse_args()
    overlays = OVERLAYS if args.boards else ("compose.test.yaml",)
    with disposable(*overlays, "compose.monitoring.yaml", KESTREL_WEB_PORT=loopback()) as project:
        asyncio.run((dashboards if args.boards else verify)(project))
