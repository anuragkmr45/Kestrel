# Agent workflow and recovery protocol

One bounded graph implements the product. Nodes accept typed input and produce validated data or a typed failure. A coordinator limits the authorized effects to those requested in this turn. A model call proposes meaning. Only a worker that owns the active lease can apply the proposal.

## State and execution

`contracts/workflow.json` specifies the transition matrix, counters, stage vocabulary and token budgets. Persist the visible status and stage on `kestrel.turns`. Status describes the user-facing lifecycle. Stage describes the internal work in progress. A turn may emit two events with the same status and different stages. Terminal messages follow the committed transition.

```text
queued -> running -> needs_input -> queued (same turn, new lease)
                |-> reconciling -> running or a terminal outcome
                |-> succeeded | failed | cancelled | denied | expired
```

Use LangGraph as a node scheduler and conditional graph builder. At every durable boundary persist a small versioned JSON envelope in `turns.checkpoint` in the same SQL transaction as the event and any ledger changes. In the first version each worker invocation starts from the persisted next node. Avoid a second independently committed workflow journal. If native LangGraph persistence is introduced later, fence its checkpoint namespace by tenant, turn and attempt, and always reconcile against the application ledger before resuming. LangGraph replays code on resumed paths, so effects belong behind idempotent adapters. [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence) and [interrupt semantics](https://docs.langchain.com/oss/python/langgraph/interrupts).

### Checkpoint v1

```json
{
  "schema_version": 1,
  "next_node": "compose",
  "source_branch_version": 3,
  "evidence_revision": 2,
  "scope_ref": "decision-27",
  "plan_ref": "validated-plan-4",
  "verified_result_id": "00000000-0000-4000-8000-000000000014",
  "attempts": {"transport": 1, "plan_repair": 0, "retrieval_repair": 0},
  "visits": 7,
  "deadline_utc": "2026-12-29T08:01:00Z"
}
```

Identifiers in this example are illustrative. Resolve the plan reference from scoped immutable operation metadata. A checkpoint stores references and counters. Keep the entire serialized checkpoint under 64 KiB by using object references and summary IDs. No raw warehouse result sets or hidden reasoning. Rehydrate the identity, current rights, release, time basis and catalogue before using any reference.

## Graph nodes and exits

| Stage | Work and state mutation | Exit |
|---|---|---|
| accepted | Deduplicate the command and atomically persist a queued turn and event 1. | Return the ticket. Worker polls independently. |
| resolve | Load exact parent state and current entitlements. Classify new topic, filter edit, prior cohort, definition, analysis, create or edit draft. | Unavailable scope stops. A clear stored result can go straight to compose. |
| retrieve | Resolve approved IDs and time semantics. Rank scoped evidence. Make one targeted pass for a missing field. | An exact structure lookup returns authorized metadata as formatted answer text. Missing or competing definitions go to clarify. |
| clarify | Store one question, potential choices and expiry. Release the lease. | Enter needs_input. The matching authorized answer consumes the question once and queues the same turn at resumed. |
| plan | Build a minimal schema for the permitted action and request constrained JSON only if needed. | Parse and check the output. Carry a remaining deadline. |
| validate | Apply the delta to a copy. Compare explicit filters, units, grain, grouping, cohort, metric revision and requested side effects. | One schema repair or ask. A denied operation cannot trigger a stronger model to bypass the decision. |
| preflight | Compile a vetted SQL template with typed binds, validate source coverage, inspect plan and remaining budget. | Try a compatible rollup before submission. Otherwise clarify or terminate. |
| execute | Reserve query operation, persist dispatch intent, run read-only work and track the job handle. | Record result manifest or enter reconciliation for uncertain dispatch. |
| verify | Check keys, counts, amounts, nulls, grouping and expected coverage. Persist verified_result_id. | Generate a deterministic answer and optionally start BI. |
| compose | Check the exact draft intent. Build a validated tile plan and prepare the revision. | Each tile and draft receives a separate ledger entry. |
| render | Compare rendered chart results with the same snapshot and role. | Return the link on success. Keep a failed draft out of the accepted revision. |
| reconcile | Inspect previously issued jobs and object handles. | Resolve once. An uncertain write stays pending with an operator incident. |
| complete | In one transaction save a new state, advance the correct head, finalize receipts and append the terminal event. | For successful metadata or BI-only turns inherit unchanged analysis fields. |
| cancel / stop | Halt undispatched work, cancel issued work, reconcile it and finalize a reason code. | Keep the previous branch head. Reconnect by turn ID. |

## Worker implementation

1. Rotate through tenant and active-owner pairs from the trusted dispatcher. Bind both identifiers locally in each transaction. Claim a queued turn with `FOR UPDATE SKIP LOCKED`. Record a fresh opaque token and increment the attempt. Release locks immediately after the claim event. The dispatcher uses configured active tenants rather than a role that bypasses row security.
2. Renew the 30-second lease every 10 seconds using database time. Each database write checks tenant, turn, lease token, unexpired lease and allowed phase. If renewal affects zero rows, abandon the worker and ignore its late output. A per-call attempt identifier also rejects responses from older model attempts within one lease.
3. Set transaction-local `kestrel.lease_token` and lock the turn before changing an operation. The authoritative `turns.deadline_at` bounds new dispatches. Its checkpoint copy serves diagnostics. Reserve a stable step key, e.g. `chart:1:values`. Store a digest over normalized action inputs. A duplicate key with a different digest is an invariant failure. Reuse a confirmed result, reconcile dispatching or unknown, and authorize a new dispatch only from reserved.
4. Use a conditional update from reserved to dispatching and require exactly one returned row. Persist dispatching **before** crossing a service boundary. A process may die after the remote commit and before saving the reply. A replacement worker first inspects the remote system through the stored marker. If lookup cannot prove success or absence, park the operation as unknown. The local transaction alone cannot guarantee exactly-once delivery.
5. Before any success, atomically compare the expected branch version and current lease. The state parent must be the branch head. A branch fork starts at zero with its fork state as head. Complete one turn and one event. Reject stale attempts without mutating the active analysis.

### Primary query and recovery

One turn performs at most one primary analysis. The unique primary key for this purpose is the tenant and turn where operations.kind is query. A renewed lease or different step key cannot reserve a second query. Bind every retry to the original operation ID and immutable input digest. Only the BI adapter can select the separate preview kind. Apply the combined tile budget. Serialize issued operations within one turn.

When a reply is lost, look up the receipt by the original operation under fresh scope. A ready receipt returns the original result ID. A missing receipt is unknown. A stop reservation on the same key can prove that a late submit is fenced. A timeout, scope change or serialization conflict keeps the outcome unresolved until a fresh inspection. See [warehouse recovery](../diagrams/Warehouse.mmd).

Acquire a recovery lease in reconciling and bind its token locally before changing status. Resume running only after all dispatching and unknown operations settle, with live budget and no cancellation. An unsent reservation may continue under its original key and current lease. An unresolved operation also blocks dispatch of another effect while the turn is running. Settlement remains available during recovery. Cancellation wins over publication.

### Crash, timeout and cancellation cases

| Situation | Required action |
|---|---|
| Claim lost before any effect | If any operation is pending, first obtain a recovery lease and settle it. Requeue after expiry only with no pending effects and rebuild from durable fields. A new token fences the old worker. |
| User cancels while queued or waiting | Lock the turn and close directly only if no pending effects exist. If the commit won the race, report the terminal result. |
| User cancels during a write | Mark the intent. Stop new dispatches. The fenced recovery path may still inspect or cancel old work. Preserve any created private object for reconciliation. |
| Warehouse read interrupted | Confirm job outcome and scope. Unknown outcome blocks a second automatic submit. A confirmed failed query can be run by a new user turn. |
| Chart fails after data verification | Surface the authorized handle from checkpoint.verified_result_id. A failed turn leaves branch version unchanged. A new request can explicitly reference that result. |
| Worker crashes while reconciling | Reacquire the recovery lease after expiry. Retry inspection with backoff, never the uncertain write. At two minutes escalate with turn and operation IDs. Allow work on a different branch. |
| All compute paths unavailable | Preserve history and deterministic lookups that still have complete evidence. Return a retryable status for unsupported work. Do not claim a successful analysis. |

### Execution budgets

Limit each graph to 32 node visits, two attempts per model call, six total transport attempts, one output repair and one retrieval repair per turn. One original warehouse submission per analysis and six tiles maximum. Distinct BI preview queries count against an aggregate dashboard budget. Budget depletion stops new work and leaves reconciliation active for issued work.

Start with a five-minute clarification expiry and at most two questions per turn. When entering needs_input, store the positive active budget left as `remaining_ms` in the checkpoint and clear `deadline_at`. Restore that remainder on the next claim. A 90-second user wait with 40 seconds left must resume with 40 seconds. Keep the absolute clarification expiry separate. New authorizations and source checks apply on resume. Proposed worker deadlines are 60 seconds per analysis and 120 seconds for a dashboard on development hardware. Interactive latency targets are stricter and measured separately. Termination never skips reconciliation.

## UI behavior that makes the workflow testable

The composer stores one key per deliberate command and persists the last observed event offset. Reconnect by turn ID, deduplicate event IDs and fetch the current turn when a gap is detected. Progress shows stage labels, outstanding clarification, cancellation status and a short recovery message. Buffer generated plans internally. A failed partial narrative is explicitly superseded by a verified response.

Above the result show the applied filters, population rule, metric revision, calendar and snapshot. Users can reset to a new topic or branch from a successful earlier turn. Enable the dashboard link only after artifact verification. Keep an accessible table fallback when a chart is unavailable. Native edits are checked again before a later assistant revision.

## Development checks

R09 rejects delayed summary writes after branch or permission changes. R10 proves receipt lookup on PostgreSQL before K24 replays a real worker interruption. Carry the original operation key across retries. Record only correlation IDs under R03.

## Interactive checkpoints

The [interactive bridge](../apps/interactive/bridge.py) resolves an admitted command from PostgreSQL and binds the current scope before constructing context. [Memory](../apps/interactive/context.py) combines bounded recent questions, an older summary, the last accepted analytical state and fresh schema bindings. Treat a follow-up as a constrained edit. Preserve every unrelated predicate, interval and ranked entity. A clarification cannot replace the prior analysis.

A durable [terminal rejection](../apps/interactive/terminal.sql) accounts for an authenticated invalid proposal. An unknown delivery freezes the thread. Inspect its history and independent boundary evidence. The [retirement review](../apps/interactive/isolation.py) can isolate an independently confirmed old dispatch for unrelated work. It cannot replay the question or grant access to a result.
