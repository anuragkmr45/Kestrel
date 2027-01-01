"""Coordinated promotion of an exact tested snapshot during an idle personal interval."""

import fcntl
import os
import re
import shutil
import tempfile
from pathlib import Path

from scripts.bootstrap.interactive import (
    HUMAN,
    SNAPSHOTS,
    Project,
    git,
    host,
    private_folder,
    require,
    safe,
)
from scripts.validation.project import resources

# Restricted to the existing operator and service state. Never read user content.
CLOSED = b"""
from datetime import UTC,datetime,timedelta
from apps.interactive.install import operator_id,profile
from src.kestrel.store import transaction,service_pool,bind
assert profile()=='live' and __debug__
with service_pool("k_worker",size=1) as pool,transaction(pool) as c:
    bind(c,*operator_id(c),datetime.now(UTC)+timedelta(seconds=15))
    c.execute("SELECT pg_advisory_xact_lock(196023,56)")
    if c.execute("SELECT to_regprocedure('kestrel.live_attachable(uuid,boolean)') IS NOT NULL").fetchone()==(True,):
        assert c.execute("SELECT kestrel.live_attachable(NULL,true)").fetchone()==(True,)
    else:
        # Legacy release. An empty projection can return a falsey tuple for a match.
        assert c.execute("SELECT 1 FROM kestrel.live_sessions WHERE available LIMIT 1").fetchone() is None
        assert c.execute("SELECT 1 FROM kestrel.live_requests WHERE finished_at IS NULL OR phase='unknown' LIMIT 1").fetchone() is None
        assert c.execute("SELECT 1 FROM kestrel.live_service WHERE state IN ('connected','rotating') LIMIT 1").fetchone() is None
    print("idle")
"""


def idle(app):
    result = app.compose("exec", "-T", "worker", "python", "-B", "-", stdin=CLOSED)
    require(result.stdout.strip() == b"idle", "no active or unresolved personal requests")


def deploy(app, before, volumes):
    args = ["--no-deps", "--no-build", "--pull", "never"]
    app.configuration()
    # The original databases and named volumes must retain their identities.
    app.compose("up", *args, "--exit-code-from", "migrate", "migrate", timeout=90)
    app.compose("up", "-d", *args, "--wait", "api", "worker", "web", timeout=100)
    revision, after = app.ensure()
    require(
        all(before[k] == after[k] for k in ("control", "warehouse"))
        and set(resources(app.name)) == volumes,
        "preserved project stores",
    )
    idle(app)
    return revision


def promote(proof, expected, *, prepare_only=False):
    """Refresh only an idle proof first. Personal promotion requires that exact proof."""
    require(
        re.fullmatch("kestrel-live-proof-[a-f0-9]{12}", proof)
        and re.fullmatch("[a-f0-9]{40}", expected),
        "approved integration release",
    )
    private_folder(SNAPSHOTS)
    require(
        git("branch", "--show-current").strip() == b"dev/mac"
        and git("rev-parse", "HEAD").strip() == expected.encode(),
        "reviewed revision",
    )
    with (SNAPSHOTS / "release.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        name = proof if prepare_only else HUMAN
        old = Project(name)
        old_version, before = old.ensure()
        require(expected != old_version, "already installed")
        if not prepare_only:
            test = Project(proof)
            require(test.ensure()[0] == expected, "immutable proof")
            idle(test)
        idle(old)
        baseline = host()
        safe(baseline, baseline)
        volumes = set(resources(name))
        candidate = Project(name)
        candidate.folder = SNAPSHOTS / ((proof if prepare_only else "release") + "-" + expected)
        if not candidate.folder.exists():
            if prepare_only:
                candidate.write_release(expected)
            else:
                shutil.copytree(test.folder, candidate.folder)
        require(candidate.stage(create=False) == expected, "matching pinned application")
        candidate.configuration()
        idle(old)
        try:
            require(deploy(candidate, before, volumes) == expected, "promoted candidate")
            with tempfile.NamedTemporaryFile(mode="w", dir=SNAPSHOTS, delete=False) as selector:
                selector.write(expected)
                selector.flush()
                os.fsync(selector.fileno())
            os.replace(Path(selector.name), candidate.selector)
        except Exception:
            require(deploy(old, before, volumes) == old_version, "restored previous application")
            raise
        require(Project(name).ensure()[0] == expected, "pinned release")
        safe(host(), baseline)
        return expected
