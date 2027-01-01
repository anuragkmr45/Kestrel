"""K36. A disposable local CPU stack and distinct, restricted development identities."""

import asyncio
import json
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from apps.qa_load import STAGES
from scripts.portable.images import USERS, VARIANTS, engine, locked_services, present, release
from scripts.validation.compose_core import ask, client, key, posture, rejected, require
from scripts.validation.compose_drafts import sql
from scripts.validation.compose_mock import EXCLUDE, KEEP, evidence
from scripts.validation.compose_monitor import report
from scripts.validation.compose_received import observed, validate
from scripts.validation.project import ROOT, Trial, disposable, loopback, resources

OVERLAYS = ("compose.test.yaml", "scripts/validation/load.yaml")
ISSUE = """from apps.qa_load import roster
from apps.session import issue
import json
print(json.dumps([issue(p.role) for p in roster()]))
"""


def sessions(trial, count):
    # Keep credentials inside private pipes. Never include stderr, argv or
    # the returned value in any artefact or exception.
    raw = trial.compose("exec", "-T", "api", "python", "-B", "-c", ISSUE, timeout=30).stdout
    require(len(raw) <= count * 4096, "session limit")
    values = json.loads(raw)
    require(
        len(set(values)) == len(values) == count
        and all(re.fullmatch(r"[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+", s) for s in values),
        "distinct sessions",
    )
    return values


def origin(trial):
    return "http://127.0.0.1:" + trial.env["KESTREL_WEB_PORT"]


def pinned_builds():
    """Use the same reviewed API, web and database builds as the current Mac pilot."""
    engine()
    refs = release()["images"]
    for role in ("api", "web", "postgres"):
        require(present(refs[role]["index"], USERS[role]), "missing approved local build")
    return {name: refs[role]["index"] for name, role in VARIANTS["test"].items()}


@contextmanager
def paired_project(*files, **env):
    # Do not remove evidence when an offered operation might be unsettled.
    trial = Trial(files, **env)
    trial.check_empty()
    try:
        yield trial
    except BaseException:
        trial.compose("stop", "--timeout", "15", timeout=65)
        raise
    else:
        trial.remove()
        require(not resources(trial.name) and not trial.compose("ps", "-aq").stdout, "stage retired")


@contextmanager
def pinned_project(count, *, paired=False):
    extra = ("scripts/validation/browser.yaml",) if paired else ()
    roles = pinned_builds()
    with tempfile.TemporaryDirectory() as private:
        path = Path(private) / "load-images.yaml"
        path.write_bytes(locked_services(roles))
        project = paired_project if paired else disposable
        with project(
            *OVERLAYS, *extra, str(path), KESTREL_QA_USERS=str(count), KESTREL_WEB_PORT=loopback()
        ) as trial:
            validate(trial, roles)
            yield trial, roles


@contextmanager
def stage(count, *, check_seed=False, worker=True, paired=False):
    require(type(paired) is bool and (not paired or worker), "load route")
    require(type(count) is int and count in STAGES, "approved stage")
    require(shutil.disk_usage(ROOT).free >= 20 * 1024**3, "storage reserve")
    with pinned_project(count, paired=paired) as (trial, roles):
        run = trial.compose
        run("up", "-d", "--no-build", "--pull", "never", "--wait", "control", "warehouse")
        run("run", "--rm", "-T", "--no-deps", "migrate")
        setup = ("run", "--rm", "-T", "--no-deps", "migrate", "apps.qa_load")
        require(run(*setup).stdout.strip() == f"READY {count}".encode(), "new identities")
        if check_seed:
            require(run(*setup, check=False).returncode != 0, "occupied load instance")
        require(
            sql(
                run,
                "control",
                """SELECT count(*),count(DISTINCT p.principal_id)
             FROM kestrel.principals p JOIN kestrel.entitlements e USING(tenant_id,principal_id)
             WHERE subject LIKE 'synthetic-load-%' AND p.disabled_at IS NULL
             AND role_name='business_analyst' AND scope_ref='india:v1'
             AND can_analyze AND read_result AND NOT view_dashboard AND NOT edit_dashboard""",
            )
            == f"{count}|{count}".encode(),
            "analysis-only grants",
        )
        run(
            "up",
            "-d",
            "--no-build",
            "--pull",
            "never",
            "--wait",
            "web",
            *(() if paired else ("mock",)),
            *(("worker",) if worker else ()),
        )
        if worker:
            posture(run)
        expected = {"api", "migrate", "web", "control", "warehouse", "mock"}
        if paired:
            expected.remove("mock")
        observed(run, roles, expected | ({"worker"} if worker else set()))
        require(
            run(
                "exec", "-T", "api", "python", "-B", "-m", "apps.session", "analyst", check=False
            ).returncode
            != 0,
            "ordinary role unavailable in load profile",
        )
        yield trial


async def verify(trial):
    first, second, *_ = sessions(trial, 5)
    run = trial.compose
    async with client(origin(trial), first) as owner, client(origin(trial), second) as other:
        thread = await owner.createThread(idempotency_key=key(), body={"title": "Synthetic load"})
        await rejected(other.getThread(thread_id=thread["thread_id"]), 404)
        initial = await ask(owner, thread, 0, EXCLUDE)
        next_turn = await ask(owner, thread, 1, KEEP)
        require(
            "INR 350.00" in initial["answer"] and "INR 180.00" in next_turn["answer"],
            "simulation amounts",
        )
        require(
            evidence(run, next_turn["turn_id"]) == "health/probe,analysis/answered|1|2",
            "ordered dispatches",
        )
        await rejected(other.getResult(result_id=next_turn["result_id"]), 404)
        await rejected(other.getTurn(turn_id=initial["turn_id"]), 404)
        require((await other.listThreads())["items"] == [], "private history")
        for service in ("api", "worker"):
            data = report(run, service)
            require(data["mode"] == "mock" and not data["work"]["alerts"], "scoped observer")
        print(
            "PASS K36 five analysis-only identities, fresh installer, cross-user denial, 350/180 and one simulated dispatch"
        )


if __name__ == "__main__":
    with stage(5, check_seed=True) as project:
        asyncio.run(verify(project))
