# Dynamic interactive analytics

Owner expansion on 2026-12-30. This is a separate development workstream. It does not change the approved 60-task baseline, the pilot percentage or any production gate. Only authorized synthetic workspaces are eligible. The first proof is an unseen question in Chrome, an authenticated Windows generation, a measured and validated proposal, a read-only PostgreSQL result and an independent numerical check.

| ID | Owner | State | Acceptance and evidence required |
|---|---|---|---|
| I01 Discovery | Mac data | In progress | Incremental PostgreSQL discovery and permission checks. A new authorized object becomes usable after startup. Exercise drift, withdrawal, search and bounded metadata scale. |
| I02 Semantics | Mac data | In progress | Versioned, approved metrics, units, permitted grain and relationships. Direct descriptive analyses are separate. Refuse incompatible units and invented definitions. |
| I03 Model | Windows AI and Mac integration | In progress | Dynamic identifiers, typed output, measured token limits, independent transport and retirement. GPU-HUMAN-005 verified only the earlier single-domain grammar. |
| I04 Query | Mac backend | In progress | Bind typed plans to authorized identities, validate SQL and cost, execute read-only, check fan-out, time and result bounds. Preserve safe conversation state. |
| I05 Evaluation | Joint QA | Pending | Three distinct synthetic domains, independent reference SQL, new schema after startup, failures, drift, revocation and latency evidence. |
| I06 Live application | Mac application and Windows OPS | In progress | Isolated stable browser, dedicated live access, status and history. Reject outages without a simulator. Only a verified dynamic browser path closes this gate. |
| I07 Dashboards | Mac application | Pending | Owner-only dashboards for eligible results, chart selection, edit, filtering, save, reopen and access withdrawal. |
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

Current security handoff is [MAC-HUMAN-006](../parallel/mac/handoffs/K36.md). Keep the existing conversation environment independent of verification and model sessions.
