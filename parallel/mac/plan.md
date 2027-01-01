# Mac development decisions

The reviewed 0.3 tracker, contracts and graph stay at the baseline. Work on dev/mac, using Python 3.12 and Node 24. The Mac implementation lead is Codex (Mac). The paired Windows implementer is the independent Codex (GPU) lane. PM, DATA, identity, OPS and BI approvals must identify the actual responsible people. None are inferred from OS accounts.

## K01 and D01

[D01](decisions/D01.md) records the project owner’s approval of the [synthetic sales scope](scope.synthetic.json). The language split, load and traffic mix are provisional. Test administrator and data steward roles have no implicit warehouse access. INR net revenue ranks on the full period, then product ID ascending. Preserve retained membership and order. Missing is unavailable. Withhold a comparison after withdrawal of a member.

K02 and K04 may proceed under D01. D02 and R01 govern data readiness separately. Preserve the owner record on rollback. Stop new work and mark K01 blocked if the approval is withdrawn or the scope changes beyond it. No production access, publication, purchasing or deployment is authorized. The live Mac tracker uses the task IDs and decisions in this branch. Its tracked counterpart is the unchanged parallel baseline.

## K03 · Mac host and transfer agreement

Codex (Mac) owns the Mac inventory. Codex (GPU) supplies Windows evidence. The agreed source transfer is restricted Git fetch by branch and commit. The receiver checks ancestry against the last reviewed commit, reviews paths, diff and status, and runs only its own reviewed tests. Both push URLs stay disabled. Private bundles are fallback snapshots. Verify the digest in a separate approved channel before importing. No database credentials, runtime images or model files cross via Git. Windows OPS must confirm a local image path, administrator approval, driver, WSL2, GPU and transfer evidence before combined completion.

Mac mini measured 2026-12-29, macOS 26.5.2 arm64, Apple M4, 10 CPUs, 16 GiB unified memory. Disk free was 39.0 GiB at the database run. Protect 20 GiB free and limit disposable data to 10 GiB. Plan 1 GiB for PostgreSQL, 2 GiB for API and worker and 3 GiB for UI and browser. Cluster settings use 128 MiB shared buffers, 4 MiB work memory and a 256 MiB per-process temporary file limit. Two active warehouse sessions are the application budget. The database also needs separate control and admin connections. These settings are tuning inputs, not evidence of concurrent headroom at peak.

### Repeat the local checks

Use a trusted PostgreSQL 17 tool directory and the locked Python environment. A local build can use the upstream PostgreSQL 17.12 source archive, SHA-256 `9cf136a703d8ee2f83465c43be4e9e8e7930c82b0bfba13be7e2537be769ac55`. In the extracted source directory, with the Mac command line tools installed, set PREFIX to the absolute checkout path ending in /.private/pg17 and run the following.

```sh
./configure --prefix="$PREFIX" --without-icu --without-readline
make -j4
make install
```

Run `python -B checks/isolated_pg.py --bin "$PREFIX/bin" --scale` from the checkout. The runner uses a fresh owner-only directory, Unix peer authentication and no TCP listeners. It removes inherited libpq endpoint settings and runs the database scripts with Python isolated mode. This avoids checks/queue.py hiding the standard library queue module during the psycopg import. Without --scale the million-row probe is skipped. Keep the existing PostgreSQL 18 installation and any system databases untouched.

Normal and failed tests stop and discard only this scratch cluster. If a stop fails, inspect the private data directory and its postmaster before cleanup. Roll back the test tooling by reverting the K03 commit. No service registration, system settings or migration outside the disposable cluster is needed.

## K02 warehouse discovery

The synthetic source uses a security-barrier projection over a private schema. The discovery role cannot read the backing tables. An indexed per-line aggregate preserves both one-to-many event sets without fan-out. [The source map](../../analytics/sales/README.md) documents the stable IDs and D02. Withdraw by revoking source visibility. Roll back tests by discarding the isolated database. Preserve the owner decision. R01 must check one period independently. Request independent DATA review of date boundaries, late refunds and grants before using this mapping beyond the synthetic exercise.

## R01 sales restriction

[The owner’s D02 restriction](decisions/D02.md) and [the R01 manifest](../../analytics/sales/restriction.json) permit synthetic use only. The default comparison is prior year using the same approved business basis. Before K10 or K37 run `python -B -m checks.sales_scope --dataset synthetic_only --environment synthetic_pilot` against the actual intended data class and target. A successful check does not authorize release. K10 must use the same guard at installation. K37 must attach its output and require a separate pilot decision. Real data and production are unsupported, with no override. Stop use of the fixture and withdraw grants on rollback. Keep the owner evidence. Independent DATA review is requested for the debit and credit reconciliation before any broader use.

## K04 frozen regression

Use [sales v1](../../eval/sales/v1/README.md) for R06 and K22. D08 approves the critical set. English examples do not establish multilingual performance. The validation family stays out of training. Changes require a new revision and an independent data check against the source. Roll back by selecting the previous digest and scorer together. The first version has no earlier application baseline.

## K05 contract bootstrap

Use [the offline CI command and workspace instructions](../../CONTRIBUTING.md). uv and npm are installed locally. Their locks pin Python 3.12 and Node 24 dependencies without an extra build backend. The two generated clients share the existing OpenAPI operations, response types and parameters. Validation uses Draft 2020-12 and precompiled Ajv functions. Stream bodies are explicit caller-owned reads. The browser transport uses same-origin requests only. Secrets are obtained per request and never put in URLs. The separate FastAPI loopback fixture has four fixed outputs, no tools, a strict body cap and no privileges. The single-process mock makes no GPU throughput or tokenizer claim.

The Mac reference scripts named checks/queue.py and checks/warehouse.py shadow standard and application imports when called by path. Run new modules with `python -B -m checks.NAME` and use the isolated runner for the existing PG checks. Keep the reviewed contract unchanged. The local source guard is a heuristic, with mandatory human review before any publication. Roll back this workspace by stopping the loopback service, selecting the prior compatible checkout and recreating environments from its pins. No database upgrade is involved. Reconcile external effects before any later rollback.

## R02 operation inventory

[All 15 operations](operations.csv) have named FastAPI bindings, generated Python and TypeScript calls and named in-process HTTP tests. Codex (Mac) owns BE, UI, DATA and the BI client in this lane. The implementation column tracks the resource service. Missing services fail closed. K18 exercises the deterministic service, K32 the live dashboard path. Re-run `python -B -m checks.api_map` and `python -B -m unittest discover -s tests/contract` with regeneration checks. Roll back the bindings, clients and inventory together on incompatibility. No wire changes.

## R03 local tracing

A fresh server UUID travels to the worker in the trusted job. No inbound trace context, headers, SQL, data, exception strings, user or object IDs enter the four-field sink. The HTTP stage covers the response lifetime. Disable access logging on synthetic service launchers. Use only local span sinks and count dropped spans separately. [Replay evidence](handoffs/R03.md) covers the synthetic queue. K07 persists the correlation across admission, K08 retrieves it after restart. K21 and K33 still need live spans. Roll back by disabling the local sink and reverting the middleware with its callers. Keep redaction and payload logging disabled.

## K06 provisioning

[Role matrix, migration log and rollback](../../db/Synthetic.md). The synthetic test cluster accepts only local peers with access to the private socket. Fresh databases and four distinct non-owner service logins exercise actual grants. The warehouse cap is enforced across reader and executor. Dedicated administration and control connections fit in the 18 connection test ceiling. Retain the existing 128 MiB shared buffers and 4 MiB work memory. The new numbered scripts are additive to the reviewed migrations. R04 supplies the verified identity and K10 adds the read-only sales projection.

## R04 identity binding

D04 uses an isolated local issuer with an ephemeral per-process key, exact issuer and audience, short-lived JWTs and synthetic subjects. Each request validates signature, algorithm, type, dates, subject and permitted claims. The synthetic issuer has no discovery endpoints, remote keys, real credentials or production mode. A real provider needs its own independently verified integration. Only the issuer and subject identify the principal. Ambiguous memberships fail closed. Neither browser nor model can select tenant, role, scope or entitlements.

The control migration 004 adds narrow, fixed-search-path subject and grant functions with no public access. Short control transactions lock active grants, bind both IDs and current warehouse scope locally, reject revision drift and clear session state on pool return. Disabling, remapping or changing permissions invalidates earlier bindings. Retest on every snapshot, resume, row page and object read. The analyst needs explicit analysis and result rights. A viewer can read only owned objects with applicable grants. Administrator and steward have no default data access. An independent dashboard read never implies permission to retrieve a result. Keep previously exposed analytical prose behind result checks.

API and worker pools each allow four connections and twenty waiters. The warehouse limit remains two in total. Local login only through a private test socket. The R04 rollout invalidates earlier development sessions on restart. Roll back by stopping the isolated service and rebuilding a clean cluster with the matching migrations and lock. Never make the previous schema available to an identity-aware service without its grants. See [independent review requests](handoffs/review.md).

## K09 synthetic thread workspace

Build from apps/web with npm run build. Run npm test -- --config playwright.workspace.ts using installed Chrome. The loopback production build uses same-origin mocked API calls in tests. Session tokens stay in memory. Only synthetic credentials belong in this development screen. Event cursors are scoped to the tab and turn. Fresh authorized snapshots take precedence. Refresh after uncertain writes. Keep the server as authority for identity, branch version, replay and result access. Replace the development entry screen before any real identity rollout.

## K07 request admission

[API bindings](operations.csv) use short READ COMMITTED transactions. Validate the active subject before lookup and recheck the target on replay. Reserve the action and UUID with a digest of verb, normalized path and canonical body. A conflict waits for the winning commit and reads its compact receipt before version checks. No turn command retries an external effect. HTTP success follows transaction commit. Read cursors bind owner, policy, scope, operation and target to a creation-time high-water mark and keyset tuple. A process-local key expires them on restart. Resume listing from the beginning after an invalid cursor.

Twenty simultaneous HTTP admissions and twenty unfinished turns across the cluster are provisional test bounds. The latter uses a transaction advisory lock around a bounded index scan and insert. K08 enforces lease fencing. Cancellation closes queued or waiting work only when no uncertain effect remains. Running work retains a durable cancellation intent. Seven-day command retention starts at synchronous creation or terminal transition. Per-turn grant pins fail closed on policy drift. Never copy an old lease or credential into a new attempt. Use `python -B checks/isolated_pg.py --app-only --pattern test_admission.py` to repeat. Stop new traffic and reconcile active jobs before selecting a compatible prior application build. Do not remove receipts on rollback.

## K08 leases and replay

Use a bounded trusted owner roster with round-robin starting positions. A 30-second database-time lease renews every 10 seconds. An expired attempt always re-enters through reconciliation under a fresh token. With no effect record and active budget, allow one automatic requeue after the initial loss. A fourth claim after another loss closes unissued work. Any operation row requires an explicit receipt decision. Skip disabled identities. An operator must reconcile them outside user-facing grants.

Worker transactions verify current grants, token, phase and deadline. The checkpoint envelope adds a node visit counter, UUID references, release, version and scope. Only committed, current primary manifests qualify as verified result references. Event payloads stay private. One API connection is reserved for payload-free LISTEN notifications, leaving three request pool connections. Each live stream uses one wake flag with one event per authorized ledger read, a five-second heartbeat and a five-second send timeout. Start with twenty streams per process. Read after registration and every wake. An expired grant closes the stream. On rollback drain workers, preserve receipts and use a compatible lease-aware build. Never clear an outstanding intent manually.

## K11 synthetic application

[Run the local application](../../CONTRIBUTING.md#run-a-real-local-chat). Prefer one origin and a locally exported client to a second proxy for this pilot. The typed deterministic input pins the approved v1 snapshot. The materializer can write scoped receipts and read certified views. A trigger changes the source access version on withdrawals and grant edits. Revalidate the control principal, manifest, result and warehouse access before serving reopened results. No raw result enters a control checkpoint. A lost reply after commit is recovered by operation ID and digest under a fresh lease. Do not restart uncertain work with a new key. R10 must still prove interruption cases across the full compiler and cohort path.

The K08 change at `754ffcf` was independently reviewed by Windows at `514c0f5`. Measure the additional lookups at R14. Reauthorize before **every** emitted event, including buffered progress after a slow consumer resumes. Mac review also accepted K09 terminal validation at `8f5b970`. Stop the disposable app and use a prior matching export and migration set to roll back. No real data or persistent publish access.

## K13 · Preserve analytical state

Resolve a frozen, bounded sales proposal against one authorized turn, branch and version. The server derives explicit intent separately. Alias e1 binds the certified metric, e2 the product key, e3 the authorized ranked receipt, e5 month, e6 country and e7 India. Up to 20 more aliases identify reviewed product codes. No free identifiers, scope controls or membership from a proposal. Derive grouping from the four supported operations. Changing the date of a rank inherits the original ordered result unless a fresh ranking is explicitly requested. Preserve product exclusions and require explicit reversal.

Store typed state version 2 alongside the public AnalysisView. Read a legacy K11 envelope only if it exactly matches the original query. Preserve its receipt shape for reconciliation. Evaluate one branch head and active references per request. Reject expired or unrecognized state. No warehouse calls under a control lock. Use the immutable T2 parent for a fork at version zero. Roll back by draining workers and retaining the version 2 reader or recreating a disposable deployment from matching code and migrations. Do not let an older reader reinterpret the state.

## K14 · Clarification lifecycle

For unqualified synthetic India sales in 2025, ask whether to use the approved net revenue definition. Preserve the explicit T1 request as a deterministic route. Keep user replies in the private two-question history. Questions expire after five minutes. Under the worker lease, write the question, checkpoint and pause event atomically. Lock the turn after idempotency reservation for replies, reject a different branch, version or question, and check expiry with the exact database time used to record the reply. Trigger-owned remaining_ms survives the wait. Only a new worker claim restores the budget. The API role can expire idle questions, which avoids widening worker privileges. Use up to 20 rows per active owner every two seconds and recheck on snapshot reads. Disabled principals stay unavailable. No automatic resubmission.

## K16 · PostgreSQL compiler and budgets

SQLGlot 30.41.0 parses PostgreSQL only. Compile the exact four reviewed shapes and check allowed AST nodes, relations, fields, projection, join direction and bind names. Never accept SQL from an HTTP or inference response. Derive grouping, dates and a bounded filter list from the typed plan. For retained cohorts compare ordered IDs under the same warehouse snapshot and withhold descendants on parent withdrawal. Reuse warehouse/fixed.sql. Resolve missing comparisons with NULL, and compute monthly growth as change divided by prior rounded to six decimals, preserving NULL for missing or zero denominators. PostgreSQL aggregates product totals over the complete bounded receipt, independent of the displayed page.

Use the k_executor role in a read-only preflight transaction and repeat the plan check in the short receipt transaction. Only the receipt can be written there. Reject planner costs above 50,000, daily sequential scan estimates above 100,000 rows, joins above 250,000 rows and sorts above 8 MiB. These are conservative synthetic settings pending R07. Plan for at most 2 seconds, lock for 1 second and compute for 15 seconds within the 20-second transaction cap. Clip to the earlier turn deadline or grant or snapshot expiry. A 150 ms worker check observes cancellation and lost grants during execution. Cancel only the checked-out connection for that attempt, then discard that connection. Settle the operation before termination. Keep at most 256 recent query measurements without identifiers or content.

Server cursors fetch eight aggregates or fewer. Store at most 100 rows and 1 MiB. Return bounded ordinal pages signed for the result, scope, principal, revision and snapshot. A single lookahead cannot skip a row. Control and warehouse both recheck access. Keep the two-session database limit during testing, including a fixture administration connection.

## R06 · Financial checks

Reuse the frozen K04 oracle and fail on any changed fixture digest. The PG17 cases in tests/db/test_operations.py call the generated API, worker and aggregator without a result mock. The original five keep the result handle and order A, B, C, D, E. An explicit new rank in 2024 gets F, B, A, C, D. Retain zero, missing amounts and missing growth separately. Sum only observed amounts for a partial group and call out the missing count. K18 uses the same sales_turn check and frozen inputs. Direct source mutations in R06 only target a disposable synthetic cluster. Restore fixtures in finally blocks.

## R10 · Query recovery

A new lease inspects the original intent and digest. A confirmed ready receipt settles once and can resume with live grant, budget and no cancel. An empty successful lookup competes with late submission by recording a stop on that same key. A transport failure, a mismatched intent or unavailable authority never proves absence. Inspect again under a new lease with exponential delay capped at 30 seconds. After two minutes record one review_required audit event. Operators can join that event to operations by tenant, turn and query kind to obtain the immutable key. These records are private. Avoid identifiers in metrics.

Preserve an external acknowledgement even if user cancellation won. Only a committed success referencing the result, or a failed turn with that specific verified checkpoint, can display or reuse it. Turns awaiting reconciliation, denied, expired or cancelled remain unpublished. Never reissue a query to repair an uncertain response. K24 must repeat the same fault points with graph execution.

## K18 · Paired synthetic application

Run the existing K11 static web export, then python -B -m apps.pilot --scenario journey. Only this scenario wires apps/private_fixture.py. One ephemeral registry holds at most 64 owner-bound chart descriptors and no result rows. The API rechecks the successful turn, scope and both result references before returning a private handle. The preview checks both complete series and their order, refuses incomplete or mismatched inputs and renders an accessible comparison table. Editing on a separate branch creates a new private test copy. Nothing is written to Superset or the dashboard tables. Test handles are dropped with the process. Never use this fixture to claim K27, K29 or K32.

The real worker checks the current warehouse market grant before disclosing an alternative market. The wider regional case asks how to choose the group. A German financial query remains outside the initial four approved India operations. The version-zero monthly fork reads its source from the authorized turn. Keep the original branch and preview available after forking. Frozen input and result projections live in eval/sales. Reproducible, private screenshots can be requested by setting KESTREL_K18_CAPTURE=1 on the journey command.

## R08 · Independent client preparation

The Mac worker has a single private mutual TLS endpoint and a rotating bearer. Use the synthetic probe only under MAC-R08-001. Reject URL input, environment proxies, redirects, cookies, duplicate IDs, oversized streams, invalid envelopes and model changes. The slot admits one active generation. Retry only a known pre-connect timeout or unavailable health check within the original deadline. Retry counts cover the whole turn. Keep real inference off and retain the K18 worker. The next independent Mac implementation treats any summaries and all proposals as untrusted, with a deterministic path while waiting for K19 and K21.

## R11 · Fallback before comparison

Use eval/fallback/v1 and the original K04 freeze. Match exact terms first and recheck each surviving match with the original method. Only switch unresolved terms to lexical once. Withdrawn aliases, changed releases and missing joins cannot be repaired by broadening the original scope. No optional encoder, reranker or runtime switch. Keep 4B selection off until paired readiness and distinct live evaluation. The Mac backend will prepare scoped summary storage in the next numbered control migration and validate it with isolated PG17 before any model integration.

## K23 · Controlled edits

The synthetic pilot admits narrowly phrased single-product selections and exclusions. Require exact user text and prior state. Resolve a maximum of twenty named codes through the approved scoped product dictionary and check again in the transaction obtaining the current warehouse scope version. Use only metadata for code lookup. The dictionary is materialized from the first immutable synthetic snapshots inside the warehouse and has no amount columns. Keep snapshot population in the owner transaction before exposing future snapshots. Append exclusions, keep them on follow-ups, and support only an explicit reversal. History and model proposals confer no edit permission. Preserve original branch state when forking.

## R04 and K08 · Revocation at the source

An administrative change to identity or entitlement invalidates all that owner's active commands in the same transaction. Lock order is grants then turns. Revoke the lease and deny unissued work. If any operation is reserved, dispatching or unknown, preserve the original key, withhold output and record review_required. Do not re-enable a stale identity to settle the operation. An authorized operator must consult the ledger and independent receipt before deciding how to settle quarantined work. Its admission slot remains occupied. No runtime role gains administrative permissions. A rollback must retain the same fail-closed behavior or stop application traffic.

## R09 · Durable bounded conversation memory

The transcript stays in turns. The state reducer alone owns filters and membership. An idle worker can append a versioned topic summary after eight committed turns or when the full input reaches 80 percent of 6144 units. Always leave three recent citations separate and summarize a maximum of eight older sources. Omit all raw text, prior values and older context. At most eleven labels can enter the context. Keep the authoritative state when a summary is unusable. A five-minute ticket binds one subject, revision, branch head, catalogue and ordered sources. Never run inference while holding a database lock. If an optional candidate changes the source facts, discard it and reconstruct from exact topics once.

The development summary TTL is one day, configurable between one second and seven days. Active grants, current catalogue, branch version and citation expiry can withdraw it earlier. Older unversioned rows are retained but hidden. A duplicate save returns the committed ID for the same active revision. An expired or withdrawn summary cannot be revived under that same key. The disposable installation removes all synthetic history on cluster cleanup. Production archival schedules and erasure are outside this scope. Roll back to the last release with summary reads off, preserve append-only data and never drop the revocation fence.

## K24 · Local scheduling and recovery

Use the pinned Python LangGraph scheduler with the existing leased PostgreSQL checkpoint, events and operation ledger. Keep turns.checkpoint as the single durable workflow cursor. Never connect a remote graph or tracing service. R05 retains a separate compatible dependency kit for each revision. Require cold rebuild, recovery, cancellation and stale-attempt tests. Keep the deterministic path available without the paired inference endpoint. A lost model call requires independent confirmation of remote termination before the generation slot can be used again. Continue local preparations while K19, R08, K21, R11, K23 and R09 live checks remain outstanding.

## R08 and K24 · Interrupted model recovery

The Mac ledger records health calls and generation attempts inside the leased transaction before network I/O. One partial unique index enforces a single open generation across all roles and tenants. Keep attempts across leases. A definitive failure to connect can consume the second transport attempt. A complete invalid proposal permits one output repair on its own call. Six total attempts include probes. A lost or late response retains the slot across cancellation and process death. Block warehouse reservations, terminal success and retries until the ambiguity is resolved. Continue unrelated deterministic work. Back off at most 30 seconds between inspections. Escalate once after two minutes, or immediately on revocation. Keep the worker role separate from the operator.

For the MAC-K24-002 exercise, use one admission per original run and correlation. A separately authenticated operator must bind the original challenge, command and exact receipt bytes to a trusted issuer and a fresh, idle replacement. The verifier requires a private control-owner transaction, a valid, matching independent observation and an authenticated probe no more than 30 seconds old. This is a provisional development observation lifetime. Require the exact original model revision and a distinct run. Withhold acknowledgement if observations expire while waiting for locks. The database consumes the key only once and permanently fences the retired run. No original text, model content or credentials in this ledger. No operator endpoint or evidence provider is configured. Never fall back to manual row deletion. On rollback disable inference and preserve all outstanding rows.

## K12 and K35 · Docker-first deployment

Anurag Kumar authorized Docker-first synthetic development, Mac CPU Superset and staged application migration. Keep the native disposable clusters and independent kits for fallback and regression. The Mac maintains the application Compose project, image inventory, BI and deployment instructions. Windows owns the GPU service and its separate Compose project. Follow handoffs/docker.md. The stable tracker and shared API stay unchanged. Internal service discovery is local to one project. Never infer trust from a bridge, transport liveness or container health. Keep the remote route closed until R08 and K21 pass.

Use the multi-platform OCI index digest with an explicit target platform and an independent per-platform descriptor lock. This avoids AMD64 emulation on Apple Silicon while allowing a future separately tested build. Stage under the existing resource limits. Keep state in project-specific volumes. No host data mount, host credential forwarding, service publication outside loopback, automatic merge or new publication automation.

## K27 · Private dashboards on Mac CPU

D07 and the Docker extension place the synthetic BI sandbox on the Mac. Use Superset 6.1.0 with a dedicated metadata database and a warehouse role that can read only a short-lived projection. Test native Apple Silicon and Linux ARM64 separately. Never reuse the AMD64 digest. Replace Gamma in the active synthetic smoke test with a custom read-only role because the stock grants include writes and sharing. Verify the underlying grants directly as well as the HTTP responses. Deny any unapproved path or verb even to the owner. Keep temporary fixture setup separate from a user-initiated action. Do not activate persistent dashboard writes before K29.

## K06 and K11 · Container database isolation

Run a PostgreSQL 17 cluster per store with named data and socket volumes. A fixed peer map authenticates separate numeric container users over read-only socket mounts. No TCP listener, secret database URI, Docker socket, native data directory or external network is needed. Refuse an existing volume with the wrong role marker, database major or application ledger. A separate short-lived setup identity owns installation. Hold a session advisory lock and check the complete ordered migration prefix before applying outstanding transactional SQL. Bootstrap the synthetic subjects and catalogue once.

Use a separate k_results account for API result pages. It has read-only receipt and scoped membership access, no raw sales, receipt mutation or executor login. The worker has the only application materializer account. Allocate one transient warehouse connection per service and retain the database limit of two. Return the connection on exit to accommodate a BI read while idle. Development load testing must measure contention and failures before increasing any limit.

### K27 Linux placement

The private BI profile runs a single Superset process on a mutual TLS Unix socket with no IP network. The QA observer receives read-only metadata projections and a private application identity. The web and model services never mount these volumes. The only supplied BI route for now admits two logins and six read paths. Keep original user roles and grants across process restarts. The read-only reference image is frozen at MAC-R05-BI-002. Any later draft build needs its own verification and R05 update. Use a new uniquely named test project for disruptive grants, membership or expiry tests.

## K11 and K18 · CPU container application

Run the service roles from one locked CPython image. A dedicated loopback web gateway serves the exported Next.js application and forwards only core operations over a read-only Unix socket mount. Database roles are selected from fixed peer mappings. The separate private operator socket issues short-lived synthetic sessions only to the API user. Browser code has no issuer endpoint. Recreate the API to rotate the issuer. Preserve state by logging back in through the same active principal. The worker uses the existing LangGraph and lease implementation.

The web bridge is dedicated to the gateway. An internal-only bridge on the observed Docker version suppressed loopback publishing. Keep explicit IPv4 loopback publishing, IP masquerading and container-to-container forwarding disabled on this bridge, and network mode none for other roles. Use the Mac overlay for hot reload only. Use the QA overlay on a unique disposable project only. The shared test operator socket never enters a regular deployment. All test resources must be verified against their issued project name before removal. Use [the operator instructions](../../docs/deployment/core.md). Keep the recovered native environment and proceed with private CPU simulation and the separate K28 disposable draft checks.

## K24 · Containerized CPU simulation

Use a fixed synthetic runtime outside the real qualification path. The existing proposal validator and durable reservations are shared. Isolate the observer type and credential directory, never admit a synthetic observation to GPU retirement and never accept a fixture health response on the live client. A simulated registration contains only the local challenge, process identity and attempt ordinal, with an opaque correlation header. It expires after five seconds without dispatch. One generation may run. Refuse additional work on binding mismatch, stale credentials or full reservation storage. Use only disposable QA projects for fault injection. Preserve deterministic operations when no route is configured. A missing or unqualified remote must remain explicit. No fallback once an attempt has been sent.

## Docker K28 through K31 · Mac BI and BE

Use the exact K27 ARM64 receiver, a fresh project and a metadata tmpfs for comparison. Three read-only configuration mounts replace a rebuild of the validated runtime. Reader access binds one reviewed pair of original warehouse receipts and rechecks withdrawal for each query. Keep the normal profile closed. See docs/deployment/compose-drafts.md. The native lane can exercise R12's private marker in isolation. The application lane owns K29's PostgreSQL operation and revision ledger, K30 and K31 integration. Start with disposable fixtures and no ability to publish. Keep live routes gated until the required reconciliation and user evidence is verified.

## R12 · Single-use private chart control

The ARM64 Docker test extends MAC-K28-004 with a fourth read-only mount and one temporary metadata permit. Consume a reviewed digest for one native UUID, owner and source before dispatch. Use the existing current-user, independent grant and CSRF checks. The client discards the create response. A separate session inspects by native UUID with no retry or settlement. Restore the ordinary reader by leaving both test overlays out. Superset metadata persists only in the normal reader profile. For K29 use the control database, a unique operation for each step, a separate layout operation where Superset 6.1.0 associates charts, and compare-and-swap before promoting a verified revision. Do not route user writes through this test observer.

## K29 · Durable comparison ledger

Add control migration 011 under the existing deployment manifest. The worker and API retain their roles. A trigger restricted to the committed comparison attaches the logical pointer, both private tile references and revision with the existing state and turn transaction. A unique copy per chart and per native draft is required. Serialize on the dashboard before taking the turn, branch and operation locks for promotion. Qualify numeric native IDs with the registered Superset database UUID. Explicit edits go through the existing revision contract. Keep the handler gated by a private BI port.

Use a small separate adapter process under the existing observer identity to keep Superset sessions and the metadata review socket out of the worker, API, browser and inference services. Verify one precommitted operation against the approved templates. No additional datastore or message broker. Test this path in a fresh metadata tmpfs project before permitting durable private use. See docs/operations/dashboard-recovery.md.

## Private dashboard operation checks and presentation

GPU-K29-001 at Windows 48c7762 identified a late edit to the copy source that a current-only read could miss. The Mac API and worker now load at most two immutable journals. Verify the preceding source and current native definitions, their installation, template, chart associations, current grants and ordered source receipts. An unexpected change is a conflict. Keep both versions. Test with an independently authenticated Superset owner and a real chart update before and after promotion.

The Docker observer shares the two-session warehouse limit. A PostgreSQL server can release its role slot a little after a local socket close. Retry only local connection admission on a capacity refusal, up to four waits totalling 180 ms with a 250 ms cutoff. No statement or command is replayed. Reserve one control login for this observer and one for the API event listener. Leave the existing standalone API budget unchanged.

For K31 retain all 15 existing operations, schemas and auth rules. See the K31 handoff for the proposed optional response headers. The local receiver has no browser-facing network listener. Serve the private synthetic comparison through the same-origin web route, revalidate the logical link before displaying it, and leave remote native redirects disabled. A direct visit needs its own temporary login. Never transfer bearer credentials in a link or persist them in browser storage.

## K31 and R13 · Browser and native viewer checks

Keep v1 JSON unchanged. Add the optional same-origin via link and a single checked orientation to authorized dashboard reads after the GPU-K31-001 review. Recheck the source turn, both result references and the complete dashboard before rendering or refreshing. No raw native UI, SQL or additional public port. Test the Chrome path with the same disposable receiver and the production web export. R13 adds independent native checks of direct links, empty lists, warmed data, revoked sessions and denied responses. A live GPU replay remains in K32.

## R13 · Revalidate native access without a database credential

Use the existing adapter as a local authorization check for the only registered synthetic pair. The receiver uses Linux peer credentials over an already mounted private volume. No SQL or identifier can be supplied in a request, just read or write. The adapter checks current rights, cohort visibility and warehouse receipts using the existing bounded pools. A lost check denies the operation. An unregistered baseline allows only the original single-chart setup probe. The application keeps its independent before and after checks. Discovery is reduced to verified IDs and counts. The read-only deployment and temporary writer remain separate.

## K32 · One browser journey through the private Docker receiver

Use the production web export, two fresh browser processes and the existing R13 disposable receiver. The first session runs T1 through T4. A trusted local operator independently reads exactly one root with four original, consecutive turns, checks the typed plans and confirms every result row against the frozen fixture. The K28 comparison, authority and registration checks remain mandatory. Reject different years, extra turns, mixed branches, expired results or any new identifier supplied by the browser. The second session reopens the saved conversation and exercises the private write, comparison and recovery path. Compare observed successful HTTP methods, normalized paths and response codes with all 15 R02 operations. Retain only operation names. This control run does not qualify K25 or close K32.

Thread creation retains a single retry key for an unchanged title after an interrupted response. Clear the old composer before changing threads. Recheck thread and immutable root on selection, and refresh the first bounded page after creation. Keep drafts and authentication material out of browser storage.

## K33 · Keep diagnostics outside the application interface

Mac OPS. Leave R03's four-field contract unchanged and avoid another service on the development host. Opt in to one in-process observation window per container with a private same-user reader. Report only fixed stage, operation, class, aggregate and alert fields. The authorized control ledger remains authoritative across eviction and process replacement. Never use an absent span as evidence of a failed dispatch. GPU-K36-001 and d96eff4 require dedicated completeness accounting for the staged measurements. Treat partial scope, stale counters and mismatched turn sets as missing evidence.

## K20, K22 and K25 · Bind local execution to D02 metadata

The deterministic path could plan a valid fixed query even after the approved metric disappeared. Retain its typed compiler and add a bounded authorization check over the actual published definition. Avoid a separate index or a model call. Use the same pin for deterministic, fallback, remote and draft dispatch. Keep the historical answer readable after compatible retirement, withdraw it on explicit revocation, recheck at the read boundary and require a current release for new effects. See [catalogue](catalogue.md) and MAC-K22-002. An isolated PostgreSQL plan showed the cost of an unrestricted origin join under row security. Follow the unique operation and result identities and test actual page work on the 100-turn fixture.

## K23 · Match the development family at the Mac boundary

Reproduce GPU-K23-004 using actual bound state, prior summaries and independent synthetic application requests. Keep the projection bytes unchanged. Reuse one standalone, period-only parser for the deterministic path and simulator. A translated request does not authorize a filter edit. Test contextual variants against an independent D02 amount and the original Windows aggregate digest. Developer variants remain in one group, separate from K25 validation and frozen holdout.

## K25 · Separate deterministic replay from live inference coverage

Use the existing K18 journey, temporal ledger and K04 projection. Reconstruct current sources under the same bound analyst for each state-bearing observation. Score all cases including omissions, classify refusal and unsafe outcomes independently of prose and preserve the denominator. Keep one family as one session. A period-only model route cannot qualify all critical operations. No final holdout runs during implementation. See MAC-K25-001 for timings and live requirements.

## K34 · Bind required review to the submitted action

Validate the independent deterministic reduction against the prepared warehouse source and rebuild the approved private template before reservation. Preserve single-writer BI issuance. Recheck the exact operation, grant and active source on the receiver's existing private authorization channel. This avoids copying an identity to Superset or holding a database transaction across a network request. Keep current-source requirements for new writes separate from historical verification. See MAC-K34-001.

## R09 · Schedule cited context from a durable branch reference

The earlier tests called compaction explicitly. Schedule it during normal worker idle time. PostgreSQL keeps one coalesced row per pending branch so a process restart loses no pending context and requires no separate message service. Independent review and retirement checks remain in the existing summary path. Preserve the accepted turn and use the authorized typed state if optional context is unavailable.

## K25 · Explicitly eligible year changes

The existing K04 journey supplies no live year-only proposals. Keep its controls intact. Add one positive inclusion validation family separate from the K23 development exclusion and the sealed holdout. Verify the exact bound bytes, underlying receipts, role, source set and state independently of surface answers. Compare an isolated simulation on the same snapshot. Require a real paired worker for the later service and quality comparison. See MAC-K25-002.

## K35 · Restore into empty services before activating consumers

Keep both the original state and the staged backup separate from a disposable receiver. Stream local PG17 logical archives and verify the complete cut before creating empty roles. Compare actual operation sets, source receipts, BI witnesses, private viewers and request replays. Recover the unknown layout by its original native marker. Keep the trial on one host so the private BI key stays in its original volume, opened by only one receiver. Revert API, worker and BI adapter by immutable image after checking exact schema compatibility. A release requiring different migrations needs its own restored data set.

## K35 · Pinned development media

Preserve the 0.3.0 ARM64 release independently of the local development tags. Use native manifests, a separately held receipt checksum, exact deployment inputs, closed Compose overrides, one read-only descriptor per verified archive and no build or pull at the receiver. Keep the d231e01 application and the 95a9c3b fallback against the identical migration inventory. The stage and receiver use existing images. Rehearse authorization withdrawal only on the restored QA instance after the timed interval. Keep Windows archives on their own host. Evidence of in-place installation on this Mac cannot close clean-site or live GPU gates.

## K36 and R14 · Local load before live qualification

Use disposable, isolated Chrome sessions with a QA-only set of synthetic principals. Keep the two warehouse sessions and the one-generation limit. After admission, match the browser independently to the control and warehouse receipts and to the local stage timings. Preserve incomplete and unsuccessful observations and their measured costs. The concurrent workload exposed overlapping branch reads and idle event-stream pressure. Serialize the two UI reads and coalesce empty wakes for up to 200 ms under contention. Check the current principal and every citation before each event. The source check still applies to any referenced, verified, current or cohort result. No changes to wire contracts, admission ceilings or public release gates.

GPU-K35-008 identified an unpinned helper behind the tests profile. Retain the old kit privately for evidence and verify the final test copies inside both exported and received containers on the next rebuild. Keep the browser pins independent.

## K09, K17 and K32 · Preserve the latest authorized context

MAC-K32-005 proposes an optional reverse keyset history read. Approval of the existing decisions and the current API ownership remain unchanged. A page at the latest accepted turn requires one bounded index walk instead of walking every earlier message. Avoid retaining a browser catalogue of turns or continuing a conversation from an older page presented as current. Keep the oldest-first behavior by default and deploy both local clients with the accepting server. Test the old method and the new opt-in method independently.

Inspect dashboard values within the existing private, ordered result. Keep row focus and filter state local to that view. No new saved BI filters, authorization grants or per-click SQL. Preserve explicit nulls and fixed membership.

GPU-K32-005 confirmed omitted order, explicit oldest and rollout sequence. The first history test demonstrated that a clock-only ceiling admits a pending earlier transaction midway through paging. Use migration 015 with the existing branch lock and an index read of the committed head. Preserve each original row, all role checks and the 1 MiB cap. Ship the API first. Use a separately rebuilt old reader with the identical ledger for rollback. Require an isolated rehearsal through the loopback proxy and a further browser run after the UI changes. No state, model or write protocol change.

Use one 25-message browser page. Reauthorize on every navigation and disable writing while inspecting older messages. Avoid treating an old cursor as covering a turn evicted after a new arrival. The previous reader remains usable after an explicit unsupported-parameter response only. Prefer one fresh branch query at the final legacy page over retaining a growing client-side history. Keep Windows tests against their reviewed OpenAPI snapshot.

GPU-R08-019 exposed a final authorization boundary after a response is written. Keep the delivery record separate from permission to consume that response. Recheck authority after the local observer exits and after a PostgreSQL generation receipt returns. Reconcile any earlier uncertain write and never convert a terminal delivery into a second attempt. Preserve the earlier rollback reader for CPU-only testing with remote inference disabled.

## K36 and R14 · Bind resource data to complete transactions

An old local load image gave a 400 while opening history. Override every QA service with the matching pilot image digest, disable pulls and builds, check the effective services and running image identities, then use the isolated synthetic installer. Browser waves now collect bounded relative host counters before, during and after submissions. Reject gaps and missing samples. Keep historical observations readable under their own profile and require explicit host coverage for new comparisons. Keep raw series and seals in the private evidence store.

## K09, K29 and K31 · Lost command replies

The API already reconciles duplicate keys. The browser must hold the matching action after losing a reply. Keep one immutable closure in the current conversation, require an explicit replay and validate the returned ticket before consuming it. Preserve the access, conflict and revision checks, reserve the last 20 seconds of the local 45-second window for acknowledgement and stop after the second attempt. A branch read clears unresolved admission. An unrelated successful result read cannot. Prove both backend and BI counts with a disposable private receiver.
