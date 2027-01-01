# Kestrel development instructions

Start in [the integrated tracker](planning/Kestrel-Task-Tracker-Integrated.xlsx). Choose a task by stable ID and open its [agent brief](planning/Agent-briefs.md). K and R tasks are equally required. The [CSV](planning/Backlog.csv) contains the static implementation fields. Use the Tasks tab for status, assignee and evidence. Review mirrors that status. Keep a single working tracker on the Mac and distribute snapshots to the Windows team. Return evidence by ID to avoid divergent edits.

1. Check every Depends_on ID and the [decision register](planning/Decisions.csv). Record the named owner for shared roles. K01, K03 and K05 have no predecessors. If a prerequisite or sign-off is missing, record Blocked with the reason and owner. A hold decision never authorizes release or expansion.
2. Work only on the assigned machine and scope. For Both, agree the shared fixture and protocol first, then return one combined report from both hosts. Use synthetic data until R01 allows a real dataset. Keep database credentials off the GPU host.
3. Read the referenced chapters and contracts. Use typed state, scoped receipts and bounded results. Never retry an uncertain write blindly. A mock result cannot close a live integration check. R12 gates persistent dashboard work through K29. R15 defines the drill and K40 proves it. R17 records the database choice even when Oracle is deferred.
4. Test a success and a failure at the changed boundary. Run python -B checks/verify.py with the documented dependencies and the relevant integration suite. Attach a redacted case report, changed files, command, environment, expected and observed results, rollback and unresolved issues. Keep evidence out of traces.
5. Request independent review for state, access, metrics and publication. Update the tracker only after verification. Pass the ID and evidence to the tasks listed under Unblocks.
6. For plan edits, update both workbook tabs, static CSV, briefs, dependency graph, chapters and rendered handbooks together. Run the plan check before publishing matching snapshots and refreshed SHA256SUMS. Ordinary status edits need no change to the static plan.

## Interactive development

Use [the interactive register](planning/Interactive.md) and [E01–E18](planning/Interactive-Engineering.csv) for the separate synthetic expansion. The original 60 IDs, phases, evidence and production gates remain intact. Link new checks by parent and stable ID. Record confirmed incidents, test cases and risks in the [single issue register](docs/operations/interactive-issues.csv).

Mac owns the working workbook. Refresh the extension tabs, review formulas, [dependency diagram](diagrams/InteractiveDependencies.svg), documents and handbook together. Keep binary snapshots in the approved private output area. Return Windows results by ID and retain source revisions. Review the current handoffs before operating a live workspace. Keep the evaluator's questions outside runtime examples. Never mix commissioning, personal answers and reserved assessment results.
