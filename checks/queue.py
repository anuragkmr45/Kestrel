"""Report the next eligible pilot work on either branch. Never execute peer code."""
import argparse
import csv
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ROLES = {"mac": {"Mac", "Both", "Mac · decision"}, "gpu": {"GPU host", "Both"}}

def read_status(role, ref=None):
    path = f"parallel/{role}/status.json"
    if ref:
        raw = subprocess.check_output(
            ["git", "show", f"{ref}:{path}"], cwd=ROOT, encoding="utf-8")
    else:
        raw = (ROOT / path).read_text(encoding="utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(path)
    for key, item in data.items():
        if item["state"] not in {"working", "blocked", "verified"} or not item["note"].strip():
            raise ValueError(f"Invalid status for {key}")
    return data

def queue(rows, role, states):
    done = set()
    out = []
    index = {r["ID"]: r for r in rows}
    for host, items in states.items():
        for k in items:
            if k not in index or index[k]["Machine"] not in ROLES[host]:
                raise ValueError(f"Wrong owner or scope for {k}")
    for row in rows:
        k, machine = row["ID"], row["Machine"]
        missing = [x for x in row["Depends_on"].split() if x not in done]
        owners = [host for host in ROLES if machine in ROLES[host]]
        verified = [host for host in owners if states[host].get(k, {}).get("state") == "verified"]
        if not missing and set(verified) == set(owners):
            done.add(k)
            continue
        if role not in owners:
            continue
        mine = states[role].get(k, {})
        if missing:
            label = "WAIT " + " ".join(missing)
        elif role in verified:
            label = "WAIT peer"
        elif mine.get("state") == "blocked":
            label = "BLOCKED"
        elif "decision" in machine:
            label = "PREPARE decision"
        else:
            label = "READY"
        out.append((k, label, row["Task"]))
    return out

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("--peer", help="Fetched Git ref for the other machine")
    args = parser.parse_args()
    with (ROOT/"planning/Backlog.csv").open(newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if int(r["Phase"]) <= 5]
    states = {h: read_status(h, args.peer if h != args.role else None) for h in ROLES}
    for key, state, task in queue(rows, args.role, states):
        print(f"{key}  {state:30} {task}")
