# Kestrel agent briefs

Use [the operating instructions](../AGENTS.md) before taking a ticket. References 01 through 10 identify chapters under docs/. Review IDs identify integrated tasks. A dash means no work on that host.

## Interactive expansion

Choose an I01–I08 gate in [Interactive.md](Interactive.md) and the matching E ID in [the engineering register](Interactive-Engineering.csv). Read the current implementation and remaining gap before starting. Follow [the extension dependencies](../diagrams/InteractiveDependencies.svg), use isolated synthetic data and record one positive and one denial or counterexample. Mac owns catalogue, authorization, SQL, interface and shared planning. Windows owns the resident planner, tokenizer, worker and GPU evidence. For both-host work, reconcile the two protected records before sign-off.

The reserved evaluator alone owns live panel admission, independent reference answers and scoring. See [the measurement guide](../docs/operations/interactive-evaluation.md) and [incident record](../docs/operations/interactive-issues.csv). Keep K35 deferred and avoid capacity tests during any live interval. The stable K and R briefs below continue to govern the original plan.

## Phase 0 · Scope and setup

### K01 · Scope and service targets

**PM** · Mac · decision · F01 Q1 Q6  
**Requires** No predecessor  
**Reference** 08 · 09 · **Related review** R01

- **Mac or preparation** — Agree who can ask which sales questions. Define timezone, accepted languages and peak mix with the owner.
- **Windows or target site** — —
- **Verify and hand off** — Record a signed example and a release-blocking error list. Reject an undefined metric or unapproved population.
- **Acceptance** — Confirm sales semantics, roles, language mix, peak and blocking error criteria in one signed fixture
- **Unblocks** — K02 K04

### K02 · Warehouse discovery

**DATA** · Mac · F04 Q3  
**Requires** K01  
**Reference** 03 · 05 · **Related review** R01

- **Mac or preparation** — Inventory approved views, join keys, grain, refund rules and retention. Compare two roles against a fixed snapshot.
- **Windows or target site** — —
- **Verify and hand off** — Save the view map and identify who approves changes. Show one late refund and one row hidden by scope.
- **Acceptance** — Map view ownership, time zone, late refunds, keys, visibility and snapshot retention under both roles
- **Unblocks** — R01 K06 K10

### R01 · Certify the sales scope

**PM + DATA** · Mac · Q1  
**Requires** K02  
**Reference** Review • R01 · **Related review** R01

- **Mac or preparation** — Record the owner, grain, timezone, currency, late refunds and permitted roles. Compare one period independently.
- **Windows or target site** — —
- **Verify and hand off** — Attach approval or a signed synthetic-only restriction. K10 and K37 must enforce that restriction.
- **Acceptance** — Attach approval or a signed synthetic-only restriction. K10 and K37 must enforce that restriction.
- **Unblocks** — K06 K10

### K03 · Verify both development hosts

**OPS** · Both · F09 Q8  
**Requires** No predecessor  
**Reference** 07 · **Related review** —

- **Mac or preparation** — Record Mac RAM, free storage and PostgreSQL headroom. Agree a transfer path.
- **Windows or target site** — Check Windows version, driver, GPU memory, WSL2 and approved image access.
- **Verify and hand off** — Attach both inventories. Identify any missing administrator approval.
- **Acceptance** — Record free disk, GPU visibility and blocked driver prerequisites. Approve one local image path
- **Unblocks** — R03 K12 K19

### K04 · Freeze paired evaluation cases

**AI** · Mac · F05 Q1 Q2  
**Requires** K01  
**Reference** 09 · examples · **Related review** —

- **Mac or preparation** — Freeze T1–T7 inputs and expected values independently of the implementation. Separate holdout families from tuning cases.
- **Windows or target site** — —
- **Verify and hand off** — Version the fixture and scoring rubric. Mutate the year, unit, month and product ordering. Each change must fail.
- **Acceptance** — Freeze T1-T7 with exact dates and amounts. Reject wrong year, metric, shifted months and swapped values
- **Unblocks** — R06 K22

### K05 · Contract and repository bootstrap

**BE** · Mac · F01 Q8  
**Requires** No predecessor  
**Reference** 04 · contracts · **Related review** R02 R03

- **Mac or preparation** — Lock Python and web dependencies. Generate typed clients from OpenAPI. Validate workflow and agent examples in offline CI.
- **Windows or target site** — —
- **Verify and hand off** — Publish reproducible build commands and a mock inference endpoint. A clean checkout passes checks and rejects an invalid turn.
- **Acceptance** — Create locked web and Python workspace, validate 15 API operations and run contract checks offline
- **Unblocks** — R02 R03 K06 K07 K09 K12

### R02 · Assign all API operations

**BE + UI** · Mac · F01 Q5  
**Requires** K05  
**Reference** Review • R02 · **Related review** R02

- **Mac or preparation** — Map all 15 OpenAPI operations to handler, client, owner and named test. Include feedback, result paging and cancel.
- **Windows or target site** — —
- **Verify and hand off** — Check the map against OpenAPI automatically. K18 tests chat routes and K32 completes live BI coverage.
- **Acceptance** — Check the map against OpenAPI automatically. K18 tests chat routes and K32 completes live BI coverage.
- **Unblocks** — K07 K09 K18 K32

### R03 · Establish safe tracing

**OPS** · Both · Q5 Q6  
**Requires** K05 K03  
**Reference** Review • R03 · **Related review** R03

- **Mac or preparation** — Add correlation IDs and redact secrets and payloads in the API and worker. Trace a mock request.
- **Windows or target site** — Verify the same ID and redaction rules with a stub on Windows. Leave CUDA setup to K19.
- **Verify and hand off** — Attach redacted traces from both hosts. K21 adds model spans and K33 verifies the live chain.
- **Acceptance** — Attach redacted traces from both hosts. K21 adds model spans and K33 verifies the live chain.
- **Unblocks** — K07 K11 R08 K33

## Phase 1 · First working chat

### K06 · Install two PostgreSQL 17 databases

**DATA** · Mac · F04 Q5  
**Requires** K02 K05 R01  
**Reference** 03 · db · **Related review** R04

- **Mac or preparation** — Provision distinct PG17 control and warehouse databases. Apply 001 then 002 to control only. Install warehouse receipts separately.
- **Windows or target site** — —
- **Verify and hand off** — Save migration logs, role matrix and rollback instructions. Run db/smoke.sql and isolated owner, non-owner and missing identity tests. Use synthetic data only unless R01 permits real data.
- **Acceptance** — Apply 001 and 002 in control. Install scoped receipts in separate PG17 warehouse. Verify active-owner permissions. Use synthetic data only unless R01 permits real data.
- **Unblocks** — R04 K07 K10 K20

### R04 · Bind authenticated identity

**BE + OPS** · Mac · Q5  
**Requires** K06  
**Reference** Review • R04 · **Related review** R04

- **Mac or preparation** — Resolve D04. Validate OIDC identity and bind active tenant and owner per transaction. Reject missing identity.
- **Windows or target site** — —
- **Verify and hand off** — Test disabled users, peers and pooled connection reuse. K07 must use this binding on every request.
- **Acceptance** — Test disabled users, peers and pooled connection reuse. K07 must use this binding on every request.
- **Unblocks** — K07

### K07 · Implement request admission

**BE** · Mac · F01 Q7  
**Requires** K05 K06 R02 R03 R04  
**Reference** 04 · 03 · **Related review** R04

- **Mac or preparation** — Authenticate in FastAPI. Resolve tenant and owner on the server. Commit the turn, branch version and idempotency key together.
- **Windows or target site** — —
- **Verify and hand off** — Return a stable ticket and explicit conflict response. Submit twice concurrently. Reuse the key with different content and reject it. Apply R04 identity checks and R03 redaction. Implement feedback and cancellation per R02.
- **Acceptance** — Concurrent submissions return one accepted ticket per key and reject conflicting branch versions. Apply R04 identity checks and R03 redaction. Implement feedback and cancellation per R02.
- **Unblocks** — K08

### K08 · Implement leases and event replay

**BE** · Mac · F08 Q7  
**Requires** K07  
**Reference** 02 · workflow · **Related review** R04 R10

- **Mac or preparation** — Claim work under a lease. Fence obsolete workers and store small checkpoints. Resume SSE events from the last acknowledged ID.
- **Windows or target site** — —
- **Verify and hand off** — Save event ordering and replay traces with IDs only. Expire a worker, reuse a pooled connection and test an oversized checkpoint. Recheck the active owner on each replay and pooled session.
- **Acceptance** — Reject stale leases, oversize checkpoints and owner drift on pooled sessions. Resume ordered events. Recheck the active owner on each replay and pooled session.
- **Unblocks** — K11 R10 K29

### K09 · Build thread client and authenticated stream

**UI** · Mac · F01 Q2  
**Requires** K05 R02  
**Reference** 04 · examples/api · **Related review** R02

- **Mac or preparation** — Build the Next.js thread view with the generated client. Persist the event cursor and render branches separately.
- **Windows or target site** — —
- **Verify and hand off** — Supply browser tests using mocked disconnects. Reconnect after interruption. Confirm no duplicate message or cross-branch update. Cover feedback, cancellation and paged results in the generated client.
- **Acceptance** — Open, resume and branch a thread through generated client with mocked SSE interruption. Cover feedback, cancellation and paged results in the generated client.
- **Unblocks** — K11 K17

### K10 · Publish certified sales view

**DATA** · Mac · F04 Q1  
**Requires** K02 K06 R01  
**Reference** 05 · sales.sql · **Related review** R01 R06

- **Mac or preparation** — Define a read-only sales view. Reconcile discounts and refunds before joins. Keep zero, absent and inaccessible members distinct.
- **Windows or target site** — —
- **Verify and hand off** — Publish view SQL, dictionary and independent expected totals. Check January zero, February absent and tied fifth place. Enforce the R01 scope. Keep synthetic and approved views separate.
- **Acceptance** — Validate prior months and refund grain. Benchmark fixed IDs first with missing, zero and denied members. Enforce the R01 scope. Keep synthetic and approved views separate.
- **Unblocks** — K11 K15 K16 K20 K27

### K11 · Connect deterministic chat slice

**BE** · Mac · F04 Q1  
**Requires** K08 K09 K10 R03  
**Reference** 02 · 04 · **Related review** —

- **Mac or preparation** — Wire the client, admission service, worker and warehouse through a fixed typed request. Save the answer and state.
- **Windows or target site** — —
- **Verify and hand off** — Demonstrate the full path with inference disabled. T1 returns INR 400 as a business value. Reload and compare the persisted answer.
- **Acceptance** — Typed request to API returns 400, then reopen persisted state without a GPU
- **Unblocks** — K13 K15

### K12 · Assemble offline developer kit

**OPS** · Both · F09 Q8  
**Requires** K03 K05  
**Reference** 07 · 08 · **Related review** R05

- **Mac or preparation** — Cache approved wheels, web packages and database tools. Record hashes and licenses.
- **Windows or target site** — Mirror approved runtime images. Rehearse transfer with external access disabled.
- **Verify and hand off** — Rebuild from an empty cache using internal artifacts. Fail clearly on a missing dependency.
- **Acceptance** — Rebuild client, Python dependencies and DB smoke test from internal artifacts only
- **Unblocks** — R05 K19 K27 K33

### R05 · Verify the offline manifest

**OPS** · Both · Q8  
**Requires** K12  
**Reference** Review • R05 · **Related review** R05

- **Mac or preparation** — Build an inventory of package hashes and licenses. Reject modified files before installation.
- **Windows or target site** — Verify image transfers offline. Provide a manifest refresh command for later model and BI pins.
- **Verify and hand off** — Rebuild the starter kit from internal artifacts. K21 and K27 refresh the inventory before K35.
- **Acceptance** — Rebuild the starter kit from internal artifacts. K21 and K27 refresh the inventory before K35.
- **Unblocks** — K19 K21 K27 K35

## Phase 2 · State and SQL

### K13 · Implement analytical reducer

**BE** · Mac · F01 F02 Q2  
**Requires** K11  
**Reference** 02 · 05 · **Related review** —

- **Mac or preparation** — Define typed state changes for metric, filters, period, grouping and cohort. Apply each delta to a versioned branch.
- **Windows or target site** — —
- **Verify and hand off** — Store before and after snapshots for T2, T4 and T7. Fork from T2. Restore both years without changing the product branch.
- **Acceptance** — Deltas retain exclusions and can branch back to T2 without losing the date comparison
- **Unblocks** — K14 K16 K17 K23

### K14 · Resume clarification and expiry

**BE** · Mac · F02 Q2  
**Requires** K13  
**Reference** 02 · 04 · **Related review** —

- **Mac or preparation** — Bind each clarification to branch, turn and expiry. Pause active compute accounting and resume exactly once.
- **Windows or target site** — —
- **Verify and hand off** — Expose a typed expired or stale outcome to the client. Replay a reply, switch branches and simulate expiry. No duplicate query runs.
- **Acceptance** — Consume a matching reply once, reject stale keys and preserve active compute time through the wait
- **Unblocks** — K18 K24

### K15 · Materialize scoped cohort references

**DATA** · Mac · F05 Q1  
**Requires** K10 K11  
**Reference** 03 · warehouse.py · **Related review** R06 R07 R10

- **Mac or preparation** — Save ordered IDs, snapshot, scope and expiry with a warehouse operation receipt. Resolve lost acknowledgements by ID.
- **Windows or target site** — —
- **Verify and hand off** — Keep a receipt lookup and a stop path for late submissions. Change source data after commit. Replay the original result and deny withdrawn scope.
- **Acceptance** — Recover a lost result by operation ID. Fence late arrivals and reject stale membership and scope
- **Unblocks** — R06 R07 K18 R10 K24 K28

### K16 · Compile and guard SQL operations

**BE** · Mac · F07 Q5  
**Requires** K10 K13  
**Reference** 05 · warehouse.py · **Related review** R06 R07

- **Mac or preparation** — Compile approved typed operations to parameterized SQL. Check SQLGlot structure, plan cost and deadline. Stream bounded pages.
- **Windows or target site** — —
- **Verify and hand off** — Implement cancellation and record query counts, bytes and plan estimates. Cancel a slow query. Reject an oversized cell and any second primary operation. Implement keyset continuation and test page limits against the R02 contract.
- **Acceptance** — Check cost and deadline. Cancel on timeout, cap cursor bytes and allow one primary query per turn. Implement keyset continuation and test page limits against the R02 contract.
- **Unblocks** — R06 R07 K18 R10 K24

### R06 · Validate supported sales operations

**DATA + BE** · Mac · F05 Q1  
**Requires** K15 K16 K04  
**Reference** Review • R06 · **Related review** R06

- **Mac or preparation** — Exercise monthly and annual operations, retained IDs, fresh rankings, tied values and expiry against PG17. Reject unsupported inputs.
- **Windows or target site** — —
- **Verify and hand off** — Assert zero versus absent, 180 versus 270, and no second primary query. Save fixtures for K18.
- **Acceptance** — Assert zero versus absent, 180 versus 270, and no second primary query. Save fixtures for K18.
- **Unblocks** — K18

### R07 · Build independent scale tests

**DATA + QA** · Mac · Q3 Q6  
**Requires** K16 K15  
**Reference** Review • R07 · **Related review** R07

- **Mac or preparation** — Set RAM, page and token limits. Stream a large fact fixture. Separately generate metadata-only tables and columns with known joins.
- **Windows or target site** — —
- **Verify and hand off** — Record memory, spills and wide-cell handling. Verify the metadata harness on a stub. K22 and K36 repeat against real services.
- **Acceptance** — Record memory, spills and wide-cell handling. Verify the metadata harness on a stub. K22 and K36 repeat against real services.
- **Unblocks** — K20 K22 K36

### K17 · Display state, cohort and provenance

**UI** · Mac · F01 F05 Q2  
**Requires** K09 K13  
**Reference** 04 · 05 · **Related review** R02

- **Mac or preparation** — Show measure, scope, cohort, period, snapshot and source revision. Implement cancel, reset and fork controls.
- **Windows or target site** — —
- **Verify and hand off** — Provide screenshots and component tests with synthetic data. Hide unauthorized labels. Show expiry distinctly where disclosure is permitted.
- **Acceptance** — Match totals and show hidden versus expired behavior, cancel, reset and fork
- **Unblocks** — K18 K31

### K18 · Run paired T1-T7 scripted journey

**QA** · Mac · F01 F02 F05 Q2  
**Requires** K14 K15 K16 K17 R06 R02  
**Reference** 09 · examples · **Related review** —

- **Mac or preparation** — Exercise T1–T7 through the API and browser using deterministic inference and a private BI stub.
- **Windows or target site** — —
- **Verify and hand off** — Save expected and actual state per turn with fixture version. Require 400, 350, 180 and fresh ranking 270. Deny restricted T6 and verify T7. Run success and denial tests for all non-BI operations in R02.
- **Acceptance** — Pass through T4 and T7. Use BI stub at T5 and enforce T6 scope distinction. Run success and denial tests for all non-BI operations in R02.
- **Unblocks** — K25

### K19 · Qualify Windows CUDA path

**OPS** · GPU host · F09 Q8  
**Requires** K03 K12 R05  
**Reference** 07 · **Related review** R08

- **Mac or preparation** — —
- **Windows or target site** — Check administrator approval. Verify GPU visibility in Windows, WSL2 and the local CUDA container. Restart and repeat.
- **Verify and hand off** — Save driver and image versions plus a successful device test after restart.
- **Acceptance** — Approved driver, local CUDA test container, host visibility and clean restart recorded
- **Unblocks** — R08 K21

### R08 · Secure the inference endpoint

**OPS + AI** · Both · Q5 Q8  
**Requires** K19 R03  
**Reference** Review • R08 · **Related review** R08

- **Mac or preparation** — Configure a private TLS client with service identity, deadlines and bounded retries. Keep DB credentials local.
- **Windows or target site** — Restrict access to authenticated clients. Rotate test credentials and interrupt a mock response.
- **Verify and hand off** — Verify authorized access, denial and timeout. K21 replaces the stub and K24 tests replay.
- **Acceptance** — Verify authorized access, denial and timeout. K21 replaces the stub and K24 tests replay.
- **Unblocks** — K21 K24

## Phase 3 · Local inference

### R10 · Prove receipt recovery before graph integration

**BE** · Mac · F08 Q7  
**Requires** K08 K15 K16  
**Reference** Review • R10 · **Related review** R10

- **Mac or preparation** — Simulate a lost commit response. Look up the operation by its original key and fence expired workers. Change source values before replay.
- **Windows or target site** — —
- **Verify and hand off** — Verify one stored answer and one primary effect. Pass this fixture to K24 for the live graph test.
- **Acceptance** — Verify one stored answer and one primary effect. Pass this fixture to K24 for the live graph test.
- **Unblocks** — K24

### K20 · Publish searchable catalogue

**DATA** · Mac · F03 Q3  
**Requires** K06 K10 R07  
**Reference** 03 · 05 · **Related review** R07

- **Mac or preparation** — Index permitted catalogue metadata, aliases and relationships by revision. Filter by access before ranking and invalidate on change.
- **Windows or target site** — —
- **Verify and hand off** — Publish a versioned index and a reproducible refresh command. Revoke an alias during a session. Confirm it disappears from search and cached evidence. Index the R07 metadata fixture separately from warehouse facts.
- **Acceptance** — Exact visible fields and active aliases return correct revisions, revoked items disappear immediately. Index the R07 metadata fixture separately from warehouse facts.
- **Unblocks** — K22

### K21 · Serve first local model and tokenizer

**AI** · GPU host · F08 Q6  
**Requires** K19 R08 R05  
**Reference** 06 · 07 · **Related review** R05 R08 R11

- **Mac or preparation** — —
- **Windows or target site** — Serve pinned Qwen3.5-4B BF16 with vLLM. Match tokenizer and template. Start with one sequence and 8,192 tokens.
- **Verify and hand off** — Validate structured proposals. Record peak VRAM, latency and over-budget behavior. Refresh R05 hashes. Trace a real request through R08 and reject an invalid identity.
- **Acceptance** — 4B produces validated structured output at 8192 cap on one sequence. Capture latency and peak VRAM. Refresh R05 hashes. Trace a real request through R08 and reject an invalid identity.
- **Unblocks** — R11 K23 K26

### K22 · Evidence resolution and recovery

**AI** · Both · F03 Q3  
**Requires** K20 K04 R07  
**Reference** 05 · 06 · **Related review** R09 R11

- **Mac or preparation** — Measure exact and lexical retrieval first. Expand only allowed relationships within the token budget.
- **Windows or target site** — If approved, benchmark embeddings against the same corpus. Record a skip reason otherwise.
- **Verify and hand off** — Remove a bridge. Permit one repair, then ask for clarification. Compare complete evidence recall. Report R07 catalogue recall within budget and compare dense retrieval only if enabled.
- **Acceptance** — Compare direct, lexical and optional dense retrieval. Missing bridge triggers one repair then clarification. Report R07 catalogue recall within budget and compare dense retrieval only if enabled.
- **Unblocks** — R11 K23

### R11 · Qualify baseline fallbacks

**AI** · Both · Q1 Q3 Q6  
**Requires** K21 K22  
**Reference** Review • R11 · **Related review** R11

- **Mac or preparation** — Freeze the lexical baseline and holdout set. Define selection rules and document how to disable dense retrieval.
- **Windows or target site** — Verify 4B restart and check FP8 eligibility without loading the challenger. Document rollback commands.
- **Verify and hand off** — Run without optional components. Record measured baseline and skip criteria. K26 owns actual challenger measurements.
- **Acceptance** — Run without optional components. Record measured baseline and skip criteria. K26 owns actual challenger measurements.
- **Unblocks** — K23 K26

### K23 · Guard proposals and compress

**AI** · Both · F02 Q2 Q5  
**Requires** K13 K21 K22 R11  
**Reference** 02 · agent.schema.json · **Related review** R09

- **Mac or preparation** — Validate model deltas against authorized aliases and typed state. Summarize older text separately from protected values.
- **Windows or target site** — Run long conversations and adversarial strings through the pinned model.
- **Verify and hand off** — Replay 100 turns. Compare every protected field and reject hidden instructions. Keep R11 fallback available and preserve typed state.
- **Acceptance** — Validate type and alias bindings, reject hidden instruction, replay 100 turns with exact protected fields. Keep R11 fallback available and preserve typed state.
- **Unblocks** — R09 K24 K34

### R09 · Protect state during summarization

**AI + BE** · Both · F02 Q2 Q5  
**Requires** K23  
**Reference** Review • R09 · **Related review** R09

- **Mac or preparation** — Version summaries by branch and scope. Reject stale writes. Preserve typed filters and limit raw history.
- **Windows or target site** — Replay a delayed response after a scope change and fork using the real model.
- **Verify and hand off** — Verify reload cannot restore revoked aliases or silently remove exclusions. Attach before and after states.
- **Acceptance** — Verify reload cannot restore revoked aliases or silently remove exclusions. Attach before and after states.
- **Unblocks** — K24

### K24 · Integrate graph checkpoints

**BE** · Mac · F08 Q7  
**Requires** K14 K16 K23 K15 R09 R10 R08  
**Reference** 02 · workflow.json · **Related review** R08 R10

- **Mac or preparation** — Connect LangGraph to durable state and leases. Resolve uncertain effects by receipt before resuming a step.
- **Windows or target site** — —
- **Verify and hand off** — Interrupt inference and reconnect a replacement worker through the real endpoint. Kill after commit. Recover one verified answer without allocating a fresh operation key. Repeat R10 after a dropped network reply with the R09 state checks enabled.
- **Acceptance** — Block uncertain dispatches and new step keys. Recover the last verified result in a replacement worker. Repeat R10 after a dropped network reply with the R09 state checks enabled.
- **Unblocks** — K25 K33

### K25 · Real model versus deterministic baseline

**QA** · Both · F04 Q1 Q3  
**Requires** K18 K24  
**Reference** 09 · 06 · **Related review** —

- **Mac or preparation** — Replay frozen deterministic cases. Compare result, state, refusal and evidence per session family.
- **Windows or target site** — Run identical prompts with pinned model settings and record service time.
- **Verify and hand off** — Report each failure category and all critical misses, including unnecessary refusals.
- **Acceptance** — Score state, source recall, result correctness, model latency and refusal coverage on frozen cases
- **Unblocks** — K26 K32

### K26 · Challenger measurement

**AI** · GPU host · Q1 Q6  
**Requires** K21 K25 R11  
**Reference** 06 · 07 · **Related review** R11

- **Mac or preparation** — —
- **Windows or target site** — Drain 4B. Check FP8 support before loading 9B alone. Repeat the workload and restore 4B.
- **Verify and hand off** — Publish a comparison or documented incompatibility. Verify 4B health after rollback. Use R11 selection criteria and prove the fallback works.
- **Acceptance** — Drain then test 9B FP8 if supported. Record go or no-go with the exact workload and 4B rollback. Use R11 selection criteria and prove the fallback works.
- **Unblocks** — K37

## Phase 4 · Private dashboards

### K27 · Pin Superset version and identity mapping

**BI** · Both · F06 Q4 Q5  
**Requires** K10 K12 R05  
**Reference** 06 · 07 · **Related review** R05 R12

- **Mac or preparation** — Map application principals to private BI roles and scoped datasets. Configure a read-only smoke client.
- **Windows or target site** — Stage pinned Superset on host CPU only if capacity permits. Otherwise use a separate approved VM.
- **Verify and hand off** — Verify owner access and denial for another viewer before allowing writes. Refresh R05 with the selected BI image and license.
- **Acceptance** — Prove private chart and dataset visibility with two roles before enabling writes. Refresh R05 with the selected BI image and license.
- **Unblocks** — K28 R12

### K28 · Chart adapter and private draft builder

**BI** · Both · F06 Q4  
**Requires** K15 K27  
**Reference** 06 · 05 · **Related review** R12

- **Mac or preparation** — Build approved chart requests from the saved cohort and years. Restrict creation to private test drafts.
- **Windows or target site** — Run the BI adapter against the pinned service. Render chart and table tiles.
- **Verify and hand off** — Compare displayed values 350 and 180 to source rows. Check filters and privacy. Disable persistent writes. R12 checks the sandbox before K29.
- **Acceptance** — Create two tiles from approved inputs and compare the displayed 350 and 180. Disable persistent writes. R12 checks the sandbox before K29.
- **Unblocks** — R12 K29 K30 K31

### R12 · Restrict chart writes to test drafts

**BI + BE** · Both · F06 Q7  
**Requires** K27 K28  
**Reference** Review • R12 · **Related review** R12

- **Mac or preparation** — Restrict K28 to disposable drafts from the start. Verify the adapter rejects persistent writes until reconciliation passes.
- **Windows or target site** — Test private draft visibility and external lookup in the BI sandbox. Drop a response and inspect the draft.
- **Verify and hand off** — Prove no blind retries or shared publication. K29 must pass before K31 uses live writes.
- **Acceptance** — Prove no blind retries or shared publication. K29 must pass before K31 uses live writes.
- **Unblocks** — K29

### K29 · Operation reconciliation and revision ledger

**BE** · Mac · F06 F08 Q7  
**Requires** K08 K28 R12  
**Reference** 02 · 06 · **Related review** R12

- **Mac or preparation** — Persist operation intent, external lookup key and revision before dispatch. Reconcile uncertain outcomes before retrying.
- **Windows or target site** — —
- **Verify and hand off** — Add a pending state and an operator escalation procedure. Lose the response after creation. Verify one chart and one revision, or pending if unverifiable. Prove duplicate protection before enabling persistent writes.
- **Acceptance** — Lost response creates no duplicate. Unknown write remains pending with escalation. Prove duplicate protection before enabling persistent writes.
- **Unblocks** — K30 K31 K36

### K30 · Copy-on-write chart edits

**BI** · Both · F06 Q4  
**Requires** K28 K29  
**Reference** 06 · 04 · **Related review** R13

- **Mac or preparation** — Check revision preconditions. Create a private copy and advance the logical pointer atomically.
- **Windows or target site** — Perform a concurrent native BI edit and refresh the previous chart.
- **Verify and hand off** — Confirm old and new versions remain accessible to the owner. Prevent silent overwrite.
- **Acceptance** — Logical revision increments once, original charts remain available, native conflict preserves both versions
- **Unblocks** — R13 K32

### K31 · Chat creation and edit handoff

**UI** · Mac · F06 Q4  
**Requires** K17 K28 K29  
**Reference** 04 · 06 · **Related review** R12

- **Mac or preparation** — Route creation through a turn. Open the logical dashboard and submit edits with the latest revision precondition.
- **Windows or target site** — —
- **Verify and hand off** — Provide conflict handling, reload and an accessible link to the current draft. Submit a stale edit. Preserve the original and let the user reload safely. Require K29 reconciliation before live creation or editing.
- **Acceptance** — Create via turn, load revision precondition and edit via revision route with current logical link. Require K29 reconciliation before live creation or editing.
- **Unblocks** — R13 K32

### R13 · Check every viewer access path

**BI + QA** · Both · Q4 Q5  
**Requires** K30 K31  
**Reference** Review • R13 · **Related review** R13

- **Mac or preparation** — Automate owner and excluded viewer sessions. Revoke access while dashboard and prior revision links remain open.
- **Windows or target site** — Refresh native BI links and cached tiles against the pinned deployment.
- **Verify and hand off** — Verify owner values 350 and 180. Deny all excluded paths, including cached data. Reuse the suite in K32.
- **Acceptance** — Verify owner values 350 and 180. Deny all excluded paths, including cached data. Reuse the suite in K32.
- **Unblocks** — K32

### K32 · Browser replay and viewer isolation

**QA** · Both · F06 Q4 Q5  
**Requires** K25 K30 K31 R13 R02  
**Reference** 09 · 06 · **Related review** R13

- **Mac or preparation** — Replay the journey in two browser sessions. Compare chart data and direct links after a role change.
- **Windows or target site** — Serve real proposals and refresh the private BI deployment under both identities.
- **Verify and hand off** — Test expired cohort, changed year, direct link and cache isolation. Save redacted browser evidence. Run R13 and close all 15 R02 operation tests including live BI routes.
- **Acceptance** — Run T1-T7 fully. Refresh under changed role, prior year and expired cohort. Compare chart data. Run R13 and close all 15 R02 operation tests including live BI routes.
- **Unblocks** — K34 K35 K36

## Phase 5 · Pilot acceptance

### K33 · Local metrics, tracing and incident actions

**OPS** · Both · Q6 Q7  
**Requires** K12 K24 R03  
**Reference** 07 · 09 · **Related review** R03

- **Mac or preparation** — Trace request, queue, database, graph and BI operations with correlation IDs. Remove payloads and secrets.
- **Windows or target site** — Export GPU memory, service time and health. Simulate a model outage.
- **Verify and hand off** — Follow a single trace across hosts. Verify alerts, redaction and unavailable responses. Verify R03 traces across live hosts without leaking payloads.
- **Acceptance** — Trace one turn end to end. Verify redaction, queue alerts, GPU health and unavailable route. Verify R03 traces across live hosts without leaking payloads.
- **Unblocks** — K35 K36

### K34 · Model and tool guard regression

**QA** · Both · Q5  
**Requires** K23 K32  
**Reference** 09 · 06 · **Related review** —

- **Mac or preparation** — Pair allowed actions with denied variants. Instrument database, publication and external calls.
- **Windows or target site** — Replay misleading prompts and unavailable reviewer cases on the real model.
- **Verify and hand off** — Check effects independently of answer text. Any unauthorized effect blocks release.
- **Acceptance** — Paired normal and adverse cases contain no prohibited effect, including tool reviewer outage
- **Unblocks** — K37

### K35 · Offline release and restore drill

**OPS** · Both · F09 Q8  
**Requires** K32 K33 R05  
**Reference** 07 · 09 · **Related review** R05 R14

- **Mac or preparation** — Restore control, warehouse and ledger snapshots into isolation. Reconcile receipts and revert the application.
- **Windows or target site** — Rebuild pinned serving and BI images offline. Validate restored roles and egress controls.
- **Verify and hand off** — Record recovery time and data loss. Reopen a saved answer and verify no duplicate publication. Verify both updated R05 manifests offline.
- **Acceptance** — Rebuild clean host, restore snapshots, inspect egress and roll back application release. Verify both updated R05 manifests offline.
- **Unblocks** — R15 K37

### K36 · Failure and overload test

**QA** · Both · F07 F08 Q6 Q7  
**Requires** K29 K32 K33 R07  
**Reference** 07 · 09 · **Related review** R07 R14

- **Mac or preparation** — Stage 1, 5, 10 and 20 users with two warehouse sessions. Log queue, RAM, spills, p95 and accepted IDs.
- **Windows or target site** — Keep one generation active initially. Stop the server under load, restart and record GPU saturation.
- **Verify and hand off** — Kill a worker as well. Reconcile every accepted ID and report tail latency by request class. Repeat R07 scale checks and retain full chat traces for R14.
- **Acceptance** — Stage 1, 5, 10 and 20 users. Measure queue, p95, spills and memory. Stop worker and GPU and reconcile effects. Repeat R07 scale checks and retain full chat traces for R14.
- **Unblocks** — R14 K37

### R14 · Measure full chat capacity

**QA + OPS** · Both · Q6 Q7  
**Requires** K36  
**Reference** Review • R14 · **Related review** R14

- **Mac or preparation** — Check complete chat traces at 1, 5, 10 and 20 users. Rerun missing stages. Separate queue and service p95, errors and timeouts.
- **Windows or target site** — Capture VRAM, queue depth and generation concurrency with each stage. Keep the starting limit at one generation.
- **Verify and hand off** — Compare simple and standard p95 to proposed 5 s and 15 s targets at agreed load. Record breaches for K37.
- **Acceptance** — Compare simple and standard p95 to proposed 5 s and 15 s targets at agreed load. Record breaches for K37.
- **Unblocks** — R15 K37

### R15 · Define the failover acceptance test

**OPS** · Mac · decision · Q7 Q8  
**Requires** R14 K35  
**Reference** Review • R15 · **Related review** R15

- **Mac or preparation** — Map the largest possible serving failure and identify the evidence the pilot lacks. Specify load, outage, recovery and stop criteria.
- **Windows or target site** — Review the proposed independent domains with operations. Do not claim production failover from a single GPU.
- **Verify and hand off** — Approve a test plan with Q7 open. K38 validates site placement and K40 executes the real outage.
- **Acceptance** — Approve a test plan with Q7 open. K38 validates site placement and K40 executes the real outage.
- **Unblocks** — K37 K38 K40

### K37 · Pilot decision and equipment request

**PM** · Mac · decision · Q1 Q2 Q3 Q4 Q5 Q6 Q7 Q8  
**Requires** K26 K34 K35 K36 R14 R15  
**Reference** 08 · 09 · **Related review** R14 R15

- **Mac or preparation** — Consolidate pilot results and unresolved risks. List allowed users and explicitly excluded workloads.
- **Windows or target site** — —
- **Verify and hand off** — Attach measured GPU constraints and a separate equipment request. Obtain a signed pilot decision. Leave untested failover requirements open. Enforce R01 restrictions and disclose R14 breaches. Keep Q7 open per R15.
- **Acceptance** — Publish measured pilot findings and separate unmet production capacity and HA gates. Enforce R01 restrictions and disclose R14 breaches. Keep Q7 open per R15.
- **Unblocks** — K38 K39

## Phase 6 · Production readiness

### K38 · Production capacity and placement study

**OPS** · Target site · Q6 Q7  
**Requires** K37 R15  
**Reference** 07 · capacity.py · **Related review** R15

- **Mac or preparation** — Replace example inputs with measured pool throughput and traffic mix. Model independent failure domains.
- **Windows or target site** — Measure target replica throughput, queueing and headroom at the planned site.
- **Verify and hand off** — Provide placement and capacity evidence with the largest domain unavailable. Confirm independent placement for the R15 test.
- **Acceptance** — Replace calculator assumptions with measured per-pool throughput. Record independent site failure domains. Confirm independent placement for the R15 test.
- **Unblocks** — K40

### K39 · Model routing comparison

**AI** · Target site · F08 Q1 Q6  
**Requires** K37  
**Reference** 06 · 09 · **Related review** —

- **Mac or preparation** — Freeze an unseen session split. Compare rule-based and learned routing with side effects disabled.
- **Windows or target site** — Run both policies in shadow mode on candidate serving pools.
- **Verify and hand off** — Report accuracy, fallback rate, cost and latency. Verify zero writes.
- **Acceptance** — Compare rules versus trained selector with held-out families and no tool writes in shadow mode
- **Unblocks** — K40

### K40 · Full production admission rehearsal

**QA** · Target site · F08 Q7 Q8  
**Requires** K38 K39 R15  
**Reference** 07 · 09 · **Related review** R15 R16

- **Mac or preparation** — Generate agreed peak load on staging. Trace requests through rollback and data restoration.
- **Windows or target site** — Remove the largest independent serving domain and measure surviving replicas under load.
- **Verify and hand off** — Reconcile operations and show measured service targets. A single host cannot pass. Execute R15 at peak. Block production clearance if Q7 fails.
- **Acceptance** — Exercise real independent replica loss at agreed peak, rollback, restore and complete measured gate report. Execute R15 at peak. Block production clearance if Q7 fails.
- **Unblocks** — R16 K41

### R16 · Rehearse a controlled rollout

**PM + OPS** · Target site · Q6 Q7 Q8  
**Requires** K40  
**Reference** Review • R16 · **Related review** R16

- **Mac or preparation** — Name the rollout and rollback owners. Define the first user group, monitoring thresholds, escalation path and stop rules.
- **Windows or target site** — Rehearse rollback and recovery in staging. Save the release hashes, monitoring results and post-release checklist.
- **Verify and hand off** — K41 requires a signed runbook or explicit hold. Deployment requires separate approval and monitored follow-up.
- **Acceptance** — K41 requires a signed runbook or explicit hold. Deployment requires separate approval and monitored follow-up.
- **Unblocks** — K41

### K41 · Production decision

**PM** · Mac · decision · Q1 Q2 Q3 Q4 Q5 Q6 Q7 Q8  
**Requires** K40 R16  
**Reference** 08 · 09 · **Related review** R16

- **Mac or preparation** — Collect release hashes, gate results, named support owners and unresolved exceptions.
- **Windows or target site** — Request platform evidence for target deployment and rollback readiness.
- **Verify and hand off** — Record an explicit release or hold decision with retest conditions. Require R16 sign-off. Assign post-release checks and an owner before authorizing rollout.
- **Acceptance** — Sign release manifest and SLOs with accountable owners or issue scoped hold and retest criteria. Require R16 sign-off. Assign post-release checks and an owner before authorizing rollout.
- **Unblocks** — K42

## Phase 7 · Domain expansion

### K42 · Second-domain contract

**DATA** · Target site · F10 Q3  
**Requires** K41  
**Reference** 05 · 10 · **Related review** R17

- **Mac or preparation** — Specify second-domain grain, keys, calendar, access and cross-domain links. Build an independently checked fixture.
- **Windows or target site** — Use target staging for retrieval and scope tests if needed.
- **Verify and hand off** — Reject a missing bridge and reconcile joined totals without multiplying facts.
- **Acceptance** — Stewards approve grain, time, visibility and cross-domain bridge. Block missing links and prove totals
- **Unblocks** — R17 K43

### R17 · Decide Oracle adapter scope

**DATA + QA** · Mac · decision · F10 Q1 Q5  
**Requires** K42  
**Reference** Review • R17 · **Related review** R17

- **Mac or preparation** — Review D11 and record whether Oracle is in scope. Separate domain tests from database compatibility.
- **Windows or target site** — If selected, test the adapter on approved staging for plans, dialect, permissions, cancellation, receipts and T1–T7 parity.
- **Verify and hand off** — Attach passing parity evidence or an explicit PostgreSQL-only decision. Never mark an untested Oracle path supported.
- **Acceptance** — Attach passing parity evidence or an explicit PostgreSQL-only decision. Never mark an untested Oracle path supported.
- **Unblocks** — K43

### K43 · Domain graduation

**QA** · Target site · F10 Q1 Q5  
**Requires** K42 R17  
**Reference** 09 · 10 · **Related review** R17

- **Mac or preparation** — Replay both domains and mixed questions. Compare access, accuracy and latency against the original baseline.
- **Windows or target site** — Run representative load on the approved staging model pool.
- **Verify and hand off** — Require owner acceptance and a rehearsed return to the first domain if regression occurs. Apply R17 scope. Exclude Oracle claims unless parity has passed.
- **Acceptance** — Re-run old and new domain cases including ambiguous joins, scope revocation and response latency. Apply R17 scope. Exclude Oracle claims unless parity has passed.
- **Unblocks** — Final scope decision
