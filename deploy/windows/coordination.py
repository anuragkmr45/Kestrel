"""Bounded peer check for the GPU checkout. Run as python -B -m deploy.windows.coordination."""
import argparse
import csv
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryFile
from time import time

from checks.queue import ROLES, queue

ROOT = Path(__file__).resolve().parents[2]
PEER = "refs/remotes/peer/dev/mac"
SOURCE = "refs/heads/dev/mac"
BASELINE = "83981155c028a9f3fcc76fe28e5fb700542ba915"
INTEGRATED_BASELINE = "aef1526b8e945612ecde47749e832f494ede97f0"
INBOX = "parallel/mac/handoffs/"
OUTBOX = Path("parallel/gpu/handoffs")
CACHE = Path(".private/gpu-coordination.json")
OID = re.compile("[0-9a-f]{40}")
LIMIT = 256 * 1024
MAX_AGE = 24 * 3600
HANDOFF_STATES = {"ACKNOWLEDGED", "IN_PROGRESS", "BLOCKED", "CHANGE_PROPOSED", "COMPLETED"}


class Invalid(ValueError):
    """Use only constant, display-safe diagnostics."""


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate_json_key")
        result[key] = value
    return result


def document(raw):
    require(len(raw) <= LIMIT, "oversize_metadata")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise Invalid("invalid_json") from None
    require(isinstance(data, dict), "expected_object")
    return data


def local_json(path):
    require(path.is_file() and path.resolve() == path.absolute(), "missing_or_redirected_file")
    with path.open("rb") as source:
        return document(source.read(LIMIT + 1))


def check_plan(rows):
    tasks = {}
    for row in rows:
        task = row["ID"]
        require(re.fullmatch("[KR][0-9]{2}", task) and task not in tasks, "invalid_task_id")
        require(row["Machine"] in ROLES["mac"] | ROLES["gpu"], "unknown_owner")
        require(set(row["Depends_on"].split()) <= tasks.keys(), "missing_or_unordered_dependency")
        tasks[task] = row["Machine"]
    require(tasks, "empty_backlog")
    return tasks


def states(data, role, tasks):
    result = {}
    for name, row in data.items():
        require(tasks.get(name) in ROLES[role], "unassigned_task")
        require(isinstance(row, dict) and row.keys() == {"state", "note"}, "status_schema")
        require(row["state"] in ("working", "blocked", "verified"), "invalid_state")
        note = row["note"]
        require(isinstance(note, str) and note.strip() and len(note) <= 4096, "invalid_note")
        result[name] = row["state"]
    return result


def valid_name(name):
    return (isinstance(name, str) and 0 < len(name) <= 160
            and all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", part) for part in name.split("/")))


def check_index(index, tasks, *, worktree=True):
    for name, item in index.items():
        require(valid_name(name) and isinstance(item, dict), "invalid_record")
        require(item.keys() == {"task", "blob", "reviewed_commit", "response", "status"},
                "invalid_record")
        require(all(isinstance(value, str) for value in item.values()), "invalid_record")
        require(OID.fullmatch(item["blob"]) and OID.fullmatch(item["reviewed_commit"]), "invalid_oid")
        require(item["task"] in tasks and item["status"] in HANDOFF_STATES, "invalid_record")
        require(valid_name(item["response"]) and item["response"].endswith(".md"), "invalid_response")
        if worktree:
            response = ROOT / OUTBOX / item["response"]
            require(response.is_file() and response.resolve() == response.absolute()
                    and 0 < response.stat().st_size <= LIMIT, "missing_response")


def classify(inbox, index):
    changes = {}
    for name, blob in sorted(inbox.items()):
        if name not in index:
            changes[name] = "new"
        elif index[name]["blob"] != blob:
            changes[name] = "updated"
        else:
            changes[name] = index[name]["status"]
    return changes


def git(*args, network=False):
    require(not any(os.getenv(k) for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                                           "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")), "redirected_git")
    env = os.environ | {"GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1",
                        "GIT_ALLOW_PROTOCOL": "ssh", "GIT_SSH_VARIANT": "ssh",
                        "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "
                                           "-o IdentitiesOnly=yes -o ConnectTimeout=8 "
                                           "-o ServerAliveInterval=5 -o ServerAliveCountMax=2 "
                                           "-o ClearAllForwardings=yes -o ForwardAgent=no"}
    try:
        with TemporaryFile() as output:
            subprocess.run(["git", "--no-optional-locks", *args], cwd=ROOT, env=env,
                           stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                           timeout=60 if network else 12, check=True)
            output.seek(0)
            raw = output.read(LIMIT + 1)
    except (OSError, subprocess.SubprocessError):
        raise Invalid("peer_unavailable" if network else "git_check_failed") from None
    require(len(raw) <= LIMIT, "oversize_git_response")
    return raw


def remote_tip(old):
    url = git("remote", "get-url", "mac").strip()
    require(re.fullmatch(rb"kestrel-mac:/[A-Za-z0-9._/-]+/Kestrel", url) and b".." not in url,
            "unexpected_remote")
    listing = git("ls-remote", "--exit-code", "mac", SOURCE, network=True).decode("ascii", "replace").split()
    require(len(listing) == 2 and listing[1] == SOURCE and OID.fullmatch(listing[0]), "invalid_remote")
    tip = listing[0]
    if tip != old:
        # Fetch objects only. Validate the advertised object before advancing a remote-tracking ref.
        git("fetch", "--no-tags", "--no-prune", "--no-recurse-submodules", "--no-write-fetch-head",
            "--no-auto-maintenance", "--refmap=", "mac", SOURCE, network=True)
        git("merge-base", "--is-ancestor", old or BASELINE, tip)
    return tip


def snapshot(sha, tasks):
    path = sha + ":parallel/mac/status.json"
    try:
        size = int(git("cat-file", "-s", path))
    except Invalid:
        raise Invalid("missing_peer_status") from None
    require(0 < size <= LIMIT, "invalid_status_size")
    status = document(git("cat-file", "blob", path))
    summary = states(status, "mac", tasks)
    stamp = int(git("log", "-1", "--format=%ct", sha, "--", "parallel/mac/status.json"))
    return status, summary, stamp, handoffs(sha)


def handoffs(sha, folder=INBOX):
    entries = git("ls-tree", "-rz", sha, "--", folder)
    inbox = {}
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        meta, path = entry.decode("utf-8", "replace").split("\t", 1)
        mode, kind, oid = meta.split()
        name = path.removeprefix(folder)
        require(mode == "100644" and kind == "blob" and path.startswith(folder)
                and valid_name(name) and OID.fullmatch(oid), "invalid_handoff")
        inbox[name] = oid
    return inbox


def receipts(head, tip, inbox, tasks):
    """Only a committed reply to the exact request in the reviewed history counts."""
    folder = OUTBOX.as_posix() + "/"
    replies = handoffs(head, folder)
    require("index.json" in replies, "missing_committed_index")
    index = document(git("cat-file", "blob", replies["index.json"]))
    check_index(index, tasks, worktree=False)
    grouped = {}
    for name, record in index.items():
        grouped.setdefault(record["reviewed_commit"], []).append(name)
    confirmed = {}
    for pin, names in grouped.items():
        try:
            if pin == tip:
                requests = inbox
            else:
                git("merge-base", "--is-ancestor", pin, tip)
                requests = handoffs(pin)
        except Invalid:
            # The last reviewed snapshot may predate a reply during an outage.
            continue
        for name in names:
            record = index[name]
            if requests.get(name) == record["blob"] and record["response"] in replies:
                confirmed[name] = record
    return confirmed, sorted(index.keys() - confirmed.keys())


def gpu_commit():
    require(git("branch", "--show-current").strip() == b"dev/gpu", "wrong_branch")
    head = git("rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
    require(OID.fullmatch(head), "invalid_local_commit")
    return head


def local_changes():
    return bool(git("status", "--porcelain=v1", "--", "parallel/gpu", "planning/Backlog.csv",
                    "checks/queue.py"))


def require_reviewed(sha, anchor):
    """Bind an offline evidence comparison to a frozen point in reviewed Mac history."""
    require(OID.fullmatch(sha) and OID.fullmatch(anchor), "full_commit_required")
    require(git("branch", "--show-current").strip() == b"dev/gpu", "wrong_branch")
    approved = local_json(ROOT / CACHE).get("reviewed")
    require(isinstance(approved, str) and OID.fullmatch(approved), "review_required")
    for old, new in ((BASELINE, anchor), (anchor, sha), (sha, approved), (approved, PEER)):
        git("merge-base", "--is-ancestor", old, new)


def check_peer_ownership(local, peer):
    """Use the owner-approved integration only when both histories contain it.

    The original baseline remains the ancestry and historical evidence anchor.
    Later peer edits to Windows-owned paths still fail the unchanged diff check.
    """
    anchor = BASELINE
    try:
        git("merge-base", "--is-ancestor", INTEGRATED_BASELINE, local)
        git("merge-base", "--is-ancestor", INTEGRATED_BASELINE, peer)
    except Invalid:
        pass  # Older histories retain the original, stricter ownership comparison.
    else:
        anchor = INTEGRATED_BASELINE
    git("diff", "--no-ext-diff", "--quiet", anchor, peer, "--", "planning/Backlog.csv",
        "checks/queue.py", "parallel/gpu", "deploy/windows", "tests/windows", "docs/windows")


def remember(sha):
    path = ROOT / CACHE
    git("check-ignore", "--quiet", "--", CACHE.as_posix())
    require(path.resolve() == path.absolute(), "redirected_cache")
    path.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="ascii") as f:
        json.dump({"reviewed": sha}, f)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def eligible(rows, gpu, mac):
    return {name: label for name, label, _ in queue(rows, "gpu", {"gpu": gpu, "mac": mac})}


def missing_dependencies(labels):
    """Use the master queue's topological verdict, including shared and transitive gates."""
    result = {}
    for name, label in labels.items():
        if label in ("READY", "BLOCKED", "WAIT peer", "PREPARE decision"):
            continue
        prefix, _, ids = label.partition(" ")
        dependencies = ids.split()
        require(prefix == "WAIT" and dependencies and all(re.fullmatch("[KR][0-9]{2}", task)
                                                        for task in dependencies), "unexpected_queue_result")
        result[name] = dependencies
    return result


def changes(previous, current):
    """Expose individual edges even when the consumer remains blocked on a different gate."""
    return {name: sorted(delta) for name, ids in previous.items()
            if (delta := set(ids) - set(current.get(name, [])))}


def check(approve=None, offline=False):
    head = gpu_commit()
    git("merge-base", "--is-ancestor", BASELINE, head)
    dirty = bool(git("status", "--porcelain=v1", "--untracked-files=normal"))
    unpublished = local_changes()
    with (ROOT / "planning/Backlog.csv").open(encoding="utf-8-sig", newline="") as source:
        rows = [row for row in csv.DictReader(source) if int(row["Phase"]) <= 5]
    tasks = check_plan(rows)
    gpu = local_json(ROOT / "parallel/gpu/status.json")
    check_index(local_json(ROOT / OUTBOX / "index.json"), tasks)
    report = {"gpu_commit": head, "gpu": states(gpu, "gpu", tasks)}
    previous = None
    if (ROOT / CACHE).exists():
        previous = local_json(ROOT / CACHE).get("reviewed")
        require(isinstance(previous, str) and OID.fullmatch(previous), "invalid_review")
        git("merge-base", "--is-ancestor", BASELINE, previous)
    old = git("for-each-ref", "--format=%(objectname)", PEER).decode("ascii").strip()
    require(not old or OID.fullmatch(old), "invalid_tracking_ref")
    failure = None
    try:
        if offline:
            raise Invalid("offline")
        if old:
            git("merge-base", "--is-ancestor", previous or BASELINE, old)
        tip = remote_tip(old)
        if previous and not old:
            git("merge-base", "--is-ancestor", previous, tip)
        mac, summary, stamp, inbox = snapshot(tip, tasks)
        check_peer_ownership(head, tip)
        if tip != old:
            git("update-ref", PEER, tip, old or "0" * 40)
    except Invalid as error:
        if not previous:
            raise
        failure = str(error)
        tip = previous
        mac, summary, stamp, inbox = snapshot(previous, tasks)

    confirmed, unconfirmed = receipts(head, tip, inbox, tasks)
    pending = classify(inbox, confirmed)
    stale = bool(failure) or not -300 <= time() - stamp <= MAX_AGE
    reviewed = previous
    labels = eligible(rows, gpu, mac)
    ready = {task for task, state in labels.items() if state == "READY"}
    prior = {}
    withdrawn = []
    if previous:
        before = mac
        if previous != tip:
            before, _, _, old_inbox = snapshot(previous, tasks)
            withdrawn = sorted(old_inbox.keys() - inbox.keys())
        prior = eligible(rows, gpu, before)
    # Another Windows session can commit or edit its evidence while SSH is in flight.
    unpublished = unpublished or local_changes()
    require(gpu_commit() == head, "local_commit_moved")
    if approve is not None:
        require(not failure and not stale and approve == tip, "review_requires_fresh_exact_tip")
        require(git("rev-parse", PEER).decode().strip() == tip, "peer_moved")
        remember(tip)
        reviewed = tip
    report.update(peer=tip, previous_review=previous, reviewed=reviewed, changed=previous != tip,
                  working_tree_changed=dirty or unpublished, local_records_changed=unpublished,
                  unconfirmed_receipts=unconfirmed, withdrawn_since_review=withdrawn,
                  mac=summary, stale=stale, failure=failure, handoffs=pending,
                  needs_ack=[name for name, state in pending.items() if state in ("new", "updated")],
                  open_responses=[name for name, state in pending.items()
                                  if state in HANDOFF_STATES - {"COMPLETED"}],
                  blocked=sorted(task for task, state in labels.items() if state == "BLOCKED"),
                  waiting_for_mac=sorted(task for task, state in labels.items() if state == "WAIT peer"),
                  needs_review=tip != reviewed, ready=[], released=[], waiting_on={},
                  cleared_dependencies={}, reopened_dependencies={})
    if not stale and tip == reviewed and not unpublished and not unconfirmed:
        prior_ready = {task for task, state in prior.items() if state == "READY"}
        report.update(ready=sorted(ready), released=sorted(ready - prior_ready) if previous else [],
                      waiting_on=missing_dependencies(labels))
        if previous:
            pending = missing_dependencies(prior)
            report.update(cleared_dependencies=changes(pending, report["waiting_on"]),
                          reopened_dependencies=changes(report["waiting_on"], pending))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--offline", action="store_true", help="Display the last reviewed snapshot only")
    options.add_argument("--reviewed", help="Confirm a full Mac SHA after inspecting its diff and evidence")
    args = parser.parse_args()
    try:
        report = check(args.reviewed, args.offline)
    except Invalid as error:
        print(json.dumps({"failure": str(error)}))
        return 1
    except (OSError, ValueError, KeyError, TypeError, csv.Error):
        print(json.dumps({"failure": "invalid_local_or_peer_metadata"}))
        return 1
    print(json.dumps(report, indent=2))
    return 2 if report["stale"] else 0


if __name__ == "__main__":
    sys.exit(main())
