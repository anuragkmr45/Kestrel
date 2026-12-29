# Private dashboard recovery

Applies to the synthetic K29 ledger. The ordinary reader has no user-facing writer. The single-use R12 lab remains a separate test. An unknown outcome never authorizes a new POST.

## Normal sequence

The application admits only a specific creation command after a checked India comparison. The revision route requires the latest logical revision and the current branch version. An ordinary chat edit returns `revision_required`. The API reserves the idempotency key before locking the dashboard and branch. A different request on the same key conflicts. A repeated request can return the original ticket, including after success. The synthetic profile supports exactly two chart templates and an orientation change. Each version gets private copies of both charts.

The worker checks both grants and both original receipt pages. It commits one versioned intent and dispatch cursor at a time. The steps are the two previews, creation of the product chart and values table, creation of an unpublished dashboard and placement of those charts on the new dashboard. Superset 6.1.0 applies chart membership during the layout update. Each step has its own marker, normalized request digest, owner and source binding. Only result references, immutable definitions and receipts enter the control journal. The content and permission checks occur outside its transactions. Database time, lease tokens and current entitlements govern the next transition.

The last step requires independent native reads, the original ordered results and viewer checks. For an edit the worker rechecks the old native version before promotion. It takes locks in dashboard, turn, branch and operation order. The migration couples the pointer, append-only revision, chart map, analytical state, answer, branch version and terminal event in one transaction. Neither the API nor worker can directly change the pointer. An old link resolves only the latest verified revision. Turn history retains the revision number at the time of success. A later independent native edit is detected on re-read. This does not provide a distributed transaction with Superset.

## Lost reply or interrupted worker

1. Leave the turn in `reconciling`. Preserve the previous verified link. Do not create a replacement chart, reissue an uncertain request, change its idempotency key or clear the journal.
2. A replacement worker verifies the original intent, lease and grant. Only independent lookup of the existing marker is allowed for an issued operation. A single matching, current observation can settle it. An absent, truncated, ambiguous, stale or mismatched observation stays pending. Each later dispatch requires a new lease with budget, no cancellation and a distinct unissued step.
3. Inspections back off from one second to thirty seconds. After two minutes of uncertainty a single private audit row records `reconcile_dashboard` and `review_required`. An interrupted or revoked identity must not be reused to investigate. The revocation guard separately fences the lease and requests review.
4. An authorized operator works in the isolated environment. Correlate the audit reference to the control turn and pending operation. Check the registered installation, version, marker, request digest, owner, dataset, chart associations, grants, private flag and saved source receipts. Compare the owner and excluded sessions. Retain references in the private incident record only. Never move IDs, raw payloads, access tokens or logs into Git.
5. If access or the receiver is unavailable, restore the same approved installation and allow the observer to run. If the evidence is inconclusive, keep the hold and escalate to the BI and data owners. Manual settlement or deletion is outside this procedure. A confirmed native conflict preserves the previous logical revision and quarantines the unreferenced copy. A fresh edit requires an explicit user choice after reviewing the current source.
6. Cancellation or deadline expiry waits for issued effects to be reconciled. A stopped turn never advances the logical revision. No automated deletion runs. Before any separate cleanup, prove ownership, retention expiry and absence of references to each object.

## Verification and rollback

```sh
.venv/bin/python -B checks/isolated_pg.py --app-only --pattern test_dashboard_ledger.py
```

The fault suite exercises a real API and two disposable PostgreSQL 17 databases with a controlled BI double. It does not qualify a live deployment. On failure, stop the optional adapter and new dashboard admissions, preserve both stores and the metadata archive, and recover with compatible code and the same migration ledger. Never remove migration 011 from an installed database or force an older binary past the ledger check.
