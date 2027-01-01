"""Read Git data only. No checkout, remote script, merge or branch update."""

import subprocess
from pathlib import Path

from dependency_tracker import case_pins, cases, claims, critical_effects

ROOT = Path(__file__).resolve().parents[2]
REF = "refs/remotes/peer/dev/gpu"
BRANCH = "refs/heads/dev/gpu"
GPU = ("parallel/gpu/", "docs/windows/", "deploy/windows/", "tests/windows/")
INTEGRATED_BASELINE = "aef1526b8e945612ecde47749e832f494ede97f0"

# Reviewed extension evidence is retained but never enters the 60-task denominator.
SEPARATE_REVIEWS = {
    ("mac", "I03"): (
        "jan1-fourth-review",
        "bd639ca9548d2a063feffafad209dd4dd8c656901247c5679b1fc88c732c7a05",
    ),
}


# These exact independent reviews confer no ownership or task credit.
INDEPENDENT_REVIEWS = {
    ("gpu", "K06"): (
        "win-pg-source-01",
        "a7d3634835ae01f8d40a86365809cb0a2089431732f8776fb74f9747d760631c",
    ),
    ("gpu", "R15"): (
        "win-binding-01",
        "abc0dc33eae33697c4263755579ae1cf13b04aadab30b715c9bfcbd18ad0010c",
    ),
    # Probe, SDK and isolated store checks through 09f5b92 confer no K24 credit.
    ("gpu", "K24"): (
        "win-trial-store-01",
        "9346e6f3115b3bebe1d365bac1d7397a338526a2e89a9a4a6a05cce515373978",
    ),
    # GPU-K21-021 confirmed the pre-turn hold and the separately completed Mac trial.
    ("mac", "K21"): (
        "mac-model-turn-01",
        "c1374334377e4337c0e2e55a8d066debc3bdbc9354e09073e2829fd3844e153b",
    ),
}


def git(*args):
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "--no-pager", "--no-optional-locks", *args],
        check=True,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=35,
    ).stdout.strip()


def read(ref, path):
    spec = ref + ":" + path
    if int(git("cat-file", "-s", spec)) > 2_000_000:
        raise ValueError("oversize evidence")
    return git("cat-file", "blob", spec)


def owned_runs(host, rows, raw):
    """Independent source reviews cannot award host credit or suppress incident detection."""
    runs = cases(raw)
    pins = case_pins(raw)
    for task in list(runs):
        separate = SEPARATE_REVIEWS.get((host, task))
        if task not in rows and separate == (runs[task][0], pins[task]) and runs[task][1]:
            del runs[task]
            continue
        if task in rows and host in rows[task]["owners"]:
            continue
        review = INDEPENDENT_REVIEWS.get((host, task))
        if task in rows and review and runs[task] == (review[0], True) and pins[task] == review[1]:
            del runs[task]
            continue
        raise ValueError("unexpected case owner")
    return runs


def ownership_base(local, peer, original, run=git):
    """Only the exact owner-approved bilateral integration supersedes the old base."""
    try:
        for ref in (local, peer):
            run("merge-base", "--is-ancestor", INTEGRATED_BASELINE, ref)
    except (OSError, subprocess.SubprocessError, ValueError):
        return original
    return INTEGRATED_BASELINE


def snapshot(ref, host, rows):
    folder = "parallel/" + host + "/"
    states = claims(read(ref, folder + "status.json"), rows, host)
    raw = read(ref, folder + "cases.csv")
    runs = owned_runs(host, rows, raw)
    alerts = sorted(critical_effects(raw))
    handoffs = git("ls-tree", "-r", ref, folder + "handoffs/").splitlines()
    return {
        "sha": ref,
        "states": states,
        "runs": runs,
        "case_pins": case_pins(raw),
        "unexpected": alerts,
        "handoffs": handoffs,
        "evidence_time": int(git("log", "-1", "--format=%ct", ref, "--", folder)),
        "log": git("log", "-10", "--format=%h %ct", ref).splitlines(),
    }


def synchronize(previous, review, rows, run=git, inspect=snapshot):
    step = "connection"
    try:
        if run("remote", "get-url", "gpu") != "kestrel-gpu:Kestrel":
            raise ValueError("unexpected remote")
        adv = run("ls-remote", "gpu", BRANCH).split()
        if len(adv) != 2 or adv[1] != BRANCH:
            raise ValueError("missing branch")
        step = "fetch"
        run(
            "fetch",
            "--no-tags",
            "--no-write-fetch-head",
            "--no-recurse-submodules",
            "--no-auto-maintenance",
            "gpu",
            BRANCH + ":" + REF,
        )
        ref = run("rev-parse", REF)
        if adv[0] != ref:
            raise ValueError("peer advanced")
        step = "ancestry or ownership"
        run("merge-base", "--is-ancestor", previous.get("sha", review["peer"]), ref)
        run("merge-base", "--is-ancestor", review["peer"], ref)
        base = ownership_base(run("rev-parse", "refs/heads/dev/mac"), ref, review["base"], run)
        paths = run("diff", "--name-only", "--no-renames", base, ref).splitlines()
        if any(not p.startswith(GPU) for p in paths):
            raise ValueError("scope deviation")
        step = "evidence"
        data = inspect(ref, "gpu", rows)
        if not data["states"] and previous.get("states"):
            raise ValueError("empty peer")
        data["changes"] = run("diff", "--name-only", review["peer"], ref).splitlines()
        data["new"] = run("log", "--format=%h", review["peer"] + ".." + ref).splitlines()
        return data, None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        return previous, step
