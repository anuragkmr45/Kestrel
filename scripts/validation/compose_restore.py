"""K35. Quiesce and restore into an isolated receiver, then revert the application."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import tempfile
from decimal import Decimal
from pathlib import Path
from time import monotonic

from checks.install import MIGRATIONS
from checks.journey import frozen
from scripts.backup.logical import STORES, approved, backup, require, verified
from scripts.portable.images import ROLLBACK_OVERLAY, release
from scripts.portable.inputs import trusted
from scripts.portable.sealed import private_writer, seal
from scripts.restore.logical import fresh_db, restore
from scripts.validation.compose_boards import MOUNTS, OVERLAYS, fault, fixture, totals, uncertain
from scripts.validation.compose_core import boundary, client, finished, key, posture, rejected, session
from scripts.validation.compose_drafts import posture as bi_posture
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_edits import private
from scripts.validation.compose_isolation import native, withdraw
from scripts.validation.project import ROOT, disposable, docker, loopback
from src.kestrel.adapters.bi_draft import retained

OLD = "kestrel-local/api:rollback-f9d0cd0-safe"
CURRENT = "kestrel-local/api:0.3.0"
APPS = ("api", "worker", "bi-adapter")
CONFIG = "scripts/validation/restore.yaml"


def image(reference, *, received=False):
    require(reference in (OLD, CURRENT), "rehearsal releases")
    record = release()["images"]["previous" if reference == OLD else "api"]
    pin = record["manifest" if received else "index"]
    if received:
        reference = pin
    tag = docker("image", "inspect", "--format", "{{.Id}}", reference).stdout.strip().decode()
    require(tag == pin, "reviewed image")
    # Check exact migration order and bytes of the already-local image with
    # no mounts, egress, application config or access to the target stores.
    check = """from checks.install import MIGRATIONS,ROOT
from hashlib import sha256
import sys
for paths in (*MIGRATIONS.values(), sys.argv[1:]):
    for name in paths: print(name,sha256((ROOT/name).read_bytes()).hexdigest())
"""
    result = docker(
        "run",
        "--rm",
        "--pull=never",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--pids-limit",
        "48",
        "--memory",
        "256m",
        "--cpus",
        "1",
        "--entrypoint",
        "python",
        tag,
        "-B",
        "-c",
        check,
        *ROLLBACK_OVERLAY,
    )
    expected = [
        f"{name} {hashlib.sha256((ROOT / name).read_bytes()).hexdigest()}"
        for paths in (*MIGRATIONS.values(), ROLLBACK_OVERLAY)
        for name in paths
    ]
    require(result.stdout.decode().splitlines() == expected, "incompatible migration or rollback inventory")
    return tag


def validate_release(run, tag):
    for app in APPS:
        ref = run("ps", "-q", app).stdout.strip().decode()
        require(re.fullmatch("[a-f0-9]{64}", ref), "application container")
        info = (
            docker(
                "inspect",
                "--format",
                "{{.Image}} {{.HostConfig.NetworkMode}} {{.HostConfig.ReadonlyRootfs}} {{.State.Health.Status}}",
                ref,
            )
            .stdout.decode()
            .split()
        )
        require(info == [tag, "none", "true", "healthy"], "release posture")


def isolate(source, target, tag, scratch):
    approved(source)
    name = source.name + "_bi-private"
    require(
        target.name != source.name and name in source.volumes and name not in target.volumes,
        "isolated target",
    )
    labels = (
        docker(
            "volume",
            "inspect",
            "--format",
            '{{index .Labels "com.docker.compose.project"}} {{index .Labels "com.docker.compose.volume"}}',
            name,
        )
        .stdout.decode()
        .split()
    )
    require(labels == [source.name, "bi-private"], "private volume owner")
    require(not docker("ps", "-q", "--filter", "volume=" + name).stdout.strip(), "identity store in use")
    # The target has already passed Trial.check_empty. Reuse only this same-host
    # QA identity volume while the source remains stopped. Never share PG data.
    target.env.update(KESTREL_RESTORE_IMAGE=tag, KESTREL_QA_VOLUME=name)
    # Keep using the exact authenticated bytes through the last Compose
    # operation, even if the checkout is updated during recovery.
    overlay = scratch / "restore.yaml"
    with private_writer(overlay) as out:
        out.write(trusted(CONFIG))
        seal(out)
    target.files.append(str(overlay))

    cfg = json.loads(target.compose("config", "--format", "json").stdout)
    for key_, spec in cfg["volumes"].items():
        if key_ == "bi-private":
            require(spec.get("external") is True and spec["name"] == name, "BI binding")
        else:
            require(
                not spec.get("external")
                and spec["name"] == target.name + "_" + key_
                and spec["name"] in target.volumes,
                "separate data",
            )
    require(
        [
            k
            for k, v in cfg["services"].items()
            for mount in v.get("volumes", [])
            if mount.get("source") == "bi-private"
        ]
        == ["superset"],
        "single BI mount",
    )


async def seed(trial, tag, interrupted):
    run = trial.compose
    async with fixture(trial) as (api, prior, saved):
        validate_release(run, tag)
        task = frozen()["turns"][4]
        common = {"thread_id": prior["thread_id"], "branch_id": prior["branch_id"]}
        command = {
            "thread_id": common["thread_id"],
            "idempotency_key": key(),
            "body": {"branch_id": common["branch_id"], "text": task["input"], "expected_version": 4},
        }
        ticket = await api.createTurn(**command)
        created = await finished(api, ticket)
        board = created["dashboard_id"]
        change = {
            "dashboard_id": board,
            "idempotency_key": key(),
            "body": dict(**common, text=task["edit"], base_revision=1, expected_version=5),
        }
        if interrupted:
            fault(run, "drop-layout", "hold-layout")
        updated = await api.reviseDashboard(**change)
        if interrupted:
            await uncertain(run, api, updated, "layout")
            run("stop", "worker")
            require((await api.getDashboard(dashboard_id=board))["revision"] == 1, "pending edit hidden")
            private(run)
            return prior, saved, command, ticket, created, change, updated, None, None
        edited = await finished(api, updated)
        panel = await api.getDashboard(dashboard_id=board)
        require(panel["revision"] == 2 and edited["committed_version"] == 6, "edits")
        totals(run, 2)
        private(run)
        return (prior, saved, command, ticket, created, change, updated, edited, panel)


def identities(run):
    """Compare fixed-size fingerprints without moving operation keys out of their databases."""

    def markers(service, selection):
        return sql(
            run,
            service,
            """
            SELECT encode(sha256(convert_to(string_agg(id::text,',' ORDER BY id),'UTF8')),'hex')
            FROM ("""
            + selection
            + " LIMIT 32) p",
        )

    reads = markers("warehouse", "SELECT operation_id AS id FROM kestrel_jobs.receipts")
    writes = markers("bi-db", "SELECT marker AS id FROM qa_write.witness")
    require(
        len(reads) == len(writes) == 64
        and reads
        == markers("control", "SELECT operation_id AS id FROM kestrel.operations WHERE kind='query'")
        and writes
        == markers(
            "control",
            "SELECT operation_id AS id FROM kestrel.operations WHERE kind IN ('chart','dashboard')",
        ),
        "independent operation keys",
    )
    return reads, writes, markers("control", "SELECT operation_id AS id FROM kestrel.operations")


def counts(run):
    return (
        sql(
            run,
            "control",
            """SELECT (SELECT count(*) FROM kestrel.analysis_states),
          (SELECT count(*) FROM kestrel.idempotency),
          (SELECT count(*) FROM kestrel.operations),
          (SELECT count(*) FROM kestrel.dashboard_revisions),
          (SELECT count(*) FROM kestrel.inference_attempts),
          (SELECT count(*) FROM kestrel.operations WHERE status<>'succeeded')""",
        ),
        sql(
            run,
            "warehouse",
            "SELECT count(*),count(DISTINCT operation_id) FROM kestrel_jobs.receipts WHERE status='ready'",
        ),
        sql(
            run,
            "bi-db",
            "SELECT count(*),count(DISTINCT marker),bool_and(private) FROM qa_write.witness",
        ),
        identities(run),
    )


async def reconnect(trial, tag, records, base):
    run = trial.compose
    prior, saved, command, ticket, created, change, updated, edited, panel = records
    validate_release(run, tag)
    posture(run)
    bi_posture(run, MOUNTS)
    origin = "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]
    await boundary(origin)
    async with (
        client(origin, session(trial, "analyst")) as api,
        client(origin, session(trial, "viewer")) as viewer,
    ):
        require(await api.getTurn(turn_id=prior["turn_id"]) == prior, "saved comparison")
        pages = []
        for rid, expected in ((saved.rank, "350.00"), (saved.fixed, "180.00")):
            page = await api.getResult(result_id=str(rid))
            pages.append(page)
            require(
                len(page["rows"]) == 5
                and sum(Decimal(row[1]) for row in page["rows"]) == Decimal(expected),
                "money",
            )
            await rejected(viewer.getResult(result_id=str(rid)), 404)
        require(retained(saved.rank, saved.fixed, *pages) == saved, "same ordered membership and expiry")
        board = created["dashboard_id"]
        require(await api.getDashboard(dashboard_id=board) == panel, "private panel")
        for previous in (created, edited):
            require(await api.getTurn(turn_id=previous["turn_id"]) == previous, "revision history")
            await rejected(viewer.getTurn(turn_id=previous["turn_id"]), 404)
        await rejected(viewer.getDashboard(dashboard_id=board), 404)
        require(
            await api.createTurn(**command) == ticket and await api.reviseDashboard(**change) == updated,
            "original keys",
        )
        async with native(trial) as check:
            await check(b"ready")
    totals(run, 2)
    private(run)
    require(counts(run) == base, "receipts and witnesses unchanged")


def start(target):
    run = target.compose
    run("up", "--no-start", "--no-build", "--no-deps", "bi-adapter")
    run("up", "-d", "--wait", "--no-build", "--no-deps", "superset", timeout=180)
    run("up", "-d", "--wait", "--no-build", "--no-deps", *APPS, "web")


async def resume_edit(target, records, base):
    origin = "http://127.0.0.1:" + target.env["KESTREL_WEB_PORT"]
    async with client(origin, session(target, "analyst")) as api:
        updated = records[6]
        # Observe the existing turn before presenting either old command.
        result = await finished(api, updated)
        panel = await api.getDashboard(dashboard_id=records[4]["dashboard_id"])
        require(
            result["committed_version"] == 6 and result["dashboard_revision"] == panel["revision"] == 2,
            "pending revision reconciled",
        )
    after = counts(target.compose)
    prior = base[0].split(b"|")
    require(
        prior == [b"5", prior[1], b"16", b"1", b"0", b"1"]
        and after[0].split(b"|") == [b"6", prior[1], b"16", b"2", b"0", b"0"]
        and base[1:] == after[1:],
        "only the original pending layout settled",
    )
    print("PASS K35 one unknown layout settled on its original key, no replacement writes", flush=True)
    return (*records[:7], result, panel), after


async def drill(source, *, interrupted=False, received=False):
    current, previous = (image(ref, received=received) for ref in (CURRENT, OLD))
    require(current != previous, "distinct application releases")
    records = await seed(source, current, interrupted)
    base = counts(source.compose)
    origin = base
    require(base[1:3] == (b"4|4", b"8|8|t"), "original receipts")
    print(
        "PASS K35 source four query receipts, eight private writes, pending edit",
        interrupted,
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="kestrel-recovery-") as folder:
        path = Path(folder).resolve()
        started = monotonic()
        source.compose("stop", "web", *APPS, "superset")
        drained = monotonic()
        pin = backup(source, path)
        with verified(path, pin) as files:
            size = sum(os.fstat(f.fileno()).st_size for f in files.values())
        saved = monotonic()
        print(
            "PASS K35 sealed three archives",
            size,
            "bytes, export ms",
            round((saved - drained) * 1000),
            flush=True,
        )
        with (
            tempfile.TemporaryDirectory(prefix="kestrel-receiver-") as private_dir,
            disposable(*source.files[1:], KESTREL_WEB_PORT=loopback()) as target,
        ):
            isolate(source, target, current, Path(private_dir).resolve())
            run = target.compose
            run("up", "-d", "--no-build", "--wait", *STORES)
            restore(target, path, pin)
            require(counts(run) == base, "cross-store baseline")
            print("PASS K35 fresh PG17 roles, migration ledgers and private witnesses", flush=True)
            start(target)
            if interrupted:
                records, base = await resume_edit(target, records, base)
            await reconnect(target, current, records, base)
            recovered = monotonic()
            print(
                "PASS K35 cold recovery ms",
                round((recovered - started) * 1000),
                "including drain, readback and replay. Zero lost fixture commits.",
                flush=True,
            )
            run("stop", *APPS)
            target.env["KESTREL_RESTORE_IMAGE"] = previous
            run("up", "--no-deps", "--no-build", "--force-recreate", "--wait", "-d", *APPS)
            await reconnect(target, previous, records, base)
            print(
                "PASS K35 previous image, 350/180, two viewers, duplicate suppression. Rollback ms",
                round((monotonic() - recovered) * 1000),
                flush=True,
            )
            require(recovered - started < 1800, "synthetic RTO")
            # Policy changes are isolated on the receiver after the timed
            # recovery and rollback. A fresh grant cannot reactivate old results.
            endpoint = "http://127.0.0.1:" + target.env["KESTREL_WEB_PORT"]
            async with client(endpoint, session(target, "analyst")) as api:
                await withdraw(
                    target,
                    api,
                    records[4]["dashboard_id"],
                    (records[4]["turn_id"], records[7]["turn_id"]),
                    records[1],
                )
            require(counts(run) == base, "no repeat effects during withdrawal")
            require(counts(source.compose) == origin, "origin untouched")
            print("PASS K35 restored native and app withdrawal, no old grant or duplicate", flush=True)


def preflight(source):
    """Refuse even a partly prepared last store. Prove no earlier stores changed."""
    source.compose("up", "-d", "--no-build", "--wait", *STORES)
    for installer in ("migrate", "bi-init"):
        source.compose("run", "--rm", "--no-deps", "-T", installer)
    with tempfile.TemporaryDirectory(prefix="kestrel-preflight-") as folder:
        path = Path(folder).resolve()
        pin = backup(source, path)
        with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as target:
            target.compose("up", "-d", "--no-build", "--wait", *STORES)

            def psql(service, statement):
                return target.compose(
                    "exec",
                    "-T",
                    service,
                    "psql",
                    "-XAtq",
                    "--no-password",
                    "-U",
                    "postgres",
                    "-d",
                    "postgres",
                    "-c",
                    statement,
                ).stdout.strip()

            psql("bi-db", "CREATE ROLE synthetic_block NOLOGIN")
            try:
                restore(target, path, pin)
            except RuntimeError as error:
                require("target already initialized" in str(error), "target refusal")
            else:
                raise RuntimeError("Partially initialized target accepted")
            for name in STORES:
                require(
                    psql(
                        name,
                        "SELECT count(*) FROM pg_database WHERE datname NOT IN "
                        "('postgres','template0','template1')",
                    )
                    == b"0",
                    "no premature creation",
                )
            print("PASS K35 last store unexpected role stopped all before first database creation")
        with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as target:
            target.compose("up", "-d", "--no-build", "--wait", *STORES)
            restore(target, path, pin)
            try:
                restore(target, path, pin)
            except RuntimeError as error:
                require("target already initialized" in str(error), "second restore")
            else:
                raise RuntimeError("Populated restore accepted")
            try:
                fresh_db(target, "warehouse")
            except RuntimeError as error:
                require("unused database" in str(error), "second installer")
            else:
                raise RuntimeError("Populated instance accepted")
            require(
                sql(target.compose, "control", "SELECT count(*) FROM kestrel.principals") == b"6",
                "restored identities",
            )
            print("PASS K35 all three fresh databases restored, populated restore and reinstall denied")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true", help="Test unused and occupied destinations")
    mode.add_argument(
        "--interrupt", action="store_true", help="Drop one native layout response before export"
    )
    args = parser.parse_args()
    with disposable(*OVERLAYS, KESTREL_WEB_PORT=loopback()) as source:
        if args.preflight:
            preflight(source)
        else:
            asyncio.run(drill(source, interrupted=args.interrupt))
