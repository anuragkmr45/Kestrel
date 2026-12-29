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

## Qualified synthetic receiver

Run the [ARM64 comparison prerequisites](../deployment/compose-drafts.md) with the exact verified Superset 6.1.0 runtime. Build the application from the same revision as the configuration. Use a spare loopback port and fresh Compose projects. The test controller does this automatically. Run from the repository root.

```sh
docker compose --profile core build control migrate web
.venv/bin/python -B -m unittest tests.contract.test_board_service
.venv/bin/python -B -m scripts.validation.compose_writes
.venv/bin/python -B -m scripts.validation.compose_boards
```

The last test exercises T1 through T5 with the application and both PostgreSQL stores. First it validates the ordinary K27 roles and the single physical view over **one** operator-selected pair of retained result IDs. It then enrolls this exact pair, the installation UUID, account, dataset and reviewed grant fingerprint. Any change of owner, role graph, public grant or connector closes the route. No model, browser, API or worker gets a Superset password, access token or signing key. The receiver and adapter have no IP route. The ordinary core and BI profiles stay read-only for dashboards.

The API can ask for a binding or a verification of a completed revision. Only the worker can request a dispatch. The adapter checks Linux peer credentials and reconstructs the body from a current actor, both result manifests, a live lease and the committed journal. A command must still match after reading the warehouse. No external call runs inside a control transaction. The file permit binds the method, route, raw request bytes, actor, project and target for six seconds. The metadata database consumes the operation marker before the server may accept the write. Layout also requires the observed unmodified, private, empty draft. Losing an acknowledgement never issues another permit for this operation.

The test drops a chart response, stops the worker, checks that no revision is available yet, and resumes by inspecting the native object independently. The second cut drops the layout acknowledgement. The viewer cannot discover, open or query the charts. Both the active revision and its immediate copy source are checked on subsequent logical reads and edits. This involves at most two six-step journals. If an independent native edit changes the source after the last worker check, the next read reports a conflict. The owner can inspect the two versions with the BI operator before choosing how to resolve it. There is no automatic overwrite, cleanup or public share.

The fault tests use separate metadata in memory. Never attach a test overlay to a retained database. The chart and layout fault controls are private files in that one adapter's temporary filesystem. Roll back by leaving out the test overlays. Preserve a failed project if its ownership or cleanup cannot be proved.

### Interrupting the disposable services

Run `.venv/bin/python -B -m scripts.validation.compose_interrupt` with the same prerequisites. This deliberately kills only the named test project's worker and adapter at two dispatch boundaries. It waits for the real lease expiry and the escalation timer. The test controller requires the initial creation to finish exactly once, then requires the interrupted edit to remain uncertain with no second dashboard. It withdraws dashboard permissions on its synthetic account and checks the original reference and audit count. The test-only wrapper is absent from the application image.

The database runner gives unresolved interruption cases a fresh PostgreSQL cluster. They intentionally leave an open operation behind. A live recovery lease must keep the interactive queue busy and prevent background summarization, even when no new writes are permissible.

### Testing concurrent edits

With the same prerequisites run `.venv/bin/python -B -m scripts.validation.compose_edits`. Two new projects test a private source change on either side of promotion. Only this isolated operator can run the synthetic owner command. It has one allowed object and changes just the description. Preserve both copies if the new and original definitions diverge. The receiver never exposes an arbitrary native editing route. See [the K30 report](../../parallel/mac/handoffs/K30.md).

## Opening and revising a private comparison

Build the production web export and the application image as in [core setup](../deployment/core.md). Follow [the ARM64 prerequisites](../deployment/compose-drafts.md), including the pinned receiver. Install the locked web test dependencies and use the existing Chrome channel. From the repository root run `.venv/bin/python -B -m scripts.validation.compose_viewer`. This verified command runs a separate, disposable web project with two accounts and temporary BI metadata. It never runs on the ordinary reader. Set `KESTREL_QA_CAPTURE=1` only to keep local, synthetic panel screenshots in the ignored private directory. No login or session is captured. The production web build is tested locally. This exercise does not qualify production use.

In the synthetic comparison thread, choose **Create private dashboard** after the retained products question. The worker must finish the creation turn before a preview is available. Open the preview and choose **2024 only** to inspect the same five products. **Edit product chart** saves a private copy with a different orientation. A second edit can restore the original orientation as another revision. No edit mutates an earlier chart. On conflict use **Reload dashboard** to review the current values before choosing a new edit. A native conflict requires operator review.

The permanent application path `/bi/dashboard/{dashboard_id}/` returns a private, non-cacheable login shell. The user needs an authorized session even when following a link from a prior revision. A successful v1 dashboard response can include the optional fields `Link` with value `</v1/turns/{turn_id}>; rel="via"` and `Kestrel-Chart-Orientation` with value `horizontal` or `vertical`. No native address, account, model output or secret enters either link. Existing v1 clients may ignore these fields. The viewer requires a single same-origin reference, verifies the committing turn, the typed scope and both ordered source results, then rechecks the revision and both headers before rendering. The preview goes away on hide, sign-out, expiry or failed verification. It hides during each active check at intervals of up to 15 seconds. A browser cannot revoke a copy already seen by a human.

### Inspecting a product

Choose a bar or a product button in the table to see that product's original 2025 rank, both INR values and its change since 2024. Keyboard users can tab to a product and press Enter or Space. Press Escape or choose **Clear selection** to return to the group. The legend keeps the full group totals. **2024 only** hides the current amount and change. A missing comparison is unavailable. A zero is an observed amount.

This selection stays in the open view. It does not rerank the saved cohort, write filters to Superset or send an additional query. An inconsistent ordering across the two series, or a shared order that violates the original revenue and product tie-break, prevents the preview. Reopen through the authorized dashboard after leaving the page.

## Checking revocation

Use the same prerequisites as the viewer check. Run `.venv/bin/python -B -m scripts.validation.compose_isolation`. The harness owns disposable projects, one at a time. It withdraws a Superset role, changes the application grant, opens two revisions in Chrome, interrupts authorized responses, expires a result and withdraws a warehouse receipt. Expect no stale panel, no private response on refusal and no new writes. Reuse the checks for K32 after live qualification. See [R13 observations](../../parallel/mac/handoffs/R13.md).

The private BI listener asks the local adapter for a yes or no decision on the registered comparison before native reads and writes. It uses its existing private volume and Linux peer credentials. Only the receiver UID can use that socket. The peer cannot select an actor or object. Every check binds the same synthetic user under RLS, checks both result receipts and the current warehouse visibility. A failed check, stopped adapter, grant mismatch or authority drift blocks access. The control socket and credentials stay out of Superset. On revocation, keep the old ledger intact. Regranting Kestrel access requires a new authorized analysis.

The browser covers saved answers after leaving the page. Use **Refresh branch** to restore currently visible results. An in-progress turn remains on its original key. A preview check times out after ten seconds, and a pending preview load after thirty seconds. Both deadlines apply to reads only. Automatic access checks hide the panel before waiting for the response. Earlier information already viewed cannot be withdrawn from the person who saw it.

## Required action review

Before reserving a step the worker independently rebuilds its private template. The receiver must observe an active issuance window for that exact request. It rebinds the writer, current operation, lease and sales release at the point of authorization. The adapter keeps no window across restart and never infers permission from the text of a model reply. An unrelated reviewer outage need not stop separate analytical reads.

Run `.venv/bin/python -B -m scripts.validation.compose_guards` against the current local images using the same disposable prerequisites as the isolation check. The test stops its own adapter, confirms safe terminal replay, checks exact PostgreSQL and native witness counts, then withdraws the synthetic release. See [K34 counts](../../parallel/mac/handoffs/K34.md). A known failure before dispatch requires a new deliberate action after recovery. For an unknown marker use the reconciliation procedure above. Never erase a witness or resubmit on ambiguity.
