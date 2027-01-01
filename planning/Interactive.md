# Dynamic interactive analytics

Owner expansion on 2026-12-30. This is a separate development workstream. It does not change the approved 60-task baseline, the pilot percentage or any production gate. Only authorized synthetic workspaces are eligible. The first proof is an unseen question in Chrome, an authenticated Windows generation, a measured and validated proposal, a read-only PostgreSQL result and an independent numerical check.

| ID | Owner | State | Acceptance and evidence required |
|---|---|---|---|
| I01 Discovery | Mac data | In progress | Incremental PostgreSQL discovery and permission checks. A new authorized object becomes usable after startup. Exercise drift, withdrawal, search and bounded metadata scale. |
| I02 Semantics | Mac data | In progress | Versioned, approved metrics, units, permitted grain and relationships. Direct descriptive analyses are separate. Refuse incompatible units and invented definitions. |
| I03 Model | Windows AI and Mac integration | In progress | Dynamic identifiers, typed output, measured token limits, independent transport and retirement. Both machines verified the second series and retirement. The earlier held series remains unknown. |
| I04 Query | Mac backend | In progress | Bind typed plans to authorized identities, validate SQL and cost, execute read-only, check fan-out, time and result bounds. Preserve safe conversation state. |
| I05 Evaluation | Joint QA | In progress | Three distinct synthetic domains, independent reference SQL, new schema after startup, failures, drift, revocation and latency evidence. |
| I06 Live application | Mac application and Windows OPS | In progress | Isolated stable browser, dedicated live access, status and history. Reject outages without a simulator. Only a verified dynamic browser path closes this gate. |
| I07 Dashboards | Mac application | In progress | Owner-only dashboards for eligible results, chart selection, edit, filtering, save, reopen and access withdrawal. |
| I08 Acceptance | Owner and joint QA | Pending | All ten owner checks, secure sign-in, observable live use and session retirement. Completion requires demonstrated evidence. |

## Where to find the current work

Read the [engineering register](Interactive-Engineering.csv) by stable E ID. It links 18 recommendations to eight gates, with owners, machine, dependencies, priority, current behavior, remaining work, positive and negative controls, acceptance criteria, evidence and rollback. The Mac working workbook includes matching **Interactive**, **Engineering**, **Interactive review** and **Issue review** tabs. The first five tabs and 60 historical tasks retain their original structure. The pilot count and the interactive assessment have separate denominators.

| Question | Source |
|---|---|
| How does the product decide whether to query? | [Walk a real result through the repository](../docs/read-interactive.md) and [request flow](../diagrams/Interactive.svg) |
| Who owns the next check? | [Extension graph](../diagrams/InteractiveDependencies.svg) and [engineering register](Interactive-Engineering.csv) |
| Which inputs can cross a machine boundary? | [Application and model contract](../docs/deployment/interactive-contract.md) and [resident sequence](../diagrams/Service.svg) |
| How are failures recorded and scored? | [Issue register](../docs/operations/interactive-issues.csv) and [evaluation guide](../docs/operations/interactive-evaluation.md) |
| Which design choices need evidence? | [Research and decisions](../docs/interactive-research.md) |

A dependency names the capability a check exercises. Closing E17, for example, verifies the independent SQL suite on the listed operations. It does not certify every question under E04. The graph omits redundant arrows when a path already connects the same prerequisites. Every node lists its direct inputs. Blue means Mac, green means both hosts. I08 separately requires all seven preceding gates and owner review. The working states are Verified, Partially implemented, In progress, Pending, Blocked and Deferred.

## Boundary audit

| Class | Existing boundary | Action |
|---|---|---|
| A · Generalize | The core UI assumes sales, AnalysisView and SalesPlan bind the metric and years, deterministic.request recognizes a narrow vocabulary, sales_evidence and the existing compiler require one projection, the v1 live proposal and endpoint bind a single business vocabulary. | Resolve typed references against scoped PostgreSQL metadata. Keep business names, dates, entities, currency, relationships, chart eligibility and metric expressions in data. |
| B · Preserve fixtures | T1–T7, K21, K23–K26, K32, the paired receipt operator, synthetic SQL ledger, explicit benchmark years and prior dashboard registration. | Keep their endpoints, input pins, expected results and evidence unchanged. No measured outcome from these paths qualifies I08. |
| C · Retain controls | Private identities, tenant and owner checks, role and column permissions, scope versions, mTLS, authenticated admission, semantic and SQL validation, cancellation, replay fencing, evidence retention. | Check before use and on readback. Uncertain generations stay held. Model input and retrieved metadata confer no authority. |
| D · Enforce bounds | One 4B sequence, 6,144 input and 2,048 output reserve, SQL and gateway deadlines, bounded context, page size, two warehouse sessions and machine reserve. | Reject over-budget input, cost and fan-out. Measure scale and report shortfalls without extending access or competing with human use. |

## Architecture

```mermaid
flowchart LR
    B[Private Chrome] --> G[Loopback gateway]
    G --> A[Authenticated API]
    A --> C[(PostgreSQL control and history)]
    C --> W[Scoped worker]
    W --> M[(Authorized catalogue and metrics)]
    M --> P[Bounded context]
    P --> T[Private mTLS operator]
    T --> Q[Windows 4B planner]
    Q --> T
    T --> V[Typed validation and SQLGlot]
    V --> D[(Read-only PostgreSQL)]
    D --> R[Checked results and private charts]
    R --> C
```

The first multi-domain security handoff was [MAC-HUMAN-014](../parallel/mac/handoffs/K36.md). Keep the existing conversation environment independent of verification and model sessions.

## Local integration record · 2026-12-30

- **I01 and I02.** A new synthetic project indexed seven relations, 33 visible columns, four certified metrics, one foreign key and two approved logical edges across three domains. The dedicated reader saw 12 movements. An extra restricted row and denied columns stayed hidden. A separately granted fieldwork table added seven metadata documents after startup. The existing 44 documents retained their change times. Revoke, rename and add-column checks used a rollback-only transaction. Old-scope history and cards became unavailable. pg_trgm is available. The installed server has no vector extension.
- **I04 and I05.** Fourteen typed QA plans ran through SQLGlot, cost checks and read-only PostgreSQL. One mixed-currency request was withheld. A fourth-domain sample count by basin matched independent SQL in three of three groups. These are targeted observations, not a model accuracy estimate. Broad scale, accuracy and ambiguity measurements remain open.
- **I06 and I07.** The signed-in managed Chrome exercise verified a new thread, filter, unsupported question, branch, grouped bar and table, parameter details, private save, edit and reopen. The local fixture produced all four plans. Missing identity returned 401. Viewer and out-of-scope requests returned 403. An analyst could browse the seven objects even with inference unavailable. A subsequent fresh session saw the eighth object and the earlier results were withheld. The human workspace stayed separate.
- **I03 and I08.** The first private Chrome run used the actual Windows 4B model. One correct answer out of seven planned positions. The first grouped SUM on a newly introduced schema matched all three reference rows. One follow-up clarified instead of changing the filter. One unconfirmed generation remains unknown. Four omitted. A fresh read-only Chrome login after first retirement confirmed the private chart, table, SQL and held history. Both hosts retired. The failed run has no joint close. See MAC-HUMAN-011 and GPU-HUMAN-012. Keep personal testing inactive.

## I01 and I05 · Search and scale

The interactive warehouse stores approved document and lexeme keys in PostgreSQL under the same current-scope restriction. Statement triggers publish only changed keys. Lookup uses B-tree equality, bounded reranking with PostgreSQL text search and pg_trgm, with up to two hops over approved relationships. Withdrawal hides both documents and keys. An exploration suggestion can use a lower fuzzy threshold than analytical selection. The worker rebuilds the projection under current permissions before using a model response. No transaction rows are indexed.

The **metadata-only** R07 tree in checks/interactive_catalogue_scale.py ran inside a rollback-only check project, with one CPU and 512 MiB warehouse limit. The original expression search exceeded the two-second SQL limit. The new index completed 10,000 relations, 500,000 columns and 9,999 links in 33.11 s. Ten probes each matched the expected exact and lexical sources, field, two-hop path and projected column. Combined median 11.95 ms, maximum 28.57 ms. Maximum schema 2,786 bytes. Python peak 81,016 KiB. The signed-out search returned no sources. Rollback restored the initial document count. These figures exclude GPU generation, physical introspection at this scale and business-data processing.

A separate post-start synthetic view was discovered, its renamed column replaced the old search key and revocation removed the relation. Typed plans matched six independent reference queries and a seventh case declined an unavailable measure. The second live review used a separate casebook.

## I03, I05, I06 and I07 · Second dynamic Chrome proof

2026-12-30 UTC. Mac application e103d4b and GPU planner bd78aaa. The dedicated four-domain project used a post-start schema and separate PostgreSQL control and warehouse stores. A new signed-in Chrome session used the seven fresh questions through the ordinary browser interface under MAC-HUMAN-013 and GPU-HUMAN-015. The operator supplied the reference answers only to the external browser verifier. No model, application or prompt received a case index or answer key.

| Position | Browser request class | Result |
|---|---|---|
| 1 | Grouped average in the post-start schema | Three rows, exact source, table, chart and owner-only dashboard matched. |
| 2 | Preserve the calculation and narrow to one group | One matching row. Follow-up retained context and added a bound filter. |
| 3 | Time-bounded sum in a different domain | Both reference rows and exclusive end matched. |
| 4 | Minimum with one currency | Failed expectation. The model grouped with zero predicates. Mac withheld SQL and requested clarification. |
| 5 | Unavailable measure | Correct model clarification. No numerical or SQL result. |
| 6 | Certified aggregate over an approved relationship | Joined two sources and matched all three rows. |
| 7 | Change a filter on the joined result | The approved relationship, definition and filter produced one matching row. |

Five out of six numeric requests returned the expected data. Five of five executed queries matched the reference SQL, ten of ten displayed rows. Both context changes and the unavailable-measure check passed. Six expected outcomes out of seven. Seven browser receipts matched the ordered service exchange. No retries or omissions. Model time was 3,027 to 5,035 ms with median 4,286 ms. Admission to terminal record took 3,321 to 5,348 ms, median 4,595 ms. Seven inputs consumed 9,247 tokens and seven completions consumed 663. This small development sample gives no general accuracy guarantee.

GPU-HUMAN-016 at Windows 656c7f3 confirms all seven exchanges, the runtime, gateway, GPU idle state and independent removal of the temporary permission, credentials and listener. Median engine time was 4,191 ms, median first token 387 ms and peak device memory 17,113 MiB. After retirement, a fresh authenticated Chrome context reopened the dashboard and the joined chart, viewed three rows and the filtered result, and verified that the changed value used a parameter. Preserve MAC-HUMAN-014, both immutable evidence stores and the previous unknown. The personal interval remains separate and inactive.

## I01, I02 and I07 · Publisher and visualization checks

A disposable publisher transaction verified that a column labeled masked was withheld, a metric with an undeclared condition was hidden, and withdrawing the currency field removed the associated amount. Rename, revocation and no-change publication checks passed. Only synthetic projections can be authorized in this development release. Use the existing migration container with checks/interactive_registry.py on standard input for this rollback-only check.

The query compiler now records aggregation and currency grouping metadata for chart selection. Mixed currencies cannot share a chart axis. Stacks require additive series and a complete grouped result. Paired comparison bars use a common zero and separate marks. Grounded summaries use exact decimal extrema and report missing values and ties. Nine contract tests and the isolated signed-in browser test passed, including comparative bar positioning, filter, branching, dashboard edit and reopen. The latter uses controlled proposals. The live proof above ran on the earlier frozen revision. Roll back by retaining the earlier immutable deployment and its independent databases. No model or inference policy changed.

## I06 and I08 · Separate personal interval

MAC-HUMAN-018 records the personal interval on the pinned application. The input window closed with zero admissions and zero model exchanges. The empty delivery failed the positive completion condition. It provides no human accuracy sample. The Mac operator retired its temporary access. The earlier seven-turn review and the earlier held operation retain their separate outcomes. No extension, retry or replacement deployment is authorized by this report.

## E03, E04, E05 and E15 · Independent intent checks

Windows confirmed the unchanged v3 vocabulary in GPU-ENTERPRISE-001. The Mac checks recognized aliases, scoped values, requested operators and polarity, group obligations, null targets, count grain, conjunctions and inherited filters before compilation. A small approved vocabulary can map a business label or synonym to one private bound value. Missing text and approved placeholders require an explicit mapping. Unknowns remain outside ordinary SQL exclusions. No transactional value scans. Unrecognized wording may still need clarification.

On Apple Silicon, the six obligation tests used a separate synthetic claims schema. They covered four currency and grouping forms, multiple exclusions, ambiguous names, near matches, incorrect fields and operators, impossible integer ranges, empty strings, nullable durations and three supported language variants. All passed with the existing nine interactive contract tests. A separate controlled Chrome and PostgreSQL journey preserved filtering and branching. Run the two unittest modules tests.contract.test_obligations and tests.contract.test_interactive. The affected modules are in apps/interactive. Keep the prior immutable build for rollback. This validates the Mac boundary only. The earlier live miss remains recorded. Independent broader language, database and model evaluations remain open.

## I03, I06, E09 and E10 · Resident service candidate

The owner requested one separate six-hour service after the empty personal interval. MAC-RESIDENT-002 and GPU-CONTINUOUS-002 define the private control contract. Compare Windows b3c6639. The two startup browser turns, credential swap and reopened history must succeed before the joint UTC commit. No pilot evidence is reused as an interactive pass. The application remains pinned independently of the checkout. The existing operator pipe can renew a verified analyst login while the service is active. The worker drains before a credential swap. A lost heartbeat, old credential, replay or unresolved dispatch cannot authorize work. The SQL owner alone installs the separate additive service table. No new public listener or API token issuer.

On Apple Silicon and isolated PostgreSQL 17 the extension installed once in two calls. The API role had no update access and the worker could not change the end time. In local QA, checks.continuous_browser.exercise verified eleven controlled proposals with database results in Chrome, private application renewal, retained draft, no browser storage, closing and reopening, all eleven matched correlations and manual withdrawal. The earlier four-position regression also passed after refreshing a stale cached QA HTML page. Nineteen targeted unit tests passed across tests.contract.test_continuous, tests.contract.test_interactive and tests.contract.test_obligations, including two independent clocks, overlong duration, bad digest and no replay. No GPU or six-hour uptime credit from these checks.

Promotion requires an idle personal project, the new approved application snapshot and healthy stores. The release helper preserves database containers and volumes, checks the installed release and restores the previous application on a failed switch. After activation, withdraw the operator before a maintenance change. Keep partial receipts, never repeat an uncertain attempt, and preserve the prior application snapshot. Actual browser and authenticated Windows evidence remains pending.

## E06, E09, E10 · First resident verification held

MAC-RESIDENT-005 and GPU-CONTINUOUS-005 agree. The first grouped maximum matched three independent reference rows in Chrome. After a successful leaf and bearer rotation the second proposal requested a predicate and marked the question as independent. The application could not ground its measure and clarified before SQL. One of two answers correct, two settled exchanges, 2,624 prompt and 190 generated tokens. Mac response times 5,542 and 4,111 ms. Windows reported the same worker, a 16,997 MiB whole-device peak, no gaps in 376 samples and complete independent retirement. No personal admissions, service start, unknown request or automatic resubmission. Preserve both original observations.

The Mac now checks whether an explicit predicate edit is fully grounded in the last accepted checkpoint even when the proposal restates the full plan. An unrequested change of measure, grouping, relationship, ranking or period must clarify. Every predicate still goes through the independent field, polarity and value checks. A new business question receives no implicit carry-over from this rule. The application and the proof workspace have separate immutable release selectors. Revert to the previous verified selection only during an idle maintenance window.

Apple Silicon with PostgreSQL 17. The obligation and interactive contract suites passed 17 cases including independent domains, conflicting changes and language variants. The isolated checks.continuous_browser.exercise initially asserted an unpaged history. The check now opens the earlier page before and after browser close. All 13 controlled responses reconciled, including a correct filtered SQL result after an omitted continuation flag and safe refusal of a changed measure. No automatic retry. A new live proof under fresh authority is pending.

## Acceptance record for the extension

### Discovery, scope and query tests

On synthetic PostgreSQL, lexical retrieval found 44 of 48 required relation occurrences in the first five candidates across 28 questions. Bounded expansion covered 48 of 48. These are separate measurements. No vector baseline has run. The full metric directory and exact lookups are independent of the five-measure default model budget. E02 passed with later pages and withdrawal. E11 and E12 keep reviewed explanation, provenance and permissions separate from executable business definitions. E14 records a private response-level report and a reversible reviewed annotation. The release includes independent denial cases for stale or inaccessible sources.

E17 matched 120 PostgreSQL comparisons on the Mac, including 30 signed-change rankings across five rollback populations. All 21 deliberately wrong alternatives differed on at least one population. The independent Windows rational oracle and the Mac's 14 linked-state checks and five holds are separate. See MAC-E17-001, GPU-E17-002 and GPU-E09-001. E04, E05, E06 and E15 still require live cross-language and multi-turn evidence. An unsupported ordinal or unclear period must clarify.

### Closed personal interval and previous automated assessment

Both hosts confirmed the guarded interval opened on 2026-12-30 at 12:23:33 UTC after two fresh browser answers. The per-basin minimum returned three correct rows. Keeping only Reed returned 14 and changed the validated predicate. A forced credential rotation and browser reopen preserved the result. The four personal operations produced one result, two clarifications and one measured rejection. No personal accuracy score was assigned.

The next 50 positions on that route were automated. All 25 numerical results matched independent PostgreSQL answers. The other 25 were clarifications, including one expected mixed-currency hold. Only 10 of 15 follow-ups with usable prior context were correct. Another eight follow-ups lacked a usable first answer. Preserve all 50 positions and keep them out of human acceptance.

The owner requested early closure for one separately authorized QA release. The Mac closed admission at 13:34:18 UTC. Windows completed removal at 13:34:35 UTC. Independent journals reconciled 56 ordered dispatches across eight epochs, including two proofs and one metered rejection. Post-proof totals were 72,687 input and 5,422 generated tokens. No gap in this interval. The earlier interrupted conversation remains isolated and read-only. See MAC-RELIABILITY-008, GPU-RELIABILITY-007 and MAC-RELIABILITY-009.


### Unused QA preparation

The first Windows permission prompt closed before elevation. No rule, grant, model call or panel reservation resulted. Both workspaces stayed offline. Windows retired its unused worker and retained the disabled store. The attended preparation requires a distinct identity, a verified empty prior attempt, effective bounded permission and fresh peer confirmation. See GPU-RELIABILITY-009A through 009D, QA-RELIABILITY-008 and MAC-RELIABILITY-009A.

### Chart selection across private saves

At 124dd7e the isolated Chrome check selected maximum units per SKU but reopened a chart of total units. The same grouped PostgreSQL result reopened with maximum selected after 466e6e4. The correction also passed incompatible chart, duplicate, withdrawal and revision checks under transaction rollback. The 15 older cards kept their default series. The original secondary choice cannot be inferred from those cards. This is local contract evidence and leaves the deployed QA release unchanged.

### QA-only commitment and browser controls

The attended Windows private permission passed effective readback. One restricted enrollment restored the prior Git key set on consumption. At 14:01:23 UTC on 30 December 2026, both operators committed the QA-only interval ending at 20:01:23 UTC. The application attached three seconds later. Chrome matched PostgreSQL for maximum samples by basin, with Aspen 20, Meridian 9 and Reed 25. After credential rotation the follow-up kept only Aspen and returned 20. The two answers used 2,247 input and 180 output tokens, with 5,213 ms and 4,006 ms measured by the application. Reopening Chrome confirmed history. Both proof receipts matched the same Windows resident. The 70 reserved questions have a separate denominator. No personal use or time extension. See MAC-RELIABILITY-010 and 011, and GPU-RELIABILITY-010 and 011.

### Reviewed replacement and measured baseline

At commit `c53fcae` the Mac selected the 44 application files reviewed at `1000075` and the Windows sampler from `296a49b`. The distinct Windows scope at `b8b1277` requires the previous retirement. The [application contract](../docs/deployment/interactive-contract.md) covers withheld calculations, explicit undo and restored aliases. The [evaluation record](../docs/operations/interactive-evaluation.md) keeps scored answers separate from delivery. Preserve the earlier isolated unknown.

For the first full panel, 36 of 70 positions produced exact numerical answers and one additional negative was correctly refused. The original 50 yielded 30 exact answers, up from 25. The then-unseen group produced six exact answers out of 20. All four overlapping quality gates failed. Three wrong results retained earlier context, and one included an extra count. The 70 requests and both separate commissioning positions matched their transport records. The owners closed the first service early on 30 December 2026. Each earlier request remained byte-equivalent under a comparison of the existing fields, including 129 in the workspace and eight in the proof store.

The corrective release blocks automatic inheritance across unresolved changes, verifies explicit aggregates and missing-value subjects, validates displayed names and records scoped decision codes. The control checks include 27 independent count comparisons, 63 wrong-target holds and 13 isolated browser positions through rejection, credential rotation and reopening. The QA application is separate from the frozen qualifications. No operator can reuse a previous activation. The owner deferred K35. The original pilot status remains unchanged.

### Second live assessment and corrected candidates

On 30 December 2026 the second QA-only service committed at 14:58:11 UTC with a hard end of 20:58:11 UTC. Two new browser controls used 2,247 input and 178 output tokens. The filtered follow-up and reopen check succeeded after credential rotation. The 70 separate assessment questions ran through 32 new conversations. Both hosts reconciled 72 terminal exchanges and kept the earlier unknown separate.

The repeat returned **41 exact answers of 70**, two wrong results, 25 unnecessary clarifications, one refusal with an incorrect explanation and one accounted rejection. The original 50 improved from 30 to 38 exact. The additional 20 fell from six to three on repeat. No positions were omitted. All four quality gates remain unmet. See the [comparison and timing boundaries](../docs/operations/interactive-evaluation.md#second-assessment-of-the-same-70-questions) and [IS-052 through IS-060](../docs/operations/interactive-issues.csv).

The application candidate through `d9c8f50` addresses saved-result reuse, unit diagnostics, linked grouping, compound edits, shared arithmetic and threshold direction. Joint review matched Windows `f8ea359` and the isolated Mac checks in MAC-RELIABILITY-033. Candidate tests are separate from live outcomes. A further service would require its own explicit decision, new Windows permission, previous retirement and an independent operating interval. Neither QA nor a repository handoff grants personal use.