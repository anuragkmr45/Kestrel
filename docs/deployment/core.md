# Kestrel CPU development stack

For the immutable ARM64 development release, follow the [offline receiver and isolated trials](../installation/offline-mac.md).

The default project is `kestrel-mac`. This isolated development profile uses the D01 synthetic data and D04 local identities. It cannot log into an organization or publish dashboards. PostgreSQL performs the calculations. The deterministic planner can run without a model or a GPU. The UI labels simulated model behavior. Keep the [native checks](../../CONTRIBUTING.md) available for comparison.

## Build and start

Use a compatible Docker Engine with Compose, a clean reviewed checkout, the [pinned Linux image indexes](../../deploy/docker/images.lock.json) and approved dependency sources. Run in the repository root. ARM64 on Docker Desktop 29.5.3 and Compose 5.1.4 was exercised on the Mac. Validate other platforms separately. The commands that build images can use network access to approved package repositories. Starting the local images uses a never-pull policy.

```sh
docker compose --profile core config --quiet
docker compose --profile core build control migrate web
docker compose --profile core up -d --wait
docker compose --profile core ps -a
curl --noproxy '*' -fsS http://127.0.0.1:3080/readyz
```

Open [the local workspace](http://127.0.0.1:3080/) in a private browser tab. The only published port binds IPv4 loopback. To change it, set KESTREL_WEB_PORT to an unused unprivileged port before running Compose and use that port in this URL. The hostname and Origin must match the loopback address. The gateway rejects cross-origin requests. It sends only the approved headers to the private API, streams server events and never receives a database or issuer socket.

In a private terminal obtain a short-lived credential. Paste the output into the masked field. Do not save or forward it. Keep shell tracing off and exclude the credential from terminal recordings and shared logs.

```sh
docker compose --profile core exec -T api python -B -m apps.session analyst
```

The choices are analyst, regional, viewer, administrator and steward. Access to objects is independently checked. An administrator does not inherit another user's private workspace. The test issuer rotates when the API restarts. Sign in again after recreation or after 15 minutes. Results, state and thread history are read from the [persistent stores](database.md). The process does not persist browser credentials.

Try the following questions in one thread, then fork from the ranking for the final question.

1. Show India revenue in 2025.
2. By month, versus 2024.
3. Top five products in 2025.
4. How did those five do in 2024?
5. On the fork ask “Rank the top five products again in 2024.”

The total is INR 400. The monthly comparison distinguishes unavailable from zero. The 2025 ranking totals INR 350 and the same ordered products in 2024 total INR 180. The independent 2024 ranking totals INR 270.

## Check, restart and stop

The one-shot installer should exit successfully. PostgreSQL, the separate FastAPI process, leased worker and web gateway should stay healthy. The data volumes and private sockets survive normal shutdown. A new API requires a new session. Changes to schema history or database major cause startup refusal. Preserve volumes and use compatible images during investigation.

```sh
docker compose --profile core down --timeout 30
docker compose --profile core up -d --wait
```

Do not remove volumes when switching versions. A core shutdown does not shut down a separately enabled optional service. Stop all profiles used by that project together. Do not start duplicate projects on the same host port.

## Frontend iteration

```sh
docker compose -f compose.yaml -f compose.mac.yaml --profile core build web
docker compose -f compose.yaml -f compose.mac.yaml --profile core up -d --wait web
```

Only `apps/web/app` is mounted read-only. Rebuild after changes to generated clients or dependencies. Fast Refresh uses a same-origin WebSocket. Its generated files live in container memory. Chrome may report that React cannot reconstruct development stacks with eval disabled. Fast Refresh, state retention and the application itself were tested with this restriction. The normal runtime uses a production Next.js static export and a script hash policy. To switch back run `docker compose --profile core up -d --wait web` without the overlay.

## Isolated verification

Build the optional test image once. The Python wrapper for this test uses only the standard library and the Docker CLI. It supplies a fresh random QA project, refuses pre-existing volumes and runs the test image against the API and worker. It removes only its own checked test resources. Never apply the test overlay to an existing deployment. The temporary operator socket is shared only by the two QA processes and no database is mounted in the runner.

```sh
docker compose -f compose.yaml -f compose.test.yaml --profile test build tests
python3 -B -m scripts.validation.compose_test
```

With the optional native development dependencies, Chrome and the web test packages installed, use these further checks. Run them sequentially on the 16 GiB Mac. Keep a reserve of at least 20 GiB and an additional 10 GiB for native synthetic database tests.

```sh
.venv/bin/python -B -m scripts.validation.context
.venv/bin/python -B -m scripts.validation.compose_core
.venv/bin/python -B -m scripts.validation.compose_history --browser
.venv/bin/python -B -m scripts.validation.compose_hot
```

The browser test checks real result pages, persistence, authorization, event replay, idempotency, a stopped worker and cold restart. The hot reload test modifies a temporary source copy and verifies that Chrome preserved an unsent field. See [Superset checks](bi.md) for the independent CPU reader. No Windows credentials or model files are needed.

For a conversation command with a missing response, choose **Retry same request** once or **Refresh branch** to check for a saved turn. The retry reuses the command key and exact payload. If the window closes or a second reply is lost, reread the branch before resuming. The prompt disappears when you leave the conversation. It does not save command keys to browser storage.

With the private BI test images installed, run `.venv/bin/python -B -m scripts.validation.compose_admission` from the repository root. Chrome drops the first successful create and edit replies in a disposable project. The check compares both replays, the PostgreSQL receipts, private dashboard and revision counts, ordered product values and the two totals. For the full synthetic journey use `.venv/bin/python -B -m scripts.validation.compose_viewer --journey`. These are isolated mock-model checks.

The history rehearsal also needs the compatible prior API from the [recovery guide](../operations/recovery.md). It reads 100 private messages through Chrome, switches the isolated API to its previous reader, records one more admission and returns to the current reader. No worker starts in this rehearsal. The final legacy page checks the branch version and active operation again before enabling commands. Even empty or single-page histories require that second read. Any change clears the window and requires a refresh. Current-reader navigation does not add a legacy probe.

### Long conversations

Open a saved thread to see up to 25 recent messages in reading order. **Older messages** replaces the page and clears any displayed result or private preview. Earlier messages are read-only. Choose **Latest messages** to refresh the branch and reply. If new messages push earlier ones off the screen, choose **Refresh history** before browsing back. Send or clear any unsent text before changing pages.

The prior API opens at the beginning. Choose **Next messages** to reach the end. Replies become available after a final check of the branch version and active request. A changed branch or expired page requires a fresh read. A withdrawn session requires signing in again.

## Optional CPU simulation

Use the same built API image. Start the checked projected-response fixture after building the core images. Start the mock only with INFERENCE_MODE set to mock, the default.

```sh
docker compose --profile core --profile mock up -d --wait
docker compose --profile core --profile mock ps -a
```

Start a new analysis with “Show India net revenue in 2025 excluding product F.” Expect INR 350. Then ask “Keep these filters for 2024.” Expect INR 180 with the exclusion preserved. The first operation is deterministic. The second can call the simulator for a period-only structured proposal. Both use verified PostgreSQL results. The CPU fixture measures UTF-8 bytes and never claims model quality or tokenizer equivalence.

With the same opening question, try “For 2024, keep these filters.”, “2024 ke liye ye filters rakho.” or “2024 के लिए यही फ़िल्टर रखें।” The deterministic planner and simulator accept a small set of complete instructions to change the year on an ungrouped analysis. They preserve exclusions, reject combined actions and leave ranking and dashboard operations on their own paths. These examples exercise one development family. They do not establish general language coverage.

A private client directory carries an ephemeral certificate and bearer available only to the simulation and worker. Never back up, distribute or inspect its contents in shared logs. The service has no IP network or database mounts. Once idle with no pending inference, recreate the mock after 20 hours or 4,096 reservations. A stale socket or failed handshake can fail an individual follow-up. Stop the fixture cleanly before switching to plain deterministic mode. Do not equate a restart with a termination receipt.

```sh
docker compose --profile core --profile mock down --timeout 20
```

With INFERENCE_MODE=remote, use only the core profile. The private paired route is gated. The readiness response reports remote-unavailable and core keeps deterministic planning. No remote transmission or simulated generation occurs. A live connection requires the independent runtime, transport, reservation and identity checks in the [GPU handoff](../../parallel/mac/handoffs/K24.md).

Use `.venv/bin/python -B -m scripts.validation.compose_mock` for the disposable fault suite. Only its test overlay accepts service fault names. After an ambiguous generation, preserve the original attempt and use the retirement procedure. Ordinary restart, timeout or a replacement worker cannot free the reservation. The fault tests deliberately leave such attempts unsettled in their isolated test projects before scoped cleanup.

For an isolated analyst demonstration with chart creation and copy-on-write editing, see [Explore the disposable workspace](compose-drafts.md#explore-the-disposable-workspace). Its data, approvals and dashboard history never attach to this persistent project.

For private API and worker timing summaries, queue alerts and read-only incident checks see [local observations](../operations/observations.md). The optional overlay runs inside the two existing services.

### Reading result pages

**View results** rechecks access and displays the saved analysis and its snapshot. Use **Find in this page** to filter the current ordered rows by their displayed source values. **Rows with missing values** selects rows containing a null cell. Zero remains an observed amount. Combine the controls or choose **Clear filters**. The controls do not change the saved analysis, submit a question or calculate a subtotal. Only **Next rows** requests another page. It replaces the current rows and resets both controls.

A changed result, unit, analytical field, snapshot or non-advancing page prevents display. Refresh the branch to obtain a fresh authorized view. A denied page ends the private session. An expired result requires a new authorized analysis.
