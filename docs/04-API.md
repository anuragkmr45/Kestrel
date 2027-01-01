# 04 · HTTP and streaming contracts

Kestrel · Implementation baseline 0.3. The machine contract is [OpenAPI 3.1](../contracts/openapi.yaml). Use the server path `/v1` once. The [HTTP examples](../examples/api/cohort.json) contain typed payloads. The [event stream](../examples/api/cohort-events.sse) uses the same turn ID. Fixtures describe the wire format and expected behavior. They contain synthetic data and require a seeded service or a mock for execution.

## 1. Responsibilities and entry points

The browser owns the current branch selection, the visible event cursor and the draft text. The server owns the accepted state, user scope, work leases, eligibility decisions and all external handles. An opaque UUID can identify an object only after the API resolves it in the current tenant and under the user’s current rights.

|Method and route under /v1|Operation|Result or use|
|---|---|---|
|POST /threads|createThread|201 creates the thread and its root branch atomically. The root starts at version 0.|
|GET /threads|listThreads|200, newest created first. List only the caller's active threads.|
|GET /threads/{thread_id}|getThread|200 with root_branch_id, title and creation time.|
|GET /threads/{thread_id}/branches|listBranches|200 with versions and optional active turn IDs. Follow cursors until the selected branch is found.|
|POST /threads/{thread_id}/branches|createBranch|201 creates a new topic with `{}`, or forks an accepted interpretation with `from_turn_id`.|
|GET /threads/{thread_id}/turns?branch_id=…|listTurns|200 with local turns oldest first by default. Optional `order=newest` starts at the latest visible admission. Use the fork's source turn to inspect older ancestry.|
|POST /threads/{thread_id}/turns|createTurn|202 with a durable ticket for a new message. Supports an explicit previous result or a dashboard context.|
|GET /turns/{turn_id}|getTurn|200 authoritative snapshot. Includes the pending question, authorized output or terminal reason when applicable.|
|GET /turns/{turn_id}/events|getTurnEvents|200 server-sent events. Reconnect using Last-Event-ID. A fully acknowledged terminal turn returns 204.|
|POST /turns/{turn_id}/clarifications|clarifyTurn|202 resumes the same turn with the question ID and a reply.|
|POST /turns/{turn_id}/cancel|cancelTurn|202 records cancellation intent. Send no request body. Poll until a terminal status.|
|POST /turns/{turn_id}/feedback|submitFeedback|201 appends a review item on a terminal turn. It cannot change a metric definition.|
|GET /results/{result_id}|getResult|200 authorized manifest and bounded rows. Previously authorized but expired results return 410.|
|GET /dashboards/{dashboard_id}|getDashboard|200 latest verified revision with a same-origin path to the internal dashboard.|
|POST /dashboards/{dashboard_id}/revisions|reviseDashboard|202 records an edit command as a new turn. Validate both the branch version and base dashboard revision.|

All POSTs require `Idempotency-Key: <uuid>` and a bearer token. Read operations require the same bearer identity. Use the local issuer, expected API audience, verified subject and current tenant mapping. Never pass access tokens as URL parameters. The pilot uses a same-origin viewer route `/bi/dashboard/{logical_dashboard_uuid}/`. The web tier resolves the latest authorized, verified native revision at open time. This link is stable across revisions. The redirect must stay on the configured internal Superset origin. To reproduce an earlier answer, inspect its saved revision and snapshot. A live dashboard link may have advanced.

## 2. Shared value rules

- The client sends UTF-8 JSON with `Content-Type: application/json` for body-bearing commands. Reject compressed request bodies in v1. Allow up to 64 KiB. Reject duplicate keys and characters that cannot round-trip through PostgreSQL text, including U+0000. Count decoded Unicode code points before storage. Titles allow 200, turn messages and clarification replies 8,000, optional feedback comments 2,000. Require nonblank values.
- Reject unknown request fields, including caller-selected tenant IDs, model names and SQL. Bind only declared parameters. The wire schema uses UUIDs for application handles and stable slugs for registry keys such as `net_revenue`. Sequence numbers are integers within the exact JavaScript range. Require UTC timestamps with an explicit offset. A calendar interval is [start, end_exclusive) in the approved business timezone.
- Serialize authorized representations only. For normal users return 404 for missing or hidden objects and 403 for unavailable action classes. Recheck permissions on every replay, history read, row page, stream open, and before publishing a verified link. Suppress an inaccessible turn in lists, including its prose. Avoid exposing the existence or row counts of other users’ results in error text.
- Send `Cache-Control: private, no-store`. Bind result and list cursors to the viewer, effective scope, route, sort tuple and immutable snapshot or listing high-water mark. Use keyset pagination. The default limit is 25, maximum 100. Omit `next_cursor` at end. For branch and turn creation order, use creation time and UUID as the tie-breaker. Order thread IDs descending on equal creation times. Start a fresh list after every committed mutation.
- For turns, omission and `order=oldest` are interchangeable. Keep `order=newest` on each reverse request. Both sort keys descend together in this mode. The first page fixes an admission ceiling at the latest committed visible turn. An admission still pending at that read appears only after a fresh listing. Status and access are evaluated on each page, so callers must tolerate later cancellation, expiry or withdrawal. On `400 invalid_cursor`, discard the page and start again with current authorization. On rollback, only a first read returning `400 unknown_parameter` for the new option permits a legacy read with no order or cursor.
- Enforce a 1 MiB compact UTF-8 JSON page budget, returning fewer rows with a cursor when necessary. Bound each result cell to 8,000 characters, at most 100 columns, and check that every row has exactly one entry per declared column. Reject an unpageable row as `422 row_too_wide` with guidance to project fewer fields. Avoid silent cell truncation.

Use [result_page](../warehouse/adapter.py) with a bounded iterator and snapshot-bound cursor encoder. Reserve cursor space, stop at the byte or row limit, and encode the key of the last emitted row. A subsequent request must re-seek from that key. The helper consumes at most one lookahead row. Serialize with the same compact UTF-8 encoding and revalidate access before delivery.

## 3. Atomic admission and idempotent retries

The stable key is (tenant, principal, operationId, Idempotency-Key). Include the actual resource IDs in the request fingerprint. A digest covers method, normalized path and the canonical validated request body. Preserve text exactly and exclude authorization credentials and transport headers. Use the same canonicalization routine on every instance.

1. Authenticate, validate request shape and enforce current action and object access. Build the fingerprint. Scope the database transaction to the caller's tenant and authorized owner.
2. Consult the durable idempotency receipt **before branch-version checks**. Same action, key and fingerprint return the original successful HTTP status and receipt, even if the turn has completed. Same key with changed target or content returns `409 idempotency_conflict`. If access was withdrawn, return the access decision.
3. Allocate stable UUIDs for the response, reserve the receipt in the same transaction as the mutation and use the unique index to serialize contenders. The receipt is invisible until the transaction commits. On a competing insert, read the winner in a fresh statement or retry the transaction. Failed admissions roll back the receipt.
4. With the receipt reserved, lock the affected dashboard for a revision, then the branch. Verify thread ownership, matching IDs, expected version, branch availability and the locally recorded dashboard revision. Enforce one outstanding edit per logical dashboard across branches. For a new turn, insert the queued turn and append its first event atomically. Let the worker discover committed work. Perform external calls after releasing locks.
5. For clarification and cancellation commands, lock the existing turn first after resolving the receipt. Check status and expiry under the lock. Never dispatch a second effect from these HTTP handlers.
6. Keep accepted command receipts through all nonterminal states and seven days after completion, or seven days from synchronous creation. Return only a compact response and stable object identifiers. Clients never intentionally recycle keys. If a response is lost beyond retention, reconcile history before initiating another action.

On a network timeout, retry the identical request and key. On a state conflict, fetch the current branch, decide whether to fork, and use a new key for changed content. Deduplication protects admission. A separate operation ledger protects each warehouse or Superset effect if a worker restarts.

The synthetic browser allows one explicit replay of a conversation command after transport loss or a documented temporary refusal. It keeps the command and original key only in that view. The browser allows 20 seconds to receive each command response and reserves this time inside a 45-second replay window, matching the local request and upstream timeouts. A 429 or 503 must have the matching problem code and an integer Retry-After that leaves enough time. Refreshing reads the branch without resubmitting. An invalid ticket, a read failure after the ticket, expiry or a second loss requires a branch refresh before further commands. Opening an older result does not settle the write. These limits apply to admission, independently of the worker deadline and event stream.

## 4. Turn lifecycle and event replay

One branch admits one unfinished turn. `queued`, `running`, `needs_input` and `reconciling` all occupy the slot. A clarification question includes its own UUID and expiry time. Only the matching unanswered question may resume the same turn. An accepted reply transitions to `queued`. The history projection joins questions with replies in time order.

Read `Turn.stage`, `status` and `last_event_id` from the same snapshot. Use the [workflow stage vocabulary](../contracts/workflow.json) for progress labels. Fall back to the status if the stage is absent or unfamiliar. After a cancellation request, fetch the turn. The server includes `cancel_requested_at` once it records the intent. While the status is nonterminal, show cancellation pending and disable repeat requests. Continue polling or streaming until the terminal status arrives. SSE carries no cancellation timestamp.

|Observed state|Client response|Version impact|
|---|---|---|
|queued / running|Subscribe or poll. On transport loss, reconnect to this turn.|No change.|
|needs_input|Fetch the current question. Submit one answer, cancel or let it expire.|No change.|
|reconciling|Display a pending status. Do not resubmit the dashboard write.|No change.|
|succeeded|Fetch the authoritative turn, its result and verified dashboard as available.|Advance the branch exactly once by one.|
|failed / denied / cancelled / expired|Display the permitted explanation. Keep any independently authorized result reference for a later turn.|The earlier committed state remains active.|

A terminal status ends the stream. If completion won the cancellation race, return `409 already_terminal` on a new cancellation command. If cancellation won, block all new dispatch and success commits. A fenced recovery worker may still look up and cancel existing work or record its remote outcome. Reconciliation owns the slot while an external effect is uncertain. Escalate to operations after two minutes in this state. Escalation never triggers a blind retry or a false terminal event.

Record `checkpoint.verified_result_id` when the result passes validation. If an optional chart action later fails, the failed turn can return that same `result_id` after fresh scope, lineage and expiry checks. A turn can have multiple operations. Never infer the selected result from insertion order. A subsequent message may reference the verified result explicitly, using the unchanged branch version.

Use authenticated streaming fetch with `Accept: text/event-stream` so the client can send authorization headers. Implement the wire format of the [SSE standard](https://html.spec.whatwg.org/multipage/server-sent-events.html). Every event has a numeric sequence scoped to its turn, starting at 1. The OpenAPI `x-event-payload` points to the JSON Schema for the data line.

```text
id: 3
event: turn
data: {"event_id":3,"turn_id":"00000000-0000-4000-8000-000000000004","status":"needs_input","stage":"clarify","occurred_at":"2026-12-29T08:00:02Z"}

```

Append a durable event in the same transaction as each public transition. Replay rows with `event_id > Last-Event-ID` in ascending order. Use notifications to wake the reader and always query the ledger after wake-up to close the replay/live gap. Emit comment heartbeats during idle intervals. Disable buffering and disconnect slow clients when their bounded queue fills. On access expiry, close and reauthenticate before reopening.

The browser records an event ID only after applying it. Ignore duplicates, detect gaps, and resume from the last contiguous ID. When the event cursor is ahead of the ledger return 409. On `410 event_window_expired` fetch a fresh turn snapshot and resume at its `last_event_id` if unfinished. Read the status and sequence consistently. Events expose stage names and transition times only. Use the snapshot for all sensitive content. Stop reconnecting after a terminal event or 204.

## 5. Results and dashboard updates

In the pilot, the public `AnalysisView` is a reduced view of the governed state. Serialize typed references as the visible metric slug and revision, authorized dimensions and filters, dates, currency and optional fixed cohort. An `eq` filter has one scalar value. Represent larger membership sets with a result reference. Recheck every source handle before serving data. Current analytical state cannot be replaced by client JSON.

For newly computed results, emit the same `calendar`, `reporting_timezone` and resolved `population` in both turn and result projections. The sales fixture uses `gregorian` and `Asia/Kolkata`. Validate the calendar against the metric registry and the time zone against the local IANA database. Show the source snapshot time from `ResultPage.as_of`. For older records missing calendar or population, mark the missing context unavailable. An existing `cohort` still identifies fixed membership. Never substitute the browser timezone or infer a ranking from page length.

|Resolved population|Required companion|UI meaning|
|---|---|---|
|all_permitted|Omit cohort and top_n.|All permitted members matching the applied filters.|
|rank|Include top_n from 1 through 100 and omit cohort.|A fresh top N for the requested period. The result may contain fewer members.|
|fixed|Include cohort with mode fixed and omit top_n.|Retain the authorized group and order from the referenced result.|

The reducer resolves `inherit` before serialization. For a metadata lookup return the authorized catalogue fields as formatted plain text in `Turn.answer`. Render that field as text. A lookup does not require a new analytical result.

Result columns define the scalar types. Transport exact integers and decimal amounts as base-ten strings with a dot for the decimal separator. Use `true` or `false` text for boolean values, ISO dates and explicit-offset timestamps. JSON null denotes missing data. Preserve stable row order within a result across all pages. The client can request a new computation after 410. Never relabel a refreshed ranking as the previous cohort.

A chat message can create a private dashboard from an approved analysis. For an edit, the browser reads the latest verified logical dashboard and submits a revision command. A generic chat message asking to edit an existing chart cannot dispatch a write. If the worker detects that intent after admission, close that turn with `failed` and `problem.code = revision_required`. The UI then offers the revision workflow against the unchanged branch version.

### Private copy-on-write revisions

1. Keep the logical `dashboard_id` stable. Require both `expected_version` and `base_revision`. Reject a known mismatch before admission with 409. Resolve the native source dashboard and every tile against the accepted revision. Capture its expected digest, including chart definitions and filter bindings.
2. Create a **new private Superset dashboard with cloned tiles**. Apply the requested changes to this copy. Reuse the authorized result for visualization-only changes. Reserve an operation key for each clone and assembly step. Store each returned ID separately.
3. Verify the copied values, filters, owner, viewers and cohort mode. Read the original dashboard and chart digests again. If the original changed, an outcome is ambiguous or there is a revision race, isolate the candidate and enter `reconciling`. Preserve the last verified pointer. Escalate unresolved cases at two minutes. A confirmed conflict ends with `failed` and `problem.code = revision_conflict` after effects settle. Require a fresh user choice to rebase.
4. In one local transaction lock the affected logical dashboard, turn, branch and operation records in that order. Revalidate the worker lease, cancellation flag, expected branch version, base revision, native reference and recorded digest. Compare-and-swap the local dashboard pointer, persist the revision and native chart map, and commit the accepted turn and event. A failed comparison rolls back the entire promotion.
5. Retain the superseded physical revision according to policy. PostgreSQL cannot transact atomically with a native editor. Copy-on-write preserves edits even during the interval between the final external read and local commit. When a later digest check finds divergence, flag it for the owner and refrain from merging it automatically.

## 6. Errors and retry decisions

Every HTTP error uses a `Problem` object with `code`, display-safe `detail` and a correlation `request_id`. Use `current_version` or `current_revision` for authorized conflicts. For a terminal error, map the stored reason to a display-safe description and return a correlation ID tied to the status read. A failure after asynchronous admission belongs to the turn snapshot. An HTTP 200 status on that read describes successful retrieval of the turn.

|HTTP|Representative code|Client handling|
|---|---|---|
|400 / 413 / 415 / 422|invalid_cursor, payload_too_large, media_type, invalid_fields|Correct the request before resubmitting.|
|401 / 403 / 404|unauthenticated, action_denied, not_found|Reauthenticate for 401. Treat inaccessible objects as unavailable.|
|409|version_conflict, branch_busy, dashboard_busy, revision_conflict, stale_clarification, already_terminal, idempotency_conflict, event_ahead|Refresh the referenced resource. Resolve concurrent work explicitly.|
|410|result_expired, question_expired, event_window_expired|Offer a new computation, repeat the question or fetch a fresh snapshot as appropriate.|
|429 / 503|admission_limited, dependency_offline|Respect Retry-After and the remaining deadline. Replay the original command key. The client never sends a direct call to an external model.|

## 7. Integration exercises

The [cohort exchanges](../examples/api/cohort.json) start with the root branch at version 3 after T3. The final suffixes 001, 002, 004 and 013 denote the thread, branch, next turn and prior result. UUIDs in the fixture are fixed test handles. Use actual returned IDs with a running service. Each record carries the OpenAPI operation ID, optional mutation key, body schema and payload, expected status and response schema.

1. Submit the *ambiguous variant* “Show the top five for 2024 too.” The explicit result identifies the prior selection. It leaves open whether to rerank. The unambiguous T4 instruction “How did those five do in 2024?” must execute with fixed membership directly.
2. Follow events 1–3. Fetch the open clarification and reply with the matching UUID. Replay 4–6 using Last-Event-ID 3. The final branch version is 4.
3. Fetch the five rows totaling INR 180 and verify the 2025 order. An independent 2024 rerank would give INR 270. Send the original turn request with the original key to recover its ticket. A fresh key carrying stale version 3 must produce 409.
4. Submit T5 as a new turn at version 4. The response creates a private dashboard at revision 1 and advances the branch to version 5. Read its current representation. Submit a revision command using both expected values. Inject a lost response and replay with the same key. Verify a single ticket and one admitted logical revision. Check that the new native dashboard and its tiles have separate IDs while the original objects remain intact.
5. Test a revoked user reopening the SSE stream, a missing result, an expired cohort, a native edit between reads, two writers racing on one branch, cancellation during a warehouse job, a stale clarification reply and concurrent native chart edits. Verify redaction and exact state transitions for each case.

## Development checks

R02 maps all 15 operations to handlers, client methods, owners and tests. K07 handles feedback and cancellation. K09 tests client replay and K16 bounds result pages. K18 verifies non-BI routes and K32 completes live coverage. Use R04 on every route.

## Interactive development contract

The [interactive action contract](deployment/interactive-contract.md) documents the dedicated JSON route, authorization, typed proposal and negative receipt. It shares core identity and thread functions. The separate endpoint is excluded from the fixed qualification OpenAPI surface. Read history before deciding how to handle a lost response. An unavailable model cannot trigger a simulated response. See [private feedback](deployment/private-feedback.md) for correction and duplicate behavior.
