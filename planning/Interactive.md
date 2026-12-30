# Dynamic interactive analytics

Owner expansion on 2026-12-30. This is a separate development workstream. It does not change the approved 60-task baseline, the pilot percentage or any production gate. Only authorized synthetic workspaces are eligible. The first proof is an unseen question in Chrome, an authenticated Windows generation, a measured and validated proposal, a read-only PostgreSQL result and an independent numerical check.

| ID | Owner | State | Acceptance and evidence required |
|---|---|---|---|
| I01 Discovery | Mac data | In progress | Incremental PostgreSQL discovery and permission checks. A new authorized object becomes usable after startup. Exercise drift, withdrawal, search and bounded metadata scale. |
| I02 Semantics | Mac data | In progress | Versioned, approved metrics, units, permitted grain and relationships. Direct descriptive analyses are separate. Refuse incompatible units and invented definitions. |
| I03 Model | Windows AI and Mac integration | In progress | Dynamic identifiers, typed output, measured token limits, independent transport and retirement. First application result observed. Held series lacks independent final reconciliation. |
| I04 Query | Mac backend | In progress | Bind typed plans to authorized identities, validate SQL and cost, execute read-only, check fan-out, time and result bounds. Preserve safe conversation state. |
| I05 Evaluation | Joint QA | In progress | Three distinct synthetic domains, independent reference SQL, new schema after startup, failures, drift, revocation and latency evidence. |
| I06 Live application | Mac application and Windows OPS | In progress | Isolated stable browser, dedicated live access, status and history. Reject outages without a simulator. Only a verified dynamic browser path closes this gate. |
| I07 Dashboards | Mac application | In progress | Owner-only dashboards for eligible results, chart selection, edit, filtering, save, reopen and access withdrawal. |
| I08 Acceptance | Owner and joint QA | Pending | All ten owner checks, secure sign-in, observable live use and session retirement. Completion requires demonstrated evidence. |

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

Current security handoff is [MAC-HUMAN-011](../parallel/mac/handoffs/K36.md). Keep the existing conversation environment independent of verification and model sessions.

## Local integration record · 2026-12-30

- **I01 and I02.** A new synthetic project indexed seven relations, 33 visible columns, four certified metrics, one foreign key and two approved logical edges across three domains. The dedicated reader saw 12 movements. An extra restricted row and denied columns stayed hidden. A separately granted fieldwork table added seven metadata documents after startup. The existing 44 documents retained their change times. Revoke, rename and add-column checks used a rollback-only transaction. Old-scope history and cards became unavailable. pg_trgm is available. The installed server has no vector extension.
- **I04 and I05.** Fourteen typed QA plans ran through SQLGlot, cost checks and read-only PostgreSQL. One mixed-currency request was withheld. A fourth-domain sample count by basin matched independent SQL in three of three groups. These are targeted observations, not a model accuracy estimate. Broad scale, accuracy and ambiguity measurements remain open.
- **I06 and I07.** The signed-in managed Chrome exercise verified a new thread, filter, unsupported question, branch, grouped bar and table, parameter details, private save, edit and reopen. The local fixture produced all four plans. Missing identity returned 401. Viewer and out-of-scope requests returned 403. An analyst could browse the seven objects even with inference unavailable. A subsequent fresh session saw the eighth object and the earlier results were withheld. The human workspace stayed separate.
- **I03 and I08.** The first private Chrome run used the actual Windows 4B model. One correct answer out of seven planned positions. The first grouped SUM on a newly introduced schema matched all three reference rows. One follow-up clarified instead of changing the filter. One unconfirmed generation remains unknown. Four omitted. A fresh read-only Chrome login after retirement confirmed the private chart, table, SQL and held history. Both hosts retired. The failed run has no joint close. See MAC-HUMAN-011 and GPU-HUMAN-012. Keep personal testing inactive.

## I01 and I05 · Search and scale

The interactive warehouse stores approved document and lexeme keys in PostgreSQL under the same current-scope restriction. Statement triggers publish only changed keys. Lookup uses B-tree equality, bounded reranking with PostgreSQL text search and pg_trgm, with up to two hops over approved relationships. Withdrawal hides both documents and keys. An exploration suggestion can use a lower fuzzy threshold than analytical selection. The worker rebuilds the projection under current permissions before using a model response. No transaction rows are indexed.

The **metadata-only** R07 tree in checks/interactive_catalogue_scale.py ran inside a rollback-only check project, with one CPU and 512 MiB warehouse limit. The original expression search exceeded the two-second SQL limit. The new index completed 10,000 relations, 500,000 columns and 9,999 links in 33.11 s. Ten probes each matched the expected exact and lexical sources, field, two-hop path and projected column. Combined median 11.95 ms, maximum 28.57 ms. Maximum schema 2,786 bytes. Python peak 81,016 KiB. The signed-out search returned no sources. Rollback restored the initial document count. These figures exclude GPU generation, physical introspection at this scale and business-data processing.

A separate post-start synthetic view was discovered, its renamed column replaced the old search key and revocation removed the relation. Typed plans matched six independent reference queries and a seventh case declined an unavailable measure. The new isolated review will use its own cases.
