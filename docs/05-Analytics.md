# Retrieval, memory and PostgreSQL analytics

The reference domain is a versioned sales mart. Sales is synthetic, and the figures in the exercises are test oracles. Finance must sign the actual measure, currency conversion, fiscal calendar and refund attribution before connecting real records.

## Model the business contract

| Attribute | Pilot value | Required check |
|---|---|---|
| Identity | sales / net_revenue / revision 5 | Immutable meaning per revision, an owner and an effective period |
| Grain | One certified record per country, product, reporting day and source snapshot | Duplicate keys fail ingestion. Disallow product drill-down for order-only refunds without an approved allocation rule. |
| Calculation | Net equals invoice amount less discounts and eligible refunds. Count each source line once. | Sum components once at their compatible grain. Reject unsupported dimensions and mixed currency. |
| Time | Local reporting dates, calendar year, explicit timezone, inclusive start and exclusive end | Apply timezone before extracting the business date. Align prior-year months. Have the steward define leap-day behavior for daily comparisons. |
| Population | Current permitted market intersected with user filters | Resolve approved codes first. Explicit exclusions survive every repair, compaction and model switch. |
| Rank | Full-period net value descending, product ID ascending under stable collation | One row per product before ranking. Return at most N without silently including ties. |
| Comparison | Fixed membership, preserve original member order | Keep a row for each still-permitted member, including missing facts. A missing observation is distinct from zero. |
| Unit | INR in fixtures, decimal throughout | Bind and aggregate exact numeric values. Round only at the presentation boundary. Use strings for decimals in the result API. |

The production adapter requires a certified relation with `snapshot_id, country, business_day, product_id, net_amount, currency` and a documented uniqueness key. This is an interface contract for a site-specific view. SQL in `examples/sales.sql` implements the test using temporary annual and monthly fixtures, with no live sales schema dependency.

## Build, publish and invalidate the catalogue

1. A scheduled job reads approved object metadata, metric definitions, lineage and reviewed examples. Each catalogue item has a stable logical name and an ID in one release. Normalize identifiers and business synonyms separately. Remove sensitive literal values from example SQL.
2. Materialize a new building release in one domain. Store required columns, data types, partition key, business grain, null behavior, owner, revision and permitted joins. Each approved join declares keys, direction, cardinality and an invariant query for duplicate detection. Keep observed lineage distinct from approved joins.
3. Reject cycles in required dependency edges, missing references, unknown functions and incompatible grain. Attempt fixtures for duplicate facts, partial refunds, missing days and ambiguous synonyms. Verify access under two roles.
4. Promote under a domain-level lock, retiring the previous active release in the same transaction. A new turn pins its catalogue. If authorization or a required definition is revoked, invalidate its use immediately even in a pinned turn. Resolve any replacement with explicit semantics before continuing.
5. Maintain a dependency map for cache and dashboard invalidation. On a breaking definition revision, freeze dependent drafts and request revalidation. Rebuild dense projections off the serving path and promote encoder and index together. An older index cannot reintroduce a withdrawn item.

## Retrieval decision table

| Missing information | Retrieval method | Exit |
|---|---|---|
| Exact table or visible fields | Exact ID or qualified-name lookup | Return typed visible metadata without generation. |
| Previously selected cohort | Direct result lookup with ownership, scope and expiry | Bind the stored group. A missing snapshot requires a new user decision. |
| A known measure and authorized filter edit | Read current state and registry | Validate the change and compile. |
| An unfamiliar term | Lexical search, optional typo search and embeddings over authorized descriptions | Prefer certified matching metrics. Ask if business meaning conflicts. |
| Which relationship connects two dimensions | Approved edge traversal inside the permitted domain | Reject paths with incompatible cardinality or absent bridge keys. |
| A document definition | Versioned passages plus effective dates | Cite source and revision. Conflicting passages yield to the metric registry. |
| Multiple domains | Require an approved cross-domain contract and join grain | P1 after F10. Until then narrow the request to a supported domain. |

**Search algorithm.** Start with 20 eligible hits per channel and object type. Merge by stable ID using the sum of `1/(60+rank)` with ranks starting at one. Pin approved exact IDs. Rerank at most 30 distinct candidates per type. Keep provenance for each choice. Resolve required join and partition fields before pruning. A single targeted corrective lookup may request missing keys. A remaining ambiguity leads to a focused clarification.

**Index choice.** Initial migration uses PostgreSQL text search. A reviewed extension migration can add pg_trgm and pgvector in phase 3. Establish a scoped exact-vector baseline before indexing. Compare recall after tenant and domain filters. Consider iterative scans or partitioned indexes if filters underfill results. Mirabase remains a document pilot. Compare the same documents and questions against the simpler stack before duplicating storage. [pgvector filtering](https://github.com/pgvector/pgvector#filtering) and [Mirabase context compiler](https://github.com/mirabase/mirabase/blob/v0.12.0/docs/architecture.md).

## Update analytical state without losing intent

Incoming text first maps to an action against the branch head. Construct a proposed delta using the per-turn evidence aliases in `contracts/agent.schema.json`. The reducer resolves every alias back to its type, version and source. It rejects unknown IDs, a second operation on one field, removals without an explicit request, unsupported time ranges and any scope expansion. An empty list of changes carries forward existing filters.

- **Set** replaces only an identified field. An eq filter has exactly one value. An explicit remove applies only to removable user filters. Exclusions require an explicit reversal.
- **Rank** requires a positive bounded top_n and no source handle. **Fixed** requires an authorized source, a null top_n and valid membership. **Inherit** carries membership unchanged. **All permitted** resets a user ranking only when explicitly requested.
- A display edit cannot change the metric, audience or cohort. An explicitly new topic uses a new branch. A topic restoration forks from the chosen successful turn. The new branch starts at version zero even when it inherits a populated state.
- Re-evaluate scope at every read. If the original cohort now contains a hidden member, withhold the affected fixed-cohort result. Offer a new scoped computation without disclosing which member changed. Avoid silently removing a product and presenting the total as the original group.

### Compression algorithm

Use the development budget in `contracts/workflow.json`. Tokenize the full message with its chat template. Preserve protected fields and explicit corrections, then select recent relevant turns, summary facts with source turn IDs, catalogue evidence and approved examples. Compress old prose after eight new accepted turns or at 80% of the input cap, whichever occurs first. Record the branch, last included turn, summary schema, fact sources and unresolved references.

Remove duplicate examples, replace rows with result IDs and trim optional narrative before shortening evidence. Compare the protected state before and after each compression. If it differs, discard the summary, regenerate once using exact fields and fall back to the structured state. If essential data still exceeds the budget, ask the user to narrow the analysis. Count again on the fallback tokenizer. Never promote a summary into policy or a certified definition.

## Compile and inspect SQL

Use one template per supported query shape. A compiler maps identifiers through a server-owned dictionary. All values use typed parameters. SQLGlot checks the resulting PostgreSQL syntax tree, relation set, functions, projection and bounded structure. The compiler only emits a single approved read. Reject user SQL, arbitrary expressions, mutation CTEs and dialect fallbacks. Identity and current permissions are applied by the warehouse adapter.

An example ranking template follows. The C collation fixes the tie break for the fixture. The live adapter must map the domain and columns from its approved release.

```sql
SELECT product_id, SUM(net_amount) AS amount
FROM certified.daily_sales
WHERE snapshot_id = $1::uuid AND country = $2::text
  AND business_day >= $3::date AND business_day < $4::date
  AND currency = $5::text
GROUP BY product_id
ORDER BY amount DESC NULLS LAST, product_id COLLATE "C"
LIMIT $6::integer;
```

For the fixed comparison, obtain an authorized relation containing the ordered cohort. It can come from a managed snapshot service or a server-bound, small list materialized by the adapter. The model sees only a reference. Keep target-period predicates inside the aggregate or join to preserve absent members.

```sql
-- Certified net_revenue@5. One ordered group of up to 100 unique products.
SELECT c.product_id, SUM(s.net_amount) AS net_revenue
FROM certified.authorized_members AS c
LEFT JOIN certified.daily_sales AS s
  ON s.product_id = c.product_id
 AND s.snapshot_id = %(snapshot_id)s::uuid
 AND s.country = %(country)s::text
 AND s.business_day >= %(start)s::date
 AND s.business_day < %(end_exclusive)s::date
 AND s.currency = %(currency)s::text
WHERE c.cohort_id = %(cohort_id)s::uuid
GROUP BY c.member_rank, c.product_id
ORDER BY c.member_rank
```

**Snapshot contract.** A durable source version or materialized cohort survives the database transaction. A transaction snapshot alone cannot support a later chat. Use a separate narrowly scoped materializer for derived membership. The LLM query role is read-only. When the source has no durable version, store governed output records with expiry or mark the answer unreproducible. Require a fresh decision on expiry.

**Budget contract.** Preflight with `EXPLAIN (FORMAT JSON)` using the same role and parameters. Inspect large fact scans, join fan-out, sort size and partition elimination. Estimate thresholds from the approved workload. Planner costs are relative. For a first test use a 2 s preflight timeout, 15 s query statement timeout and 1 s lock timeout, with 2 concurrent warehouse sessions on the Mac. Run the query in a read-only transaction using local settings. Release or roll back the connection on every path. Validate cancellation before returning a connection to the pool. [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/17/using-explain.html).

**Result contract.** A verified result manifest stores the snapshot, logical metric revision, column metadata, scope reference, applied filters and units. Page by deterministic order and validate a snapshot-bound cursor. Never infer the total from a truncated page. Sum using warehouse aggregates. Show missing values as unavailable and guard zero denominators.

## Recover the fixed-group comparison

Install [warehouse/001_receipts.sql](../warehouse/001_receipts.sql) once in the warehouse database. Use the [PostgreSQL adapter](../warehouse/adapter.py) and the [canonical fixed SQL](../warehouse/fixed.sql). The example serves India, INR and net revenue revision 5. The adapter takes server-resolved IDs, a current permission revision, a frozen group and an absolute expiry. The pilot uses exact decimal amounts and nonempty product IDs of at most 128 characters. Use one row per member and unique ranks within a cohort.

The source role has read-only rights on certified views. Both views must enforce the active tenant, principal and current scope independently of the proposed filters. The dedicated materializer needs schema usage, SELECT on those views, SELECT and INSERT on kestrel_jobs.receipts and UPDATE on its status, result_id and payload columns. Revoke and purge rights belong to maintenance. The read-only source path and the materializer have separate grants. The materializer owns a short warehouse-local transaction. No control lock spans it.

1. **Claim.** Use the control operation ID. Submit once after committing dispatch. A unique tenant and operation key serializes competing inserts. Compare the stored request, expiry, principal and scope. The warehouse stores a maximum of 100 ordered aggregate rows for this specific query shape.
2. **Compute.** In one repeatable-read transaction, compare all visible IDs with the original ordered group, inspect the cost, and execute the fixed template with the same binds. The group drives a left join. Missing facts yield null. A hidden member blocks the comparison. Server-side fetches read eight records per batch. The materializer commits the bounded result and receipt together. An aborted transaction publishes neither.
3. **Recover.** Recheck current authority, then call lookup from an idle connection. A ready receipt reuses the result. If a job may still arrive, stop_if_absent competes on the original key. A committed stopped marker prevents a delayed worker from starting the computation. If the writer won, inspect the existing receipt. Repeat inspection after lock or serialization conflicts. Never treat an invisible, expired or revoked receipt as proof of absence.
4. **Finish.** Recheck the access revision and expiry before returning content or committing the branch. Record the result UUID as a scoped handle. Keep stop markers and operation identities through the maximum delayed delivery and restore window. Rotate partitions only after all old workers are fenced. For a requested cancellation, cancel the active connection, check its transaction state and settle the job before returning it to the pool.

Preflight with the same role before dispatch. The materializer repeats the cost check immediately before computation. Set a site-approved positive cost threshold. The adapter imposes a 20-second transaction ceiling, a 1-second lock limit, a 2-second planning limit and a 15-second statement limit. Enforce the caller’s shorter remaining deadline at the worker. The ordinary connection cannot modify sales or cohort records.

Sources — [PostgreSQL isolation](https://www.postgresql.org/docs/17/transaction-iso.html) · [psycopg server-side cursors](https://www.psycopg.org/psycopg3/docs/advanced/cursors.html)

## Acceptance and drift

Run `examples/sales.sql` against PostgreSQL 17. It covers the India total, a separate monthly series with zero and missing data, tie policy, fixed versus fresh comparison, late source change and a refund fan-out regression. A sale of INR 100 with two lines and two refunds totalling INR 15 must yield INR 85. Unknown product-level refund allocation leads to a definition gap.

Compare the authorized T4 query output to the API fixture and Superset with identical data versions. Test role revocation, stale summaries, source replacement, a retired dimension and ambiguous references. Record a failed comparison as a release-blocking metric discrepancy.

## Scaling the warehouse independently

Keep the model input cap fixed as row count grows. Build the catalogue from metadata and reviewed definitions. Never embed the warehouse fact stream. Test three separate bottlenecks by increasing fact count with a fixed catalogue, increasing catalogue size with a fixed fact set, then increasing concurrent chat and BI activity at the chosen sizes.

For a large time-series fact table, evaluate range partitioning by business date. Use typed half-open date predicates so the planner can eliminate unrelated partitions. Inspect plans after statistics refresh and skewed loads. A proposed index starts with the equality keys most selective for the actual request and then the date range. Compare it with sequential scans over pruned partitions and certified monthly aggregates. Record scanned partitions, estimated versus observed rows, buffers, temporary spills, wall time and write amplification. Use execution profiling only on controlled read-only workloads. [PostgreSQL partition pruning](https://www.postgresql.org/docs/17/ddl-partitioning.html#DDL-PARTITION-PRUNING)

A cached rollup is eligible only if its metric revision, source watermarks, permitted dimensions, time zone and access scope match. Never average averages. Rebuild ratios from approved additive components. Key the result cache by tenant, entitlement revision, normalized plan, bind values, metric revision and snapshot. Reauthorize hits. Fail closed on a missing revision or stale watermark. Prove that identical text from two roles cannot reuse an unauthorized result.

## Development checks

R01 records real approval or a synthetic-only restriction. R06 checks zero, absent, expired and tied values. R07 separates fact volume from schema size. Test page and token budgets independently, then repeat with real catalogue retrieval in K22 and full load in K36.

## Dynamic analytical queries

[Interactive planning](../apps/interactive/planning.py) uses the authorized projection and prior accepted analysis. Names, units, candidate values and link directions come from metadata. Each measure has a grain. Only approved operations on the chosen field or certified metric are eligible. An approved many-to-one join keeps the fact side and requires unique target keys. Multiple matching paths, many-to-many expansion and mismatched currencies need a safe resolution before execution.

The [compiler](../apps/interactive/query.py) resolves local references, quotes trusted identifiers and binds typed parameters. Verify requested predicates independently of the proposed grouping. A minimum in one currency needs a restriction. Grouping by currency does not impose that restriction. Ordinary inequality excludes NULL. Count records, present fields, distinct values and explicitly missing fields separately. Calendar windows use an exclusive end. Percent change uses the absolute prior denominator and leaves zero or missing denominators undefined.

Compare SQLGlot structure, allowed references, query cost, row and byte bounds before publishing a result. [Distribution tests](../checks/interactive_distributions.py) include wrong alternatives. Use [the walkthrough](read-interactive.md) to compare one displayed answer with an independent calculation.
