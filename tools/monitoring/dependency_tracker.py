"""Pure master-task accounting. Evidence belongs to one host and one run."""

import csv
import hashlib
import json
from collections import Counter
from graphlib import TopologicalSorter
from io import StringIO

OWNERS = {
    "Mac": ("mac",),
    "Mac · decision": ("mac",),
    "Both": ("mac", "gpu"),
    "GPU host": ("gpu",),
    "Target site": (),
}


def unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("duplicate record")
    return d


def inventory(raw):
    rows = {}
    for r in csv.DictReader(StringIO(raw)):
        k = r["ID"]
        if k in rows or r["Machine"] not in OWNERS:
            raise ValueError("duplicate or invalid task")
        rows[k] = {
            "owners": OWNERS[r["Machine"]],
            "phase": int(r["Phase"]),
            "deps": r["Depends_on"].split(),
            "title": r["Task"],
            "gate": r["Done_when"],
        }
    graph = {k: r["deps"] for k, r in rows.items()}
    if any(d not in rows for ds in graph.values() for d in ds):
        raise ValueError("missing dependency")
    return {k: rows[k] for k in TopologicalSorter(graph).static_order()}


def claims(raw, rows, host):
    obj = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(obj, dict):
        raise TypeError("invalid status")
    for k, v in obj.items():
        if (
            k not in rows
            or host not in rows[k]["owners"]
            or not isinstance(v, dict)
            or v.get("state") not in ("working", "verified", "blocked")
            or not isinstance(v.get("note"), str)
            or not v["note"].strip()
        ):
            raise ValueError("invalid claim")
    return {k: v["state"] for k, v in obj.items()}


def critical_effects(raw):
    # Historical effects remain open until a reviewed disposition supersedes the run.
    return {
        (r["case_id"], r["run_id"])
        for r in csv.DictReader(StringIO(raw))
        if r["unexpected_effects"] not in ("", "0")
    }


def case_pins(raw):
    """Bind every row for a task, including earlier starter and paired cases."""
    reader = csv.DictReader(StringIO(raw))
    fields = reader.fieldnames
    if not fields or len(fields) != len(set(fields)):
        raise ValueError("invalid case header")
    pins = {}
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("incomplete case row")
        task = row["case_id"]
        digest = pins.setdefault(task, hashlib.sha256())
        digest.update(json.dumps(row, sort_keys=True).encode() + b"\n")
    return {task: digest.hexdigest() for task, digest in pins.items()}


def reviewed_signs(reviews, pinned, current):
    """Preserve existing signatures only when their supporting evidence is unchanged."""
    signs = {task: dict(record) for task, record in reviews.items()}
    for task, record in signs.items():
        for host in ("mac", "gpu"):
            if host not in record:
                continue
            old, live = pinned[host], current[host]
            expected = old["case_pins"].get(task)
            if (
                old["states"].get(task) != "verified"
                or not expected
                or live.get("case_pins", {}).get(task) != expected
                or tuple(old["runs"].get(task, ())) != (record[host], True)
                or tuple(live["runs"].get(task, ())) != (record[host], True)
            ):
                del record[host]
        if record.get("joint"):
            path = record["joint"].split()[-1]
            before, after = pinned["mac"]["handoffs"], current["mac"]["handoffs"]
            if not any(line.endswith("\t" + path) and line in after for line in before):
                del record["joint"]
    return signs


def cases(raw):
    result, seen = {}, set()
    for r in csv.DictReader(StringIO(raw)):
        key = (r["case_id"], r["run_id"])
        if not all(key) or key in seen:
            raise ValueError("invalid case identity")
        seen.add(key)
        ok = (
            r["verdict"].split()[:1] in (["PASS"], ["PASS."])
            and r["unexpected_effects"] == "0"
            and bool(r["expected_result_ref"] and r["observed_result_ref"])
        )
        result[key[0]] = (key[1], ok)
    return result


def counts(tasks):
    c = Counter(r["state"] for r in tasks)
    n = c.total()
    return dict(
        total=n,
        percent=round(100 * c["verified"] / n, 2) if n else None,
        **{s: c[s] for s in ["verified", "partial", "working", "ready", "blocked", "waiting", "future"]},
    )


def resolve(rows, states, runs, reviews, decisions, holds):
    tasks = {}
    for k, r in rows.items():
        missing = [d for d in r["deps"] if tasks[d]["state"] != "verified"]
        owners = r["owners"]
        status = {h: states[h].get(k, "missing") for h in owners}
        sign = reviews.get(k, {})
        gaps, passed, failed = [], [], []
        for h, s in status.items():
            run, ok = runs[h].get(k, ("", False))
            if run and not ok:
                failed.append(h)
            if s == "verified" and ok and run == sign.get(h):
                passed.append(h)
            else:
                gaps.append(h + " " + ("requires reviewed PASS" if s == "verified" else s))
        if len(owners) == 2 and not sign.get("joint"):
            gaps.append("joint acceptance")
        if k not in decisions:
            gaps.append("decision evidence")
        if missing and "verified" in status.values():
            gaps.append("premature claim")
        if missing or k not in decisions:
            passed.clear()
        if r["phase"] > 5:
            state = "future"
        elif k in holds or failed or "blocked" in status.values():
            state = "blocked"
        elif missing:
            state = "waiting"
        elif not gaps and owners:
            state = "verified"
        elif "verified" in status.values() or any(k in runs[h] for h in owners):
            state = "partial"
        elif "working" in status.values():
            state = "working"
        else:
            state = "ready"
        tasks[k] = dict(
            **r,
            state=state,
            hosts=status,
            accepted=passed,
            failed=failed,
            needs=missing,
            gaps=gaps,
            evidence=sign,
            available=[
                h
                for h in owners
                if status[h] == "missing" and not missing and state in ("partial", "ready", "working")
            ],
        )
    return tasks


def freshness(age, reachable, waiting, critical):
    if age is None:
        return "unknown"
    if age >= 5400 and critical:
        return "verify activity if no known long operation"
    if age >= 3600 and waiting:
        return "investigate handoffs"
    if not reachable or age >= 1800:
        return "stale"
    return "recent"


def released(before, tasks):
    return [k for k, r in tasks.items() if before.get(k, {}).get("needs") and not r["needs"]]
