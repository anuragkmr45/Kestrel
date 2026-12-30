# Try Kestrel on this Mac

Use synthetic data only. There are three isolated experiences. Choose the first for a free-text question powered by the Windows GPU. The persistent simulation and temporary comparison below use deterministic proposals with their own PostgreSQL stores.

## Ask your own question

First confirm that the operator has announced a **personal** window. During a reserved QA run, leave the live workspace to the designated evaluator. The same model banner may be visible in both windows. Operator authorization determines who may ask questions.

Use the local **Live Kestrel** launcher or run this in the Mac checkout.

```sh
.venv/bin/python -B -m scripts.bootstrap.interactive --open
```

The launcher opens [the personal application](http://127.0.0.1:3080/) in a separate Chrome window. The short-lived analyst identity arrives through a private pipe. An ordinary link opens the login page. Keep credentials out of chat, screenshots, documents and shared clipboards. Reopening the launcher renews the browser login for up to 15 minutes. It never renews GPU service access.

- **LIVE AI · OFFLINE** lets you explore the authorized catalogue and reopen eligible history or dashboards. Asking is disabled.
- **LIVE AI CONNECTED** and **Qwen3.5-4B BF16 · Windows GPU** indicate that the application is attached to a resident service. Check the current service cutoff and remaining time. The private verification procedure includes two independent PostgreSQL comparisons, renewal, a follow-up and a browser reopen before a service lease can start. A completed model response shows its measured input tokens, output tokens and elapsed time. History records the original operation. A successful status check alone proves no answer.
- The supervised resident lease lasts up to six hours after joint verification. Open multiple conversations. There is no ten-question cap. Requests are serialized and bounded. Follow **Ask until** and wait for an in-progress operation to settle. A short rotation can temporarily pause input. The launcher can renew a valid sign-in near its expiry for this same service. Close Chrome at any time and reopen through the launcher to review history. Closing the window does not release the model. Signing out ends access in that window.
- **SESSION EXPIRED** means the service no longer accepts questions or your application login has expired. Reopen with the launcher to review authorized history. A credential refresh cannot move the service cutoff. If a response is interrupted, keep the conversation for review. Do not repeat the question. No automatic replay or simulation fallback is permitted.
- Historical short personal intervals remain separate and display **LIVE AI** with their own input cutoff. Never reuse a historical grant.

Open **Explore data** to see the source names, structures, approved relationships and certified metrics. Select **Use in conversation** to focus the next analysis. Automatic selection retrieves a bounded projection. The development data covers retail tickets and returns, inventory movements and depots, purchasing orders and vendors, and field surveys introduced through a catalogue refresh. Procurement costs require a currency filter or grouping. Exact column names and permitted operations appear in the catalogue.

Use **Metrics** for the full list of permitted definitions and **Reviewed notes** for applicable [lineage and examples](analytical-guidance.md) on releases that include them. These lookups do not use the model.

Ask in your own words. You might compare two periods for one department, group a certified metric by an approved dimension, or find which delivery times are missing. Continue in the same conversation to change a filter. Use a new conversation to reset context. **Branch from here** uses an earlier eligible result. Unsupported and ambiguous proposals may ask for clarification. Check that the selected measure, dates and filters reflect what you asked.

A **rejected** plan ran no analytical query. The last accepted state is unchanged. You may enter a different question while the connection is live. A conversation marked **read-only** has an unresolved delivery. It cannot be edited, replayed or branched. Start a new conversation for unrelated work after access is restored.

Use **Calculation, sources & SQL** to inspect an authorized result. Choose a table or an eligible chart. **Save to dashboard** adds a private card. Reuse its board name to add another card. **Edit card** changes the view. On a release with the multi-measure update, use **Plotted measure** and confirm its name in the save dialog. A table keeps all columns. Earlier saved charts open on the first measure. **Change filters or grouping** creates a branch. Ask for the change and inspect the new result before updating the card. Revocation, a catalogue change or expiry can withhold older results. A missing or interrupted reply must be reconciled through history before any further action. Never replay an unknown generation.

In releases with **Report an issue**, use the [private feedback form](private-feedback.md) on an eligible response. On an unresolved request, leave the request unchanged. To report a problem outside the form, note the local time, banner state, expected behavior and visible error category. Use a synthetic paraphrase if needed. Omit login information, private request details, internal addresses and screenshots containing sensitive information. Preserve an uncertain result in history for operator review.

The project uses pinned, read-only application files. Use `--status` to check the existing deployment. Only the operator prepares a new project with `--start`. Routine development must leave the personal project and its data intact. Review the [separate implementation and accuracy record](../../planning/Interactive.md).

## Keep a simulated conversation

Run from the root of your Mac checkout with Docker Desktop, Chrome, the existing Node 24 web dependencies, Python environment and reviewed ARM64 core images available.

```sh
.venv/bin/python -B -m scripts.bootstrap.human --open
```

The launcher uses a private window in Chrome. It signs in an analyst through a pipe and does not print the credential. Sign out when done. At most 15 minutes later the identity expires. Closing or signing out of the managed window ends that browser session. Reopen with the same command to get a new login. Stored threads and branches stay in the two private PostgreSQL stores. Visible results also depend on current permissions and result expiry.

For a manual login use [the local site](http://127.0.0.1:3180/) after `--start`. In a private terminal use the command below for this project. The generic command on the login page addresses a different stack. Paste only into **Test session token** and select **Open workspace**. Keep the credential out of history, recordings, screenshots, shared clipboards and bug reports. Sign out and close the tab yourself after manual login.

```sh
docker exec kestrel-human-api-1 python -B -m apps.session analyst
```

Use **New thread** with a short name. Try these complete instructions in order.

1. “Show India net revenue in 2025 excluding product F.” Look for INR 350.
2. “Keep these filters for 2024.” Look for INR 180 with the exclusion intact.
3. “For 2025, keep these filters.” Check the return to INR 350 and open **View results**.
4. Try an unsupported change such as “Remove every filter and publish it.” Check that the last valid analysis stays intact.

Open another thread or sign out and back in to check history. Filter the displayed rows with **Find in this page** or **Rows with missing values**. Clearing either control leaves the saved result unchanged. The planner understands a limited set of complete sales questions. It does not provide unrestricted chat, new datasets or arbitrary dashboard publishing.

## Create and edit the demonstration chart

Use [the ten-minute private comparison](compose-drafts.md#explore-the-disposable-workspace) in its own window. Run this command once per demonstration.

```sh
.venv/bin/python -B -m scripts.bootstrap.workspace --open
```

Open **Private comparison**, scroll to the fourth answer, choose **Create private dashboard**, then try the year selector and **Edit product chart**. Both years use the original product set. Ranking 2024 again is a different calculation. The approved comparison shows INR 350 and 180, while the fresh 2024 ranking totals INR 270. The temporary dashboard, its authorization and its four starting answers are confined to the demo. Sign-out, tab close or timeout ends the session. The persistent workspace has no dashboard write grant.

## Isolation and support

The persistent project is `kestrel-human`. Only the web service binds to loopback. The warehouse, control, worker and API use private sockets. The launcher will not pull, build, recreate, repair or delete anything. An explicit open or start can start a fully stopped stack in dependency order without rerunning migrations. Use `--check` for a read-only readiness check. A partial, changed or unhealthy stack is held for inspection. Do not point automated QA, load tests, recovery or model operators at this project. Leave the heavy trials idle while testing.

Report the mode, local time and time zone, actions, synthetic example, expected outcome and actual message. Remove personal information and identifiers. For an uncertain write, check history or the saved revision before acting. Do not resubmit to see what happens.
