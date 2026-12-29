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
