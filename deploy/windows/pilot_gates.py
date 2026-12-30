"""Read the committed pilot prerequisites locally. No network, approval, execution or Git writes."""
import argparse
import csv
import io
import sys

from . import coordination as peer

ACTIONS = ("K19", "R08", "K21", "R11", "K22", "K23", "R09", "K25", "K26",
           "K27", "K28", "R12", "K30", "R13", "K32", "K33", "K34", "K35", "K36", "R14")


# Inspect the Mac-owned interruption prerequisites to support its one supervised
# worker. This does not allow a Windows status record, operator access or a trial.
SUPPORT = ("K24",)


def prerequisites(task, rows):
    tasks = peer.check_plan(rows)
    peer.require((task in ACTIONS and tasks.get(task) in peer.ROLES["gpu"])
                 or (task in SUPPORT and tasks.get(task) == "Mac"), "unassigned_action")
    deps = {r["ID"]: r["Depends_on"].split() for r in rows}
    remaining = list(deps[task])
    visited = set()
    while remaining:
        key = remaining.pop()
        if key in visited:
            continue
        visited.add(key)
        remaining.extend(deps[key])
    return {(key, host) for key in visited for host, owners in peer.ROLES.items() if tasks[key] in owners}


def missing(task, rows, confirmed):
    return sorted(key + "/" + host for key, host in prerequisites(task, rows)
                  if confirmed[host].get(key) != "verified")


def reviewed_evidence(task, rows, remote, current):
    """An unreviewed fetch can withdraw a prerequisite but cannot newly satisfy one."""
    reviewed = peer.local_json(peer.ROOT / peer.CACHE).get("reviewed")
    peer.require(isinstance(reviewed, str) and peer.OID.fullmatch(reviewed), "review_required")
    if reviewed != remote:
        peer.git("merge-base", "--is-ancestor", peer.BASELINE, reviewed)
        peer.git("merge-base", "--is-ancestor", reviewed, remote)
        policy = peer.git("diff", "--name-only", "--no-ext-diff", "-z", reviewed, remote, "--",
                          "planning/Backlog.csv", "planning/Decisions.csv", "parallel/mac/decisions")
        peer.require(not policy, "review_required")
        prior = peer.document(peer.git("cat-file", "blob", reviewed + ":parallel/mac/status.json"))
        peer.states(prior, "mac", peer.check_plan(rows))
        for key, host in prerequisites(task, rows):
            if host == "mac":
                peer.require(prior.get(key) == current[key], "review_required")
    return reviewed


def check(task):
    head = peer.gpu_commit()
    remote = peer.git("rev-parse", "--verify", peer.PEER + "^{commit}").strip().decode("ascii")
    for oid in (head, remote):
        peer.require(peer.OID.fullmatch(oid), "bad_commit")
        peer.git("merge-base", "--is-ancestor", peer.BASELINE, oid)
    plan = "planning/Backlog.csv"
    raw = peer.git("cat-file", "blob", head + ":" + plan)
    peer.require(raw == peer.git("cat-file", "blob", remote + ":" + plan), "review_changed_backlog")
    rows = [r for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))) if int(r["Phase"]) <= 5]
    tasks = peer.check_plan(rows)
    confirmed, records = {}, {}
    for role, oid in (("gpu", head), ("mac", remote)):
        path = f"parallel/{role}/status.json"
        records[role] = peer.document(peer.git("cat-file", "blob", oid + ":" + path))
        confirmed[role] = peer.states(records[role], role, tasks)
    blockers = missing(task, rows, confirmed)
    if blockers:
        raise peer.Invalid("waiting_for " + " ".join(blockers))
    reviewed = reviewed_evidence(task, rows, remote, records["mac"])
    peer.require(peer.gpu_commit() == head, "local_commit_moved")
    peer.require(peer.git("rev-parse", peer.PEER).strip().decode("ascii") == remote, "peer_moved")
    return head, reviewed


def human():
    """Development-only use of the verified pilot. This check never creates access."""
    head, reviewed = check("K34")
    peer.require(peer.git("rev-parse", peer.PEER).strip().decode("ascii") == reviewed, "review_required")
    for owner, commit, tasks in (("gpu", head, ("K19", "K21", "R08", "K25", "K32", "K33", "K34")),
                                 ("mac", reviewed, ("R08", "K24", "K25", "K32", "K33", "K34"))):
        data = peer.document(peer.git("cat-file", "blob", f"{commit}:parallel/{owner}/status.json"))
        peer.require(all(data.get(key, {}).get("state") == "verified" for key in tasks), "human_prerequisites")
    peer.require(peer.gpu_commit() == head and peer.git("rev-parse", peer.PEER).strip().decode("ascii") == reviewed,
                 "human_heads_changed")
    return head, reviewed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=ACTIONS + SUPPORT)
    try:
        action = parser.parse_args().task
        gpu, mac = check(action)
        print("Prerequisites verified", action, "gpu", gpu[:12], "mac", mac[:12])
    except (peer.Invalid, KeyError, ValueError) as error:
        sys.exit(str(error) if isinstance(error, peer.Invalid) else "invalid_plan")
