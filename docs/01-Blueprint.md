# Kestrel engineering blueprint

Kestrel is a working codename for an air-gapped analytics assistant. A user can ask about a certified metric, refine it across turns, preserve a cohort and create an editable private Apache Superset dashboard. The first delivery proves this path on one warehouse and one sales domain. The pilot warehouse and control databases both use PostgreSQL 17. Oracle is a future warehouse option subject to the [adapter qualification gates](../docs/10-Engineering-decisions.md). They use separate credentials, data and budgets.

## What the team is building

| Decision | Implementation | Boundary |
|---|---|---|
| Deployable shape | One Python package with API, workflow worker and catalogue job entry points. One Next.js client. | Scale the stateless API and leased workers separately. Keep vLLM and Superset in their supported runtimes. |
| Durable state | PostgreSQL owns the thread, branch, leased turn, operation ledger, replay stream, accepted analysis and result metadata. | Warehouse rows, prompt dumps and UI credentials stay out of workflow checkpoints. |
| Data authority | Versioned metric registry maps IDs to vetted SQL templates, certified views and approved dimensions. | The application validates a plan. The warehouse enforces data scope and computes facts. |
| AI | One bounded LangGraph workflow with deterministic nodes, optional model calls and typed outputs. | Every model route gets the same action restrictions. Exact metadata and known edits can bypass generation. |
| Search | Scoped catalogue lookup, lexical search, optional vector retrieval, approved joins and one focused repair. | Mirabase and trained routing compete against the baseline after the end-to-end path works. |
| BI | Superset REST adapter with a restricted set of operations. An MCP client is an optional adapter behind the same contract. | A request creates a private draft. Wider publication is outside the pilot. |
| Release | Immutable local bundle plus compatible predecessor, smoke fixtures and evaluation reports. | All inference, embedding, observability, identity, document lookup and chart rendering run on premises. |

### First working slice

Follow the same request through every boundary. For “Show India net revenue in 2025”, the UI creates a thread and submits a turn at version zero. The worker resolves `net_revenue@5`, country India, INR and the calendar year. The certified query returns 400 from the synthetic fixture. Commit one snapshot and send one terminal event. Reload the page, ask for the top five, then ask about **those same five** in 2024. The answer is 180. A fresh ranking would return 270.

The project has a higher bar than executable SQL. A superficially valid answer of 270 must fail acceptance. The query, analytical state and dashboard all preserve the same group of five IDs.

## Proposed repository

The following is the target source tree. This kit supplies design documents, reference SQL, schemas, examples and checks. Create the application directories as their first tickets land. Keep generated SDKs isolated from handwritten code.

```text
kestrel/
  README.md
  pyproject.toml                 # shared backend dependency lock and tools
  uv.lock
  apps/
    web/                         # Next.js, TypeScript, internal static assets
      app/threads/[id]/page.tsx
      features/chat/             # composer, status, clarification, event resume
      features/analysis/         # filter chips, date basis, result table
      features/bi/               # private drafts, native Superset links, edits
      lib/api/                   # generated client + authenticated SSE wrapper
    api/main.py                  # route registration, identity and dependency graph
    worker/main.py               # fair tenant polling, leases and graceful shutdown
    catalogue/main.py            # import, validate and promote one version
  src/kestrel/
    domain/                      # pure data types, no framework imports
      analysis.py                # period, filters, ranking, cohort, state delta
      turn.py                    # transition guards, deadline and attempt budgets
      policy.py                  # caller scope, effective action and deny reasons
      dashboard.py               # tile, revision and desired state
    application/
      commands.py                # accept, clarify, branch, cancel, edit
      reads.py                   # history, scoped results, stream replay
      workflow.py                # graph composition, checkpoint envelope
      nodes/                     # resolve, retrieve, plan, validate, execute, verify
      reconcile.py               # pending side effects and orphan handling
      ports.py                   # typed interfaces used by application services
    adapters/
      postgres/                  # repositories, transaction context, event counter
      catalogue/                 # exact, lexical, vector and document retrievers
      inference/                 # model profiles, router, deadlines, vLLM client
      warehouse/                 # dialect implementations, compiler, preflight
      superset/                  # read, preview, create, compare, refresh
      telemetry/                 # allowlisted span fields and counters
    http/                        # auth, routes, DTOs, events, problem responses
  contracts/                     # public OpenAPI and internal JSON schemas
  db/                            # application migrations and rollback smoke tests
  warehouse/                     # reference PostgreSQL adapter, SQL and scoped receipts
  analytics/sales/               # metric definitions, views, fixtures, gold SQL
  prompts/                       # named templates plus schema and prompt revisions
  eval/                          # frozen cases, scorers and incident regressions
  tests/{unit,contract,db,workflow,bi,load,offline}/
  deploy/{local,cluster,airgap,observability}/
  docs/                          # design decisions, contracts and operator notes
```

**Dependency rule.** Domain objects depend only on the Python standard library. Application services depend on domain types and ports. HTTP handlers and workers share those services. Adapters implement ports and translate provider errors into typed outcomes. Create adapters at process start. A model prompt cannot import a connector or supply a connection string.

**Development checks.** K01, K03 and K05 start independently. R01 limits data use, R02 assigns every API operation and R03 establishes redacted traces across hosts. Use the explicit dependencies in the backlog when scheduling work across phases.

## Interfaces to implement

| Port and method | Typed input and output | Required failure behavior |
|---|---|---|
| UnitOfWork.accept | Principal, key, request digest, branch version → ticket | Retry the same payload by reading the committed receipt. Reject drift. |
| WorkflowStore.claim / save | Tenant, turn, lease, stage, checkpoint → fenced version | A stale lease loses every subsequent write. |
| ScopeResolver.resolve | Authenticated subject, action, resource IDs → current allow set and decision reference | On missing scope fail closed. Evaluate again on resume and artifact access. |
| Catalogue.resolve | Domain, catalogue revision, scoped task, token cap → evidence set | Return missing requirements explicitly. Exclude withdrawn items even in stale indexes. |
| Generator.propose | Role, input envelope, schema revision, deadline → typed candidate | Errors distinguish timeout, invalid shape, capacity and policy. No tools execute here. |
| Compiler.compile | Approved analysis and metric revision → statement template, typed binds, expected columns, cost policy | Unsupported dimensions or joins produce clarification. |
| Warehouse.submit / lookup / cancel | Operation ID, compiled plan, scope, deadline → job or terminal manifest | Unknown remote completion enters reconciliation before any resubmit. |
| BI.apply / inspect | Principal, object marker, expected native revision, desired spec → external IDs and observed revision | Preserve uncertain state. A conflicting native edit yields a conflict. |
| Evaluator.verify | Manifest, frozen expectations, scope and chart values → decision and reason codes | Use deterministic numeric comparison and leave unverifiable claims out. |

## Runtime ownership and scaling

- **HTTP.** Validate token and input. Keep transactions short. The stream is a projection of committed events. Stateless API replicas can serve the next reconnect.
- **Worker.** Claim one turn at a time per slot with a database lease. The trusted dispatcher rotates tenant and active-owner pairs. A per-tenant ring prevents a hot department from monopolizing the queue. The pilot uses PostgreSQL as the durable queue and event store. Wake-up notifications can reduce polling delay.
- **Catalogue job.** Read metadata under a service scope. Build immutable projections in staging. Run assertions, promote one revision and invalidate affected caches. An additional metadata source cannot extend a user's rights.
- **Inference.** Backpressure on waiting time and KV usage. Interactive requests outrank asynchronous summaries. Do not hold a PostgreSQL transaction during inference or BI requests.
- **Storage.** Separate app, Superset metadata and warehouse databases. Store manifests and opaque result references in the application. Keep row payloads in the warehouse. Reference an immutable warehouse snapshot or a dedicated derived-result service with independent expiry.
- **Client.** Same-origin reverse proxy fronts web and API. For bearer authentication use a streaming fetch client with an SSE parser. Keep tokens out of paths. Treat native dashboard opens as separate authorization checks.

## Configuration ownership

Version these settings together as a release manifest. Use a stable UUID for `release_id`. Store only references to secrets. Release manifests and previously used templates must remain available across rollback.

| Settings | Pilot defaults or derivation | Owner |
|---|---|---|
| App and database | Python 3.12, PostgreSQL 17, psycopg 3, FastAPI, Pydantic 2, LangGraph, Node 24-compatible Next.js | Application lead pins approved patch levels and locks |
| Concurrency | One open turn per branch. Pool cap per process is floor of database connection budget divided by maximum connected processes. Reserve connections for operations. | Database lead |
| Inference | Desktop pilot uses 6,144 rendered input and 2,048 reserved output tokens, one active sequence at 8,192. The 16,384 profile is a separate scale trial. | Inference lead |
| Recovery | 30 s worker lease, renew every 10 s, 1 s poll cap with jitter. Separate edit, database and model deadlines. | Platform lead |
| Scope and retention | Current authorization decision, active catalogue, approved expiry values and identity issuer. | Data steward and identity owner |

## Source baseline and change discipline

Design revision 0.3 extends the team's review draft 0.1 sections A-E and its pilot checks. Requirements F01-F10 and quality gates Q1-Q8 are mapped to executable or planned evidence in the delivery plan. The reference design chooses one implementation per critical path. Exceptions need an architecture decision record with owner, alternatives, new failure modes, migration and rollback.

For each change, update the schema or contract first, then the reference case, handler and worker together. A schema change that removes a field must wait until old workers drain and the last supported checkpoint version can still resume.

## What informed the design

| Published approach | Decision for this pilot | How to test it |
|---|---|---|
| [Uber QueryGPT](https://www.uber.com/us/en/blog/query-gpt/) describes intent, table selection and column pruning. | Narrow the domain before choosing columns. Retain mandatory keys, grain and policy fields in code. | Add near-identical tables and 100 unrelated columns. Check survival of every required key at the fixed token budget. |
| [OpenAI's internal data agent](https://openai.com/index/inside-our-in-house-data-agent/) combines institutional context with data definitions and evaluates against reference queries. | Version the definitions, isolate corrections by user and compare computed results against reviewed SQL. | Change a definition and replay old sessions. A new version needs explicit provenance. |
| [Snowflake Cortex Analyst](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst) documents limits on using previous query results in follow-ups. | Store ordered, scoped result references for exact follow-ups. | T4 must preserve A-E after the underlying order changes. |
| [Mirabase's context compiler](https://github.com/mirabase/mirabase/blob/v0.12.0/docs/architecture.md) assembles sourced material under a budget. | Compare it as an optional document adapter after proving the simpler path. | Measure complete evidence, tokens, withdrawal delay and cold-start behavior on the same cases. |

These examples guide implementation. Only local comparisons can establish which approach improves this warehouse and these users.

## Dynamic development path

The [interactive path](../diagrams/Interactive.svg) reuses the authenticated application boundary. Separate the complete metadata browser, scoped planning, approved execution and private dashboard services. The [reading guide](read-interactive.md) traces one result from an independently granted relation. The [interactive register](../planning/Interactive.md) records acceptance separately from the original pilot.
