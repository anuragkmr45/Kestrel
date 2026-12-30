"""Run with python -IB tools/monitoring/monitor.py. No database or model clients."""

import fcntl
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from dependency_tracker import claims, counts, freshness, inventory, released, resolve, reviewed_signs
from peer_status import ROOT, git, read, snapshot, synchronize

OUT = ROOT / ".local/monitoring"


def save(path, content):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def pending_shared(tasks):
    return any(
        len(task["owners"]) == 2 and task["state"] in ("working", "partial", "waiting", "blocked")
        for task in tasks.values()
    )


def reviewed_cache(previous, pinned):
    """Recover a newer reviewed LAN snapshot after a gap in monitor runs."""
    if not previous or previous["sha"] == pinned["sha"]:
        return pinned
    base = git("merge-base", previous["sha"], pinned["sha"])
    if base == previous["sha"]:
        return pinned
    if base != pinned["sha"]:
        raise ValueError("review and cached peer diverged")
    return previous


def report(prev, review):
    mac = git("rev-parse", "refs/heads/dev/mac")
    if git("rev-parse", mac + ":planning/Backlog.csv") != review["plan"]:
        raise ValueError("inventory changed, review required")
    rows = inventory(read(mac, "planning/Backlog.csv"))
    if len(rows) != 60 or sum(r["phase"] <= 5 for r in rows.values()) != 52:
        raise ValueError("unexpected scope")
    local = snapshot(mac, "mac", rows)
    local["working_tree"] = []
    try:
        path = ROOT / "parallel/mac/status.json"
        if git("branch", "--show-current") == "dev/mac" and not path.is_symlink():
            observed = claims(path.read_text(), rows, "mac")
            for k, state in observed.items():
                if state in ("working", "blocked") and local["states"].get(k) != state:
                    local["working_tree"].append(k)
                    local["states"][k] = state
    except (OSError, ValueError, TypeError):
        local["working_tree"] = ["invalid status"]
    git("merge-base", "--is-ancestor", review["mac"], mac)
    pinned = {h: snapshot(review[k], h, rows) for h, k in (("mac", "mac"), ("gpu", "peer"))}
    cached = reviewed_cache(prev.get("gpu"), pinned["gpu"])
    if "case_pins" not in cached:
        cached = {**cached, **snapshot(cached["sha"], "gpu", rows)}
    peer, error = synchronize(cached, review, rows)
    hosts = {"mac": local, "gpu": peer}
    signs = reviewed_signs(review["reviews"], pinned, hosts)
    review_gaps = {
        k: sorted(set(v) - set(signs[k])) for k, v in review["reviews"].items() if v != signs[k]
    }
    approved = (
        git("rev-parse", mac + ":parallel/mac/decisions/development.md") == review["authorization"]
    )
    holds = dict(review["holds"])
    for host, data in hosts.items():
        for k, run in data.get("unexpected", []):
            if [host, k, run] not in review.get("resolved_effects", []):
                holds[k] = {
                    "severity": "P0",
                    "owner": host,
                    "problem": "Unexpected effect recorded",
                    "cause": "Unresolved case report",
                    "intervention": True,
                    "action": "Stop affected operation, preserve redacted evidence and notify owner",
                }
    tasks = resolve(
        rows,
        {h: v["states"] for h, v in hosts.items()},
        {h: v["runs"] for h, v in hosts.items()},
        signs,
        rows if approved else (),
        holds,
    )
    shared = [k for k, t in tasks.items() if len(t["owners"]) == 2]
    now = int(time.time())
    issues = []
    for k, t in tasks.items():
        if t["state"] == "blocked":
            b = holds.get(
                k,
                {
                    "severity": "P2",
                    "owner": "/".join(t["owners"]),
                    "problem": "blocked claim or nonpassing case",
                    "cause": "inspect latest case and log",
                    "action": "review and rerun boundary",
                    "intervention": False,
                },
            )
            downstream = {k}
            for code, item in tasks.items():
                if downstream.intersection(item["deps"]):
                    downstream.add(code)
            issues.append(dict(task=k, **b, affected=sorted(downstream - {k})))
    for h, m in hosts.items():
        assigned = [k for k, t in tasks.items() if h in t["owners"]]
        m["assigned"] = len(assigned)
        m["completed"] = [k for k in assigned if h in tasks[k]["accepted"]]
        m["remaining"] = len(assigned) - len(m["completed"])
        m["active"] = [k for k in assigned if m["states"].get(k) == "working"]
        m["blocked"] = [k for k in assigned if tasks[k]["state"] == "blocked"]
        m["available"] = [k for k in assigned if h in tasks[k]["available"]]
        m["environment"] = review["environment"][h]
        m["branch"] = "dev/" + h
        m["age_minutes"] = max(0, (now - m["evidence_time"]) // 60)
        m["freshness"] = freshness(
            now - m["evidence_time"],
            not (error and h == "gpu"),
            pending_shared(tasks),
            any(
                b["severity"] in ("P0", "P1")
                and not tasks[b["task"]]["needs"]
                and h in tasks[b["task"]]["owners"]
                for b in issues
            ),
        )
        m["verified_at"] = prev.get(h, {}).get("verified_at") if error and h == "gpu" else now
    exits = dict(
        re.findall(
            r"^\| (\d) · .*?\|.*?\| (.*?) \|", read(mac, "docs/08-Delivery-plan.md"), re.MULTILINE
        )
    )
    phases = {
        str(p): dict(
            **counts([t for t in tasks.values() if t["phase"] == p]),
            exit=exits[str(p)],
            open=[k for k, t in tasks.items() if t["phase"] == p and t["state"] != "verified"],
        )
        for p in range(8)
    }
    paths = lambda ref: set(git("diff", "--no-renames", "--name-only", review["base"], ref).splitlines())
    return dict(
        timestamp=now,
        **hosts,
        reviewed=review["peer"],
        reviewed_mac=review["mac"],
        review_gaps=review_gaps,
        error=error,
        approved=approved,
        tasks=tasks,
        shared=shared,
        issues=issues,
        phases=phases,
        overall=counts(tasks.values()),
        pilot=counts(t for t in tasks.values() if t["phase"] <= 5),
        released=released(prev.get("tasks", {}), tasks),
        dirty=git("status", "--short", "--branch").splitlines(),
        overlaps=sorted(paths(mac) & paths(peer["sha"])),
        divergence=git("rev-list", "--left-right", "--count", mac + "..." + peer["sha"]).split(),
    )


def show(seq):
    return ", ".join(seq) or "—"


def render(d):
    lines = ["# Kestrel development status", time.strftime("%F %T UTC", time.gmtime(d["timestamp"]))]
    for label in ("overall", "pilot"):
        lines.append("## " + label.title() + " · " + str(d[label]["percent"]) + "%")
        lines.append(show([f"{k} {v}" for k, v in d[label].items() if k != "percent"]))
    lines += [
        "Released dependencies " + show(d["released"]),
        "Uncommitted Mac status (provisional) " + show(d["mac"]["working_tree"]),
        "Pending Windows handoff changes "
        + show(
            [
                p.split("/")[-1]
                for p in d["gpu"].get("changes", [])
                if re.fullmatch(r"parallel/gpu/handoffs/[A-Za-z0-9_.-]+", p)
            ]
        ),
        "Peer evidence stale, retained snapshot · " + d["error"]
        if d["error"]
        else "Restricted fetch succeeded. Activity outside Git unknown.",
    ]
    for h in ("mac", "gpu"):
        m = d[h]
        lines += [
            f"## {m['branch']} · {m['sha'][:10]} · {m['freshness']} ({m['age_minutes']} min)",
            f"{m['assigned']} assigned, {m['remaining']} remaining. Last successful read UTC epoch {m['verified_at']}.",
            m["environment"],
        ]
        for key in ("completed", "active", "blocked", "available"):
            lines.append("- " + key.title() + " " + show(m[key]))
    lines += [
        "## Phases",
        "Phase | Verified | Active | Partial | Ready | Blocked | Waiting | Future | % | Exit evidence | Outstanding",
        "---|---|---|---|---|---|---|---|---|---|---",
    ]
    for p, r in d["phases"].items():
        lines.append(
            f"{p}|{r['verified']}/{r['total']}|{r['working']}|{r['partial']}|{r['ready']}|{r['blocked']}|{r['waiting']}|{r['future']}|{r['percent']}|{r['exit']}|{show(r['open'])}"
        )
    lines += [
        "## Joint acceptance",
        "Task | Mac | Windows | Integration | Missing evidence and owner | Next action",
        "---|---|---|---|---|---",
    ]
    for k in d["shared"]:
        t = d["tasks"][k]
        lines.append(
            "|".join(
                [
                    k,
                    t["hosts"]["mac"],
                    t["hosts"]["gpu"],
                    t["state"],
                    show(t["gaps"]),
                    "Wait for " + show(t["needs"])
                    if t["needs"]
                    else "Accepted"
                    if t["state"] == "verified"
                    else t["gate"],
                ]
            )
        )
    lines += ["## Blockers"]
    if not d["approved"]:
        lines.append("P1 · D01–D11 record changed. Recheck approval scope before releasing work.")
    if d["error"]:
        lines.append("P2 · Check restricted fetch or evidence. Last good peer snapshot retained.")
    if d["gpu"].get("changes"):
        lines.append(
            "P2 · Compare changed Windows evidence with the reviewed commit before accepting new claims."
        )
    for b in d["issues"]:
        lines.append(
            "- {severity} {task} · {owner} · {problem} · {cause}. {action}. Intervention {intervention}. Affects ".format(
                **b
            )
            + show(b["affected"])
        )
    lines += [
        "## Quality and integration",
        "Changed or missing reviewed evidence " + show(
            [f"{task} ({show(missing)})" for task, missing in d["review_gaps"].items()]
        ),
        "Pending review " + show([k for k, t in d["tasks"].items() if t["state"] == "partial"]),
        "Inconsistent claims "
        + show(
            [
                k
                for k, t in d["tasks"].items()
                if "premature claim" in t["gaps"]
                or any(h in t["failed"] and status == "verified" for h, status in t["hosts"].items())
            ]
        ),
        f"Decision register matches reviewed authorization {d['approved']}. Synthetic use only.",
        "Latest nonpassing tasks " + show([k for k, t in d["tasks"].items() if t["failed"]]),
        "Reviewed peer " + d["reviewed"] + ". Pending commits " + show(d["gpu"].get("new", [])),
        "Mac / Windows commits since common ancestor "
        + show(d["divergence"])
        + ". Overlapping paths "
        + show(d["overlaps"]),
        "No merge authorized. Recheck request and response schemas, identity, token and endpoint limits, deadlines, retries, correlation and BI before integration.",
        "Reported case IDs below. Passing fixtures do not qualify live operations.",
    ]
    for h in ("mac", "gpu"):
        lines.append(
            "- "
            + h
            + " "
            + show([k + (" PASS" if ok else " review") for k, (_, ok) in d[h]["runs"].items()])
        )
    return "\n".join(("" if "|" in line else "\n") + line for line in lines) + "\n"


def main():
    os.umask(0o077)
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "run.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Monitor already running. Existing writer retains ownership.")
            return
        path = OUT / "project-status.json"
        prev = json.loads(path.read_text()) if path.exists() else {}
        d = report(prev, json.loads((HERE / "review.json").read_text()))
        event = {
            "heads": [d[h]["sha"] for h in ("mac", "gpu")],
            "error": d["error"],
            "freshness": [d[h]["freshness"] for h in ("mac", "gpu")],
            "overall": d["overall"],
            "issues": d["issues"],
            "provisional": d["mac"]["working_tree"],
            "pending_review": d["gpu"].get("new", []),
            "review_gaps": d["review_gaps"],
        }
        hist = OUT / "monitoring-history.jsonl"
        if event != prev.get("event"):
            save(
                hist,
                (hist.read_text() if hist.exists() else "")
                + json.dumps(dict(event, at=d["timestamp"], released=d["released"]))
                + "\n",
            )
        save(OUT / "project-progress.md", render(d))
        save(OUT / "agent-health.json", json.dumps({h: d[h] for h in ("mac", "gpu")}, indent=2))
        save(
            OUT / "dependency-status.json",
            json.dumps(
                {
                    k: {
                        "state": t["state"],
                        "prerequisites": t["deps"],
                        "waiting": t["needs"],
                        "missing": t["gaps"],
                        "available": t["available"],
                    }
                    for k, t in d["tasks"].items()
                },
                indent=2,
            ),
        )
        if d["approved"]:
            decisions = read(d["mac"]["sha"], "parallel/mac/decisions/development.md")
            decisions = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", decisions)
        else:
            decisions = "Approval record changed. Hold dependent work for review."
        save(OUT / "decision-register.md", decisions + "\n")
        text = render(d)
        save(OUT / "blocked-tasks.md", text[text.index("## Blockers") : text.index("## Quality")])
        save(OUT / "integration-readiness.md", text[text.index("## Quality") :])
        save(path, json.dumps(dict(d, event=event), indent=2) + "\n")
        print(d["overall"], d["error"])


if __name__ == "__main__":
    main()
