"""Read the committed pilot prerequisites locally. No network, approval, execution or Git writes."""
import argparse
import csv
import io
import sys

from . import coordination as peer

ACTIONS = ("K19", "R08", "K21", "R11", "K22", "K23", "K25", "K26", "K27", "K33", "K35", "K36", "R14")


def missing(task, rows, confirmed):
    tasks = peer.check_plan(rows)
    peer.require(task in ACTIONS and tasks.get(task) in peer.ROLES["gpu"], "unassigned_action")
    deps = {r["ID"]: r["Depends_on"].split() for r in rows}
    remaining = list(deps[task])
    visited, blockers = set(), set()
    while remaining:
        key = remaining.pop()
        if key in visited:
            continue
        visited.add(key)
        remaining.extend(deps[key])
        for host, machines in peer.ROLES.items():
            if tasks[key] in machines and confirmed[host].get(key) != "verified":
                blockers.add(key + "/" + host)
    return sorted(blockers)


def check(task):
    peer.require(peer.git("branch", "--show-current").strip() == b"dev/gpu", "wrong_branch")
    head = peer.git("rev-parse", "--verify", "HEAD^{commit}").strip().decode("ascii")
    remote = peer.git("rev-parse", "--verify", peer.PEER + "^{commit}").strip().decode("ascii")
    for oid in (head, remote):
        peer.require(peer.OID.fullmatch(oid), "bad_commit")
        peer.git("merge-base", "--is-ancestor", peer.BASELINE, oid)
    plan = "planning/Backlog.csv"
    raw = peer.git("cat-file", "blob", head + ":" + plan)
    peer.require(raw == peer.git("cat-file", "blob", remote + ":" + plan), "review_changed_backlog")
    rows = [r for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))) if int(r["Phase"]) <= 5]
    tasks = peer.check_plan(rows)
    confirmed = {}
    for role, oid in (("gpu", head), ("mac", remote)):
        path = f"parallel/{role}/status.json"
        doc = peer.document(peer.git("cat-file", "blob", oid + ":" + path))
        confirmed[role] = peer.states(doc, role, tasks)
    blockers = missing(task, rows, confirmed)
    if blockers:
        raise peer.Invalid("waiting_for " + " ".join(blockers))
    return head, remote


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=ACTIONS)
    try:
        action = parser.parse_args().task
        gpu, mac = check(action)
        print("Prerequisites verified", action, "gpu", gpu[:12], "mac", mac[:12])
    except (peer.Invalid, KeyError, ValueError) as error:
        sys.exit(str(error) if isinstance(error, peer.Invalid) else "invalid_plan")
