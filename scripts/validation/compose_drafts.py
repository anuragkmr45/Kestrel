"""K28 ARM64 receiver parity. Fresh synthetic QA project only, no active development databases."""

import asyncio
import json
import subprocess
from contextlib import asynccontextmanager
from decimal import Decimal

from checks.journey import frozen
from scripts.portable.inputs import trusted
from scripts.validation.compose_core import client, key, rejected, require, series, session
from scripts.validation.project import ROOT, disposable, docker, loopback
from src.kestrel.adapters.bi_draft import comparison
from src.kestrel.domain.plan import SalesPlan

RECEIVER = "sha256:9236a71d07eb1b7cb02067afc9b9b13a98dc3e8db4ddfe33e1cf1591236e596a"


def sql(run, service, statement, **parameters):
    database = {
        "warehouse": "kestrel_warehouse",
        "bi-db": "kestrel_bi_meta",
        "control": "kestrel_control",
    }[service]
    args = []
    for name, value in parameters.items():
        args.extend(("-v", name + "=" + str(value)))
    result = run(
        "exec",
        "-T",
        service,
        "psql",
        "-XAtq",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "postgres",
        "-d",
        database,
        *args,
        stdin=statement.encode(),
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Query rejected by QA {service}")
    return result.stdout.strip()


def bind(run, saved):
    saved.current()
    source = trusted("scripts/validation/retained.sql").decode("utf-8")
    sql(
        run,
        "warehouse",
        source,
        ranked=saved.rank,
        fixed=saved.fixed,
        ranked_plan=SalesPlan(population="rank", top_n=5).model_dump_json(),
        fixed_plan=SalesPlan(population="fixed", year=2024, cohort=saved.rank).model_dump_json(),
    )


def users(run):
    result = run("run", "--rm", "--no-deps", "-T", "bi-check", check=False)
    require(result.returncode == 0 and b"PASS K27 independent grants" in result.stdout, "K27 grants")


def read(run):
    result = run("run", "--rm", "--no-deps", "-T", "bi-check", "apps.bi_tiles", check=False)
    if result.returncode:
        where = next(
            (x.decode() for x in result.stderr.splitlines() if x.startswith(b"Tile check refused")),
            "observer",
        )
        raise RuntimeError(where)
    require(len(result.stdout) < 2048, "bounded series")
    data = json.loads(result.stdout)
    require(data["denied"] in ([403, 403], [404, 404]), "both viewers denied")
    print("PASS K28 two owner reads and two zero-byte denials", *data["denied"], flush=True)
    return data["series"]


def counts(run):
    return sql(
        run,
        "bi-db",
        """SELECT (SELECT count(*) FROM slices),(SELECT count(*) FROM dashboards),
        (SELECT count(*) FROM logs),(SELECT count(*) FROM ab_user)""",
    )


def posture(run, extra=()):
    def inspect(name):
        ref = run("ps", "-q", name).stdout.strip().decode()
        return json.loads(docker("inspect", ref).stdout)[0]

    bi = inspect("superset")
    require(
        bi["Image"] == RECEIVER
        and bi["HostConfig"]["NetworkMode"] == "none"
        and bi["HostConfig"]["ReadonlyRootfs"]
        and not bi["HostConfig"]["Privileged"]
        and not bi["HostConfig"].get("PortBindings")
        and "ALL" in bi["HostConfig"]["CapDrop"]
        and "no-new-privileges:true" in bi["HostConfig"]["SecurityOpt"]
        and not any(m["Type"] == "bind" and m["RW"] for m in bi["Mounts"])
        and bi["Config"]["User"] == "1000:1000",
        "receiver",
    )
    mounted = {m["Destination"] for m in bi["Mounts"] if m["Type"] == "bind" and not m["RW"]}
    require(
        mounted == {"/opt/kestrel/lab.py", "/opt/kestrel/reader.py", "/opt/kestrel/bi_query.py", *extra},
        "QA overlays",
    )
    db = inspect("bi-db")
    require(
        db["HostConfig"]["NetworkMode"] == "none"
        and "/var/lib/postgresql/data" in db["HostConfig"]["Tmpfs"]
        and not any(
            m["Type"] in ("volume", "bind") and m["Destination"] == "/var/lib/postgresql/data"
            for m in db["Mounts"]
        ),
        "temporary metadata",
    )


@asynccontextmanager
async def prepared(trial, extra=(), *, full=False, browser_start=None):
    run = trial.compose
    run("up", "-d", "--wait", "web", "worker")
    origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
    async with (
        client(origin, session(trial, "analyst")) as api,
        client(origin, session(trial, "viewer")) as viewer,
    ):
        if browser_start is None:
            thread = await api.createThread(body={"title": "Private comparison"}, idempotency_key=key())
            steps = frozen()["turns"][:4] if full else frozen()["turns"][2:4]
            rank, fixed = (await series(api, thread, steps))[-2:]
            pair = (rank["turn_id"], fixed["turn_id"])
        else:
            require(full, "complete journey required")
            pair = await browser_start(trial, api)
        saved = await comparison(api, *pair)
        await rejected(viewer.getTurn(turn_id=pair[1]), 404)
        run("up", "-d", "bi-init")
        init = run("ps", "--all", "-q", "bi-init").stdout.strip().decode()
        require(docker("wait", init).stdout.strip() == b"0", "BI init")
        bind(run, saved)
        run("up", "--no-deps", "-d", "--wait", "superset", timeout=180)
        posture(run, extra)
        run("run", "--rm", "--no-deps", "-T", "bi-grants")
        users(run)
        require(counts(run) == b"1|0|0|2", "setup")
        yield api, pair, saved


async def verify(trial):
    run = trial.compose
    async with prepared(trial) as (api, pair, saved):
        actual = read(run)
        for kind in ("bar", "table"):
            saved.match(
                [
                    {"product_id": p, "inr_2025": Decimal(a), "inr_2024": Decimal(b)}
                    for p, a, b in actual[kind]
                ]
            )
        users(run)
        require(counts(run) == b"1|0|0|2" and saved == await comparison(api, *pair), "unchanged")
        await asyncio.to_thread(
            subprocess.run,
            ["node", "apps/web/scripts/draft.mjs"],
            cwd=ROOT,
            check=True,
            timeout=60,
            input=json.dumps(actual).encode(),
            capture_output=True,
        )
        print(
            "PASS K28 retained receipts, 350/180, two real Superset queries and Chrome chart/table",
            flush=True,
        )
        require(
            sql(
                run,
                "warehouse",
                """UPDATE kestrel_jobs.receipts SET revoked_at=clock_timestamp()
           WHERE result_id=:'parent'::uuid AND revoked_at IS NULL RETURNING 1""",
                parent=saved.rank,
            )
            == b"1",
            "withdraw parent",
        )
        require(read(run) == {"bar": [], "table": []} and counts(run) == b"1|0|0|2", "withdrawal")
        print(
            "PASS K28 withdrawing parent alone hid both series. No saved dashboards, writes or SQL access",
            flush=True,
        )


if __name__ == "__main__":
    with disposable("compose.drafts.yaml", KESTREL_WEB_PORT=loopback()) as trial:
        asyncio.run(verify(trial))
