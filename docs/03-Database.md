# 03 · PostgreSQL control database

Kestrel stores user intent, accepted analysis versions, job receipts and recovery metadata in a PostgreSQL 17 application database. Enterprise facts and large result sets live in the warehouse or a separately governed result service. Superset owns its native objects. The only links between these systems are opaque identifiers and versioned contracts.

[Schema and transaction helpers](../db/001_core.sql) · [Control upgrade](../db/002_recovery.sql) · [Rollback-only smoke test](../db/smoke.sql) · [Entity diagram](../diagrams/Entities.mmd) · [HTTP contract](../contracts/openapi.yaml)

## Installation and verification

Use a disposable UTF-8 PostgreSQL 17 database with a migration-owner connection configured as the local libpq service `kestrel_dev`. From the kit root run the following as separate steps.

```sh
psql -X -v ON_ERROR_STOP=1 -d 'service=kestrel_dev' -f db/001_core.sql
psql -X -v ON_ERROR_STOP=1 -d 'service=kestrel_dev' -f db/002_recovery.sql
psql -X -v ON_ERROR_STOP=1 -d 'service=kestrel_dev' -f db/smoke.sql
```

Install 001 on a fresh database and 002 once on either a fresh or an existing 0.2 installation. The third script uses generated IDs and rolls back synthetic rows. Any missing expected exception raises an error. The smoke test is intentionally a persistence test. It bypasses UI handlers and omits nonessential events, catalogue detail and model calls. Run the application acceptance suite separately.

Use the platform migration ledger to record the migration number and reviewed file digest. For a live upgrade ship additive changes first, read both representations through one release, backfill in bounded batches, switch writes, then remove old columns after the rollback window. Keep the previous application image and compatible migrations available. A failed first transaction rolls back. A committed production change requires a forward fix or a verified restore.

### Upgrade and compatibility

Keep 001 intact. Deploy the two-identity transaction setup and compatible readers first. Drain writers. Review existing operations for multiple primary queries or concurrent outstanding dispatches per turn. Classify old previews using approved evidence and reconcile issued work. Check historical checkpoints for UTF-8 size and the v1 envelope. Move oversized proposals into scoped storage with audited references. Preserve original evidence and clock fields. Any unhandled conflict aborts the whole 002 transaction. Never delete a pending operation to pass the migration.

```sql
SELECT tenant_id, turn_id FROM kestrel.operations
GROUP BY tenant_id, turn_id
HAVING count(*) FILTER (WHERE kind='query') > 1
    OR count(*) FILTER (WHERE status IN ('dispatching','unknown')) > 1;

SELECT tenant_id, turn_id FROM kestrel.turns
WHERE octet_length(convert_to(checkpoint::text,'UTF8')) >= 65536;
```

Rehearse on a restored copy, grant function execution, then test private reads and recovery before reopening admission. Roll back only to an application that binds both identifiers and understands the new preview kind. Preserve receipts and stop markers on rollback. Warehouse installation is independent.

## Data dictionary

All primary and foreign keys include `tenant_id`. The diagram shows the central fields. SQL is authoritative for types, nullability, indexes and constraints. All domain identifiers are UUIDs. Sequence numbers, versions, native external IDs and business identifiers have separate representations.

| Table | Key within tenant | Intent and critical fields |
|---|---|---|
| principals | principal_id | Map the trusted issuer and subject to one local principal. A disabled identity cannot start or resume a turn. |
| threads | thread_id | Private owner, title, timestamps, archive marker. Join to the branch with is_root to project root_branch_id. |
| branches | branch_id | Counter starts at zero. A new topic starts empty. A fork sets fork_state_id and head_state_id to the selected successful state in this thread. |
| idempotency | principal_id, action, request_key | Hold the original normalized request digest, HTTP status, compact receipt and a retention deadline. |
| catalogue_releases | catalogue_id | At most one active version per domain. Bind source and embedding versions together. |
| catalogue_items | catalogue_id, item_id | Revision, stable key, description, definition, access key and immediate withdrawal timestamp. |
| catalogue_links | catalogue_id, source_id, target_id, relation | Directed evidence graph with explicit dependencies, containment, approved joins and lineage. |
| turns | turn_id | Input, parent branch version, release and catalogue pins, lease, absolute deadline_at, attempt, event sequence, optional referenced result and edit base. |
| turn_events | turn_id, event_id | Monotonic sequence starting at 1. Project created_at as occurred_at. Only expose fields allowed by TurnEvent. |
| clarifications | clarification_id | One open question per turn. Capture the proposal, original question, reply and expiry. |
| operations | operation_id | Durable effect ledger. Within a tenant, a turn has one primary query and one operation per step key. Preview, cohort, chart and dashboard effects have distinct keys. |
| results | result_id | One manifest per originating operation. Store a snapshot, data handle, access scope, expiry and revocation. |
| analysis_states | state_id | One immutable accepted interpretation per successful turn. Preserve parent state, current result, prior cohort and schema version. |
| summaries | summary_id | Branch-specific compressed history, included turn IDs, last included turn and omissions. |
| dashboards | dashboard_id | Local handle bound to a thread. Revision zero is a private pending record. Verified revisions start at one. |
| dashboard_revisions | dashboard_id, revision | Operation link, result, reviewed specification, chart-to-native ID map, immutable native_id for each copy and native revision marker. |
| feedback | feedback_id | Append-only categorized correction scoped to a turn. The review queue consumes this data separately. |
| audit | audit_id | Principal, optional turn, decision, policy revision and trace reference. Export separately for required retention. |

## Trust and transaction boundary

Use a non-owner, non-superuser runtime without BYPASSRLS. The installer revokes public function access. Provision named service roles separately. Grant schema usage, required table privileges and execution on append_event, commit_success and the valid_checkpoint(jsonb) constraint function to the relevant roles. Helpers run with caller privileges. Keep catalogue publication and maintenance permissions separate. The worker requires INSERT on states and events and UPDATE on turns, branches and threads. Restrict mutation of historical states, receipts, raw messages and audit entries to their documented owners.

Every API call and worker unit starts a short transaction. Derive tenant and principal from the verified identity or trusted scheduler and set it locally before touching application tables.

```sql
SELECT set_config('kestrel.tenant_id', :tenant::text, true);
SELECT set_config('kestrel.principal_id', :actor::text, true);
```

The snippets use named bind placeholders. Bind them in the repository layer. Missing tenant context returns no rows under the runtime policies. Connection reuse requires a fresh transaction-local setting. The service is trusted to establish that setting. End users never receive a direct database session. Migration 002 restricts private rows to the active owner through principals, threads and their children. Grant SELECT on policy dependencies to the relevant service. The catalogue remains tenant-wide at the database layer. Enforce object entitlements in the scoped resolver. Use the internal active-owner roster for claims. A recovery worker first acquires a fresh lease in reconciling. Set the transaction-local lease token again before resuming. The resume guard requires the same live token and original deadline. A separate audited operator process must settle work for disabled identities without serving any data to them. Recheck the current identity, catalogue object visibility, warehouse scope and result grants on every resume or use. Apply the same tests to caches and dashboard refresh.

## Transaction recipes

Lock in one direction across all handlers. Reserve the idempotency key first when applicable. Lock the target dashboard for a revision, an existing turn if applicable, then the branch and operation rows. Order multiple rows of a type by ID. Admission has no existing turn, so it locks the dashboard then branch, checks the open slot and inserts the new turn. A cancellation locks the existing turn and never subsequently acquires a dashboard lock. A worker must lock the turn **before** updates to operation rows, even though the operation trigger checks it again. Prior to database locks, inspect any remote baseline in a separate call. No transaction may span an external request.

### 1. Admit a new turn

1. Verify current access to the requested thread and branch. Normalize the validated payload and canonical resource path. Use the stable operation name as `action`. Include the actual target IDs and payload in `request_digest`.
2. Preallocate the resource IDs and compact response. Insert the idempotency entry with `ON CONFLICT DO NOTHING RETURNING request_key`. If another request won, read the committed row in a new statement at READ COMMITTED. Recheck access and return that receipt on digest equality. A changed target or body gives 409. Replay precedes the stale-version check.
3. For a new request, validate any dashboard edit base and native revision, then insert the queued turn. The trigger locks the branch and checks expected_version. The partial index rejects a second open turn. Write `append_event(tenant, turn, '{}')` as event one and the decision audit in the same transaction. Return the receipt only after commit.
4. An admission failure rolls back the reservation. Keep idempotency entries while work is active. At completion set retain_until for all receipts referencing this turn to at least seven days after closure. Synchronous operations can set it immediately. Retain keys across retries and prohibit client reuse.

Create a thread and its root branch in one transaction. A partial unique index prevents multiple roots. The API must always create the first one. For a fork, resolve from_turn_id through the successful turn's analysis_states row. A branch's first successful change creates a new child with the forked parent. A fork requires current authorization to all retained evidence.

### 2. Acquire a short lease

The scheduler rotates tenants and runs one claim transaction per free worker slot. The following statement is a claim template. Emit the progress event in the same transaction, commit and then call the external system.

```sql
WITH candidate AS (
    SELECT tenant_id, turn_id
    FROM kestrel.turns
    WHERE tenant_id = :tenant AND status = 'queued'
      AND cancel_requested_at IS NULL
    ORDER BY created_at, turn_id
    LIMIT 1 FOR UPDATE SKIP LOCKED
)
UPDATE kestrel.turns t
SET status = 'running', stage = 'resolve',
    lease_token = :fresh_token, attempt = attempt + 1,
    lease_until = clock_timestamp() + interval '30 seconds',
    deadline_at = coalesce(t.deadline_at, :initial_deadline)
FROM candidate c
WHERE t.tenant_id = c.tenant_id AND t.turn_id = c.turn_id
RETURNING t.turn_id, t.lease_token, t.attempt, t.checkpoint, t.deadline_at;
```

Renew every 10 seconds using the current token and an unexpired lease. Before every checkpoint, result, event or effect write, lock the turn row and recheck its lease token, expiry, phase, deadline and cancellation flag. A zero-row update means stop. A recovery worker must acquire a fresh token by conditional update before acting. Inspect operations first. An uncertain downstream result sends the turn to reconciling. The lease protects local writes. External duplicate prevention requires an operation key and remote reconciliation.

Use the token issued to this attempt. Never refresh a stale callback from a token newly loaded from the row. Each worker transaction issues the following parameterized statements before changing an operation.

```sql
SELECT set_config('kestrel.lease_token', :my_token::text, true);
SELECT status, deadline_at, cancel_requested_at, checkpoint
FROM kestrel.turns
WHERE tenant_id = :tenant AND turn_id = :turn AND lease_token = :my_token
  AND lease_until > clock_timestamp() AND status IN ('running','reconciling')
FOR UPDATE;
```

The operation trigger requires that token, one live lease and an unchanged effect identity. A reservation or dispatch additionally requires running status, an unexpired deadline and no cancellation request. Compare the remaining budget again immediately before sending any external request. If cancelled or out of time, reconciliation may still inspect, cancel or record a previously authorized effect. Escalate unresolved effects after two minutes. Keep their status visible until the provider's outcome is known. No automatic redispatch follows an uncertain result.

### 3. Pause, resume or cancel

A clarification transaction inserts one open question with a five-minute expiry, clears the lease, marks needs_input, then appends an event. A reply locks the turn and unanswered question, verifies identity and expiry, writes the reply, restores queued with stage resumed and appends an event. Keep the same turn ID and branch version. A timed-out unanswered question ends the turn as expired.

The first claim supplies an absolute initial_deadline (60 active seconds for an analysis or 120 for a dashboard in the development profile). Use the deadline returned by the claim statement. When entering needs_input, guard_turn floors the remaining active time to positive whole milliseconds in `checkpoint.remaining_ms`, removes the diagnostic deadline_utc and clears deadline_at. It carries that frozen value through the reply. At the next claim the trigger replaces the supplied initial deadline with the database clock plus exactly that remaining interval, then removes remaining_ms and refreshes the diagnostic deadline. A 60-second budget with 20 seconds already spent leaves 40 seconds after a 90-second user wait. A normal recovery requeue preserves the existing absolute deadline. Reject expired work before calling any tool.

For cancellation, lock the turn and persist cancel_requested_at. A queued request can terminate immediately when no side effects remain. The turn guard blocks queued, needs_input and terminal transitions while any operation is reserved, dispatching or unknown. A recovery worker claims a new lease in reconciling, including after a cancellation. Settle an undispatched reservation as cancelled or failed under that lease. Inspect dispatched work until settled. A cancelled turn goes to cancelled after reconciliation. An eligible continuing turn can requeue only after clearing all pending effects. A completed turn keeps its original outcome. Every terminal write sets finished_at and clears both lease fields.

### 4. Commit a verified answer

In the same transaction as the final application checks, call the helper with the current lease and a preallocated state UUID.

```sql
SELECT kestrel.commit_success(
    :tenant, :turn, :lease, :state_id, :state_json, :answer,
    :current_result_id, :fixed_cohort_result_id, 1
);
```

The helper locks the turn, checks its lease, inserts a child state and requests a success transition. The guard verifies all external effects are settled and advances the branch by one only when the parent and version still match. The helper stores the answer, releases the lease, updates the thread and appends the success event. Add the audit and receipt-expiry writes before committing. Return committed_version as expected_version + 1 only for succeeded.

For an explanation or chart-only turn preserve the prior analytical fields in the new snapshot. Before starting an optional chart step, commit the separately verified result and persist its UUID as `turns.checkpoint.verified_result_id`. If the optional action fails, report the artifact failure and project the handle only after rechecking result, thread, scope, lineage and expiry. A failed turn never moves the branch pointer.

| Condition | Repository response |
|---|---|
| K0001 or one_open_turn / one_open_dashboard_edit | Refresh authorized branch or dashboard revision. Return the matching conflict response for admission. |
| K0002 | Lost worker token, cancellation or completed turn. Stop and read the recorded outcome. |
| K0003 | An effect is unresolved. Roll back this transaction. Reconcile under a valid lease before attempting a terminal transition. |
| K0004 | A pause, resume, reservation or dispatch failed its budget, cancellation or phase check. Reconcile outstanding work only. |
| 40001 or 40P01 | Retry only the short local transaction with bounded jitter and its original key. Check external effects before any further dispatch. |

### 5. Observe progress and reconcile effects

Use the primary key on turn_events to retrieve event_id greater than the client's last ID in ascending order. Treat the table as the durable stream. Any notification layer is only a wake-up mechanism. The HTTP event serializer projects event_id, turn_id, status, stage and occurred_at. Internal payloads remain private.

Persist an operation as reserved before dispatch. Store the desired effect, version and marker under its logical key. In a new transaction lock the turn, validate ownership, remaining time and cancellation, and set the worker token as above. Use one conditional update as the dispatch decision.

```sql
UPDATE kestrel.operations
SET status = 'dispatching'
WHERE tenant_id = :tenant AND turn_id = :turn
  AND operation_id = :operation AND input_digest = :expected_digest
  AND status = 'reserved'
RETURNING operation_id;
```

Only the caller that receives exactly one row and confirms the commit may issue the external call once. A zero-row update, lost commit receipt or stale lease cannot authorize an external call. Record asynchronous job IDs in the checkpoint while waiting for completion. On a lost provider acknowledgement move to unknown. Reconcile by marker, owner and desired digest. A unique match updates external_ref and status. A proven failure ends that operation. Uncertain cases remain under reconciliation. Neither dispatching nor unknown may transition to dispatching, even after a worker replacement. Any new attempt after a confirmed failure requires an explicit new command.

Use copy-on-write for Superset edits. Snapshot the baseline native revision and digest. Create a private copy and clone its tiles under individually tracked operation IDs. Verify the copy, then compare the original native version and digest again immediately before local commit. If the baseline changed, keep the prior draft active and reconcile the isolated copy. The adapter must surface native changes discovered after this comparison on the next preflight. PostgreSQL and Superset have no shared atomic transaction.

For local commit, acquire the dashboard, turn and branch locks in order. Recheck the lease, current base and latest native revision. Insert a verified dashboard_revisions row with the fresh native_id. Update dashboards.native_id, native_version and revision under a compare-and-swap predicate on the prior local revision. A zero-row update rolls back both writes. Old native objects remain inspectable under their original permissions. Revision zero becomes one on first verification. Derive the title from spec.title, updated_at from the accepted revision and url_path from `/bi/dashboard/{logical_dashboard_uuid}/`. A partial unique index serializes explicit edits across branches.

## JSON ownership and search

| Stored value | Fields to validate before storage |
|---|---|
| analysis_states.state | Plan revision, AnalysisView fields when present, canonical country IDs, explicit exclusions, reporting calendar, grouping, comparison basis, cohort mode and provenance. |
| turns.checkpoint | Version 1 fields, bounded counters, clock fields and compact references. Empty or clock-only envelopes support admission and legacy initialization. No full warehouse rows or model reasoning. |
| results.manifest | Source, as_of, typed columns, validated public analysis, snapshot semantics and paging metadata. Build rows on demand from data_ref. |
| catalogue_items.definition | Source IDs, approved template key, grain, metric calculation revision, permitted dimensions and owner. Store reviewed logic in the registered compiler. |
| catalogue_links.rule | Cardinality, join key IDs, usable directions, required predicates, validity and steward revision. Only approved_join authorizes a join. |

Publish an immutable catalogue revision and swap the active pointer within one transaction. An old release and its search projections remain available for rollback subject to revocation. Filter by tenant, catalogue, current scope and revoked_at before returning a candidate. Use the B-tree for exact IDs and the generated GIN index with `plainto_tsquery('simple', :terms)` for lexical retrieval. Periodically inspect actual query plans on realistic catalogues. If search evaluations warrant pgvector, stage a separately versioned projection keyed by (tenant, catalogue, item, encoder revision), constrain its dimensions and validate scoped recall before promotion. Keep the previous encoder and index paired during rollback.

### Checkpoint enforcement

The check constraint measures the final PostgreSQL JSONB text in UTF-8, including the deadline added by the transition trigger. The maximum is 65,535 bytes. Shape validation rejects row arrays, unknown keys, unsupported versions and excess retry counters. Compact the context before writing. If essential references cannot fit, stop without replacing the last good checkpoint. Write progress, ledger changes and event in the same transaction.

## Retention and acceptance

- The pilot requires separate retention settings for transcripts, results, replay events, summaries, audit and backups. Retain events through the promised replay window and receipts through the contractual retry window. Expire warehouse data independently. Preserve a tombstone so an authorized client can distinguish expiry from a missing reference.
- Remove revoked derived material from retrieval immediately. Apply approved archival and erasure schedules through a maintenance role. Before deleting an entire archived thread, confirm settled operations, receipt expiry, audit export and legal retention. Process only that tenant and thread in a maintenance transaction.
- Break reference cycles first. Set branches.version to zero, head_state_id to null and fork_state_id to null in the **same** update. Clear turns.referenced_result_id, dashboard_id and base_revision together. Retain externally required audit evidence and detach approved audit turn references. Delete dependent feedback, events, clarifications, summaries, dashboard revisions, dashboards and all thread states, then results, operations, turns, branches and finally the thread. Verify affected keys and counts before commit. The schema has no cascading purge.
- Rehearse concurrent admission, lock waits, a worker crash after dispatch, two competing native dashboard edits, and replay after a restore. Run smoke.sql after each schema change. Exercise non-owner policies under an unset tenant, two tenant contexts, two same-tenant users and a revoked grant. Compare ledger outcomes to external jobs after restoration before resuming dispatch.

PostgreSQL references for implementation and review — [row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html), [locking clauses](https://www.postgresql.org/docs/17/sql-select.html), [constraints](https://www.postgresql.org/docs/17/ddl-constraints.html), [configuration functions](https://www.postgresql.org/docs/17/functions-admin.html), [indexes](https://www.postgresql.org/docs/17/sql-createindex.html) and [optional pgvector](https://github.com/pgvector/pgvector).

## Development checks

R04 binds the active owner and tenant per transaction before K07. Exercise pooled sessions, disabled accounts and replay after revocation. R06 checks fixed membership and R10 verifies recovery after source changes.

## Separate interactive stores

The [installation sequence](../apps/interactive/install.py) applies additive migrations in the approved interactive workspace. Preserve both original volumes. The control store holds owner-scoped sessions, service intervals, admitted requests, results and card revisions. Separate [feedback](../apps/interactive/feedback.sql) and [retirement](../apps/interactive/isolation.sql) records retain the original response. Never copy control credentials to the model host.

The warehouse [catalogue](../apps/interactive/catalogue.sql) separates approved domains, fields, relationships and metrics from the current publication. [Synchronization](../apps/interactive/sync.sql) projects permitted metadata from PostgreSQL. A changed grant or DDL can invalidate visibility until the affected documents and links are republished. [Search postings](../apps/interactive/search.sql) and [topic membership](../apps/interactive/discovery.sql) derive from authorized records. A scope or release mismatch withholds stale analytical state and charts. See [lineage and withdrawal](deployment/analytical-guidance.md) before publishing a correction.
