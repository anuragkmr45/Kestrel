# Disposable dashboard verification on Docker

This optional K28 comparison runs the Mac's [private CPU application](core.md), [Superset 6.1.0 receiver](bi.md) and two authenticated viewer sessions in a new Compose project. The normal `bi` profile remains read-only. For the native reference see [the private comparison lab](drafts.md).

Build the core images first. Use Linux ARM64 and the independently checked single-platform receiver from [MAC-R05-BI-002](../../parallel/mac/handoffs/bi-archive.md). The QA overlay uses its exact loaded manifest digest. A different base image, a rebuild with different bytes or an AMD64 manifest requires separate verification. After verifying the archive, load it on the matching engine. The QA script uses the existing root Python environment, local Chrome and the web project's installed Playwright. Do not run the overlay manually against a development project.

```sh
docker image load --platform linux/arm64 --input "$ARCHIVE"
docker compose --profile core build control migrate web
.venv/bin/python -B -m unittest tests.contract.test_qa_tiles
.venv/bin/python -B -m scripts.validation.compose_drafts
```

The runner rejects existing state, uses a spare loopback port and pins BI to a temporary metadata store. It resolves T3 and T4 with the actual worker and two user sessions. An operator selects just that ordered pair of receipts. The restricted reader has one physical view and no access to warehouse base tables. Both queries require the current fixture, scope, snapshot and matching receipt plans. An expired or withdrawn parent hides both series. Explicitly forcing each read avoids reuse of the preceding chart data.

Three read-only files configure this receiver for the test. Mutual TLS is required on a private Unix socket. Only two additional fixed POST bodies for chart data are accepted. Changed limits, publication, SQL Lab and arbitrary endpoints are refused. The observer checks the independent grants, the owner and excluded viewer, bounded responses and unchanged metadata. Chrome receives only the two series verified against the result pages. Expected totals are INR 350 and INR 180. The test withdraws only its own parent receipt, verifies empty data, stops its project and removes just its own labelled test volumes. There is no persistent dashboard or model dependency.

If the test fails, keep the ordinary K27 profile and inspect the named failing check. A failed cleanup requires manual review of that generated project. Preserve all existing environments. Do not delete volumes or enable chart write access as a workaround. R12 and K29 require separate evidence before persistent drafts.

## Run the browser journey from an empty project

After the setup above, use the production web build and installed local Chrome with the web project's pinned Playwright dependency.

```sh
.venv/bin/python -B -m scripts.validation.compose_viewer --journey
```

A fresh QA project runs the normal deterministic worker and two separate PostgreSQL data services. Chrome submits T1 through T4, compares every result and signs out. The runner checks the one authorized root and the four original receipts before starting the disposable BI workflow. A second browser signs in, creates the private dashboard, verifies the retained pair and denial, restores a monthly branch and separately ranks 2024 again. It edits the chart, handles a stale revision, checks a direct link under two identities, and tests clarification, feedback and cancellation. Only normalized operation names and bounded stage verdicts leave the browser process. No full recording or credentials are needed. A successful run reports all 15 operations. [MAC-K32-001](../../parallel/mac/handoffs/K32.md) records the deterministic result. Live model acceptance is separate.

## Explore the disposable workspace

Use the same ARM64 receiver, core images and web test dependencies. The launcher always creates a new isolated Compose project. It cannot attach to a saved project. The check below was exercised in headless Chrome. It verifies the active grants, four committed answers, empty dashboard ledger, login, history and sign-out.

```sh
.venv/bin/python -B -m scripts.bootstrap.workspace --check
```

For a manual session use the optional `--open` mode in a private desktop session. This opens a new interactive Chrome window as the synthetic analyst. Leave the terminal open until the window closes. Keep this disposable session supervised. The launcher passes an ephemeral session through a pipe and never prints a bearer or writes a browser profile for reuse.

```sh
.venv/bin/python -B -m scripts.bootstrap.workspace --open
```

The **Private comparison** thread contains the four certified synthetic demonstration questions. Scroll to the fixed 2024 answer, choose **Create private dashboard**, and open the private preview. Switch between both years and the prior year. Use **Edit product chart** to save a separate copy. Only the verified demonstration pair is eligible for a dashboard. Other queries and forks are available but cannot register another pair. Nothing is published.

Sign out or close the tab after the final answer. The launcher also ends the window after ten minutes. The runner then stops and cleans up only the resources allocated for this new QA project. No history survives the disposable run. Use the [ordinary core deployment](core.md) for persistent conversations. Keep the baseline BI profile read-only. The headless test does not verify desktop window interaction or the full ten-minute idle cutoff.
