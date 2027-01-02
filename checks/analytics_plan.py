"""Check the analytics edition without loading a GPU, live database or evaluator."""

import csv
from collections import Counter
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "planning/analytics"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def check(rows):
    items = {row["ID"]: row for row in rows}
    assert len(items) == len(rows), "duplicate task"
    required = {"K": 43, "R": 17, "E": 18, "A": 8, "P": 5, "G": 7}
    assert set(items) == {f"{prefix}{i:02}" for prefix, n in required.items() for i in range(1, n + 1)}
    graph = {k: set(r["Depends on"].split()) for k, r in items.items()}
    assert all(d <= items.keys() for d in graph.values())
    ancestors = {}
    for k in TopologicalSorter(graph).static_order():
        ancestors[k] = graph[k].union(*(ancestors[d] for d in graph[k]))
        row = items[k]
        assert all(
            row[f].strip()
            for f in (
                "Owner",
                "Machine",
                "Status",
                "Classification",
                "Acceptance",
                "Next action",
                "Evidence",
            )
        )
        if not k.startswith(("G", "P")):
            assert not any(d.startswith(("G", "P")) for d in ancestors[k]), k
        if k.startswith("G"):
            assert row["Status"] == "Deferred" and not graph[k]
        if k.startswith(("K", "R")) and row["Status"] == "Verified":
            assert row["Prior status"] == "Done" and row["Classification"] == "Completed and reusable"
    for r in read(ROOT / "planning/Backlog.csv"):
        key = r["ID"]
        assert set(r["Depends_on"].split()) <= graph[key], key
        assert (items[key]["Task"], items[key]["Acceptance"]) == (r["Task"], r["Done_when"])
    for r in read(ROOT / "planning/Interactive-Engineering.csv"):
        assert items[r["ID"]]["Task"] == r["Description"]
        assert items[r["ID"]]["Acceptance"] == r["Acceptance_criteria"]
    assert {"A02", "A05", "A06", "A07", "K35", "K36", "R14", "R15"} <= ancestors["K37"]
    assert {"K37", "K38", "K39", "K40", "R16"} <= ancestors["K41"]
    assert {"A05", "P01", "P02", "P03"} <= ancestors["P04"]
    assert {"A03", "A04", "E13", "E17"} <= ancestors["A05"]
    assert {"K41", "R17"} <= ancestors["K43"]
    return graph


def main():
    tasks = read(PLAN / "Tasks.csv")
    graph = check(tasks)
    prior = Counter(r["Prior status"] for r in tasks if r["Stream"] == "Baseline")
    assert prior == {"Done": 47, "Planned": 8, "Blocked": 4, "In progress": 1}
    release = read(PLAN / "Production.csv")
    assert [x["Gate"] for x in release] == [f"GATE-{i:02}" for i in range(1, 16)]
    assert all(set(r["Depends on"].split()) <= graph.keys() for r in release)
    lab = read(PLAN / "Qualification.csv")
    assert [x["ID"] for x in lab] == [f"L{i:02}" for i in range(1, 11)]
    briefs = (PLAN / "Agent-briefs.md").read_text(encoding="utf8")
    drawing = (ROOT / "diagrams/AnalyticsDependencies.mmd").read_text(encoding="utf8").splitlines()
    assert {s.strip() for s in drawing if " --> " in s} == {
        f"{d} --> {k}" for k, ds in graph.items() for d in ds
    }
    for row in tasks:
        assert f"## {row['ID']} · {row['Task']}" in briefs
    print(
        f"PASS {len(tasks)} unique tasks, original gates retained, acyclic graph, 15 release and 10 lab checks"
    )


if __name__ == "__main__":
    main()
