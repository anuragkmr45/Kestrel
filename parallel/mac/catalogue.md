# PostgreSQL catalogue and scale checks

This is a synthetic pilot. The catalogue holds metadata, descriptions and relationships. Fact rows stay in the warehouse. The PostgreSQL worker uses the current principal to fetch up to 12 candidates. It can search canonical names, active exact aliases or indexed text. A search hit is a candidate for evidence review. No SQL is constructed from its description.

```mermaid
flowchart LR
    A[Reviewed sales metadata] --> P[Publisher transaction]
    B[Independent R07 generator] --> P
    P --> N[Build release and indexes]
    N --> S[Retire old and activate new atomically]
    U[Current principal] --> C[Check authority and scope]
    C --> Q[Search active release]
    S --> Q
    Q --> R[Scoped references]
    R --> V[Recheck release, alias and item on reuse]
    V -->|Visible| E[Bounded evidence]
    V -->|Changed| D[Discard and resolve again]
    W[Warehouse facts] --> F[Approved SQL and bounded result pages]
```

## Reproduce

Run from the Mac project root with the pinned Python environment and local PG17 tools.

```sh
.venv/bin/python -B -m checks.scale_domains
.venv/bin/python -B -m checks.catalogue
```

The first command runs isolated child processes with a 192 MiB client RSS ceiling. It separately varies fact count and metadata inventory, with 256-row reads and the contract's 1 MiB response envelope. A forced sort checks the spill counter. The byte tokenizer is a stub. It measures only the schema fragment. K22, model tokenization and concurrency gates are separate.

The second command initializes a new socket-only cluster, applies the checked migrations and executes role and withdrawal tests. It publishes the synthetic sales domain and the independent R07 metadata tree with 10,000 relations, 50 fields per relation and parent floor(id/2). No inference endpoint is required. Source refreshes run through the isolated publisher under k_catalogue, a role without login. A failed transaction leaves the previous release active. Never point this harness at a persistent database.

## Access and rollback

The worker can read only the active release, matching access keys, live items and permitted link endpoints. Keep cached references server-side. Always resolve through a fresh transaction before reuse. Do not cache labels or answers as authority. The alias and target are separate. Removing one alias leaves an approved canonical name usable. Retiring the release invalidates the old references. Treat any result as a point-in-time grant. Revalidate again at dispatch.

Rollback by discarding the isolated cluster and rebuilding from the previous matching source and manifest. An earlier synthetic release must never be promoted over a newer revocation. Production publication, retention, concurrent ingestion, full-text quality and Oracle parity remain separate gates.

## CPU operation binding and historical reads

For the synthetic pilot, control migration 012 and the sales v2 seed extend the original search index. Each scope has its own metric, dataset, product and business-day references. The regional analyst keeps a separate set of logical keys. The proposal adapter's reviewed India path and the R11 frozen input remain unchanged. Both readers must still obtain current warehouse permission. A catalogue hit conveys no warehouse grant.

The exact path for the fixed D02 planner is one indexed selection against the active sales domain. Validation requires the two columns under the same dataset, the metric requirement edge, both membership edges, all four approved revisions and the complete D02 definition. That definition includes the country grain, INR, Gregorian business dates in Asia/Kolkata and the late-refund rule. The worker records only its catalogue ID and evidence revision in the durable cursor. A new dispatch or completion must still see the identical active version. Each write reservation has a short shared publisher lock. External calls run after the transaction closes.

A separate, narrowly scoped Boolean function lets the API reauthorize a prior answer without catalogue table access. It reads only the requesting principal's effective scope and exact required metadata. A retired version may attest an already verified answer but never authorize new work. An explicit item, role or release withdrawal blocks the affected answer and dependent saved-group reads, forks and dashboards. Pre-binding synthetic history without a saved version requires a complete current definition. Do not infer which old release it used.

An unmodified sales v1 seed upgrades once under the publisher lock. Unrecognized revisions, modified definitions, missing or changed links, revoked items and revoked aliases are never silently republished. If no suitable definition is active, stop the query path and review the publication. Do not copy a matching seed over a withdrawal. Preserve receipts and the original versions for reconciliation. A database rollback requires an isolated matching backup.
