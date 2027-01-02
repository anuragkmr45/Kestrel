# Working plan for Kestrel Analytics

Use the Mac working workbook Kestrel-Analytics.xlsx under the private output area. Keep it out of public Git. The original integrated workbook and its 60 static tasks, the prior Mac workbook, the interactive register and the issue history remain intact. This edition supersedes their priority ordering for new work. [Tasks.csv](Tasks.csv) is the reviewed edition snapshot. [Agent briefs](Agent-briefs.md) apply before any historical assignment in [Prior-work.csv](Prior-work.csv).

## Start here

1. Mac works on integration/llmpanel-mac. Confirm A01 default parity, run independent E03–E08 and E15 controls, review E17, and measure A06 with synthetic data. Recheck permissions, history, SQL and draft isolation. Capture one positive and one adverse case, source revision, expected and actual result, rollback and owner per ID.
2. Windows preserves dev/gpu in a separate local branch without changing its checkout. Fetch eval/llmpanel-windows through restricted Git into an isolated worktree. Read evaluation/llmpanel/README.md. Return host evidence by ID. The Mac cannot attest to Windows uncommitted files or run remote commands through the Git-only channel. Keep the previous control attempt disabled. Do not start a service to satisfy a tracker row.
3. Pair only after current identity, scope, model, application and rollback evidence is reconciled. A04 is analytics transport only. A05 is a single authorized run by the existing evaluation owner, with original questions and independent reference SQL unchanged. Require all overlapping thresholds and zero serious errors. A new run needs a reviewed changed candidate and valid commissioning scope.
4. Complete A02, A06, A07 and A08 before K37. External site work, business approval, test access and clean installation must be recorded as explicit dependencies. K38–K41 cover production approval. K42, R17 and K43 are subsequent expansion. P01–P05 do not block the direct route. G01–G07 are outside delivery.

## How to record progress

The Tasks sheet is the sole editable work-status view. Filter by stream, phase, machine and owner. Status describes current evidence or required work. Prior status is fixed. Verified means the stated scope passed and does not grant deployment permission. Recheck preserves a prior result while the changed boundary awaits validation. A blocked dependency prevents new sign-off. Keep any historical passes when rechecking a descendant. Retain negative results. A no-go for the challenger is a completed experiment.

The baseline includes 47 done, four blocked, one working and eight planned tasks. Its 60 decisions are 26 reusable, 14 production requirements, 13 modifications, five external holds and two areas of possible panel overlap. No original task is purely generic hosting. Device telemetry in K33 and serving in K21 may be covered only in part. Keep analytics admission, scoped access, incident response and verification. Seven future product items are separate and receive no completion credit.

Review the [full graph](../../diagrams/AnalyticsDependencies.mmd), [production gates](Production.csv), [lab gates](Qualification.csv), and [issues](../../docs/operations/interactive-issues.csv). E01 now starts at the real catalogue dependency K20. I01–I08 remain parent streams. The original gate graph is retained and extended. Pilot evidence is never an automatic production certificate.

## Preservation and rollback

Windows acknowledged the change at 90eee4e. The Windows-local preserve/custom-gpu-windows-20270102 branch points to 2dc3f4e. The earlier Mac snapshot of the same name points to a31ff2f. Compare commit IDs across machines. Keep both snapshots. Windows fetched the kit at 315a502. No host validation has been claimed.

Mac frozen refs under preserve/custom-gpu- with suffix 20270102 pin mac to ae3d99b, windows to a31ff2f and published-windows to d977fe2. Additional windows-control024 and windows-control025 refs pin d7c41a6 and 2dc3f4e. Restricted SSH supplied the Windows commits. The separate evaluation branch started from the Windows snapshot through CONTROL-024. Development worktrees never replace the operating checkout. Keep main at the reviewed baseline unless a separate release PR is approved.

For rollback leave the current operating checkout in place, retire any approved lab instance with a known terminal result, and select the prior signed local release. Revalidate identities and service health without replaying unsettled work. Retain history, receipts, previous workbooks and all worktrees. No force update, cleanup of unrelated files or replacement of remote refs.

## Checks

Run python -B checks/verify.py for the historical plan and python -B checks/analytics_plan.py for this edition. Run python -B -m unittest tests.contract.test_analytics_providers after provider changes. The full contract suite uses unittest discovery under tests/contract. Verify independent security and production approvals before promoting any evidence. Keep the reviewed snapshots and checksums synchronized at publication.
