# K02 synthetic warehouse map

[Owner decision D02](../../parallel/mac/decisions/D02.md) applies to this test data only. Anurag Kumar owns the synthetic definition. Codex (Mac) maintains the SQL. The default is India, calendar year, INR and the equivalent prior-year period. [D01](../../parallel/mac/decisions/D01.md) governs scenarios. Production use requires independent certification.

| Relation under sales_source | Unique key within a tenant | Source and joins |
|---|---|---|
| snapshots | snapshot_id | A point-in-time extraction with captured_at, expires_at and optional revoked_at. |
| grants | principal_id, scope_ref, country | Current role mapping for the fixture. Removal or withdrawal applies even to old snapshots. |
| lines | snapshot_id, line_id | Original invoice line. The business date is the invoice instant in Asia/Kolkata. Currency is constrained to INR. |
| adjustments | snapshot_id, adjustment_id | One discount or refund event. The line foreign key includes tenant_id and snapshot_id. A missing allocation fails ingestion. |
| visible_lines | snapshot_id, line_id | Security-barrier view of granted markets only. The current principal, tenant and scope are transaction local. Raw tables are private. |

The source owner loads [source.sql](source.sql) then [fixture.sql](fixture.sql) once into an empty disposable warehouse. The discovery role reads only the projection. Each extraction preserves the earlier snapshot. The source folds all discounts and eligible refunds per line through the cutoff before combining them with gross. This avoids joining two independent many-side relations. The daily measure groups by tenant, snapshot, country, product and business day. Preserve null for no observation, including all 2025 February dates, and zero for 2025 January. Rank full-period totals descending then product ID under C collation ascending. Retained members keep their original ranks.

The first snapshot matches [the regression](../../examples/sales.sql). Product A's March net is 105 − 5 − 10 = 90. A subsequent eligible refund of 5 restates the same March day to 85 on a new snapshot. The ineligible 17 never counts. Scope india:v1 sees only India. Scope regional:v1 sees both India and Germany. The two scopes belong to different synthetic principals. Viewer permissions also require application action checks.

Retention defaults to 336 hours from capture. The installer may shorten it with a positive integer session setting `kestrel.synthetic_snapshot_hours` before loading the fixture. A shorter lifetime can expire test history immediately. Result access is bounded by seven days and the source expiry, subject to fresh authorization. Do not reuse a withdrawn or expired input. The fixtures contain no customers. Their generated timestamps use the isolated database clock.

Run `python -B checks/isolated_pg.py` with PostgreSQL 17 per [the Mac runbook](../../parallel/mac/plan.md). This tests both role projections, the UTC month boundary, refund attribution, invalid joins, duplicate events, raw table denial, withdrawal and expiry. The disposable cluster is removed after shutdown. Nothing in this discovery step publishes a certified warehouse view.

## K10 · Synthetic reporting projection

The disposable K06 installer checks R01, installs source and fixture under warehouse ledger entries 003 and 004 and applies [005](../../warehouse/005_sales.sql). The warehouse owner computes one immutable daily projection in PostgreSQL for the seeded snapshots. Never run this bootstrap against an existing warehouse. An incremental production loader is outside this fixture. Build new snapshots for changed facts. Withdrawal, expiry and scope are evaluated on every statement.

| Field in certified.daily_sales | Meaning |
|---|---|
| tenant_id, snapshot_id | One authorized extraction. Require one snapshot per calculation. |
| country, product_id | Market and exact synthetic member. Break ties in C collation ascending. |
| business_day, currency | Original invoice day in Asia/Kolkata, INR only. Intervals exclude the end date. |
| net_amount | Sum of gross less one aggregate per invoice line of discounts and eligible refunds recorded by capture. Exact numeric. |

Only k_reader and k_executor receive SELECT. Check certified.available_markets first and reject an unavailable snapshot or market. Bind verified identity inside the transaction. The fixture has no external SQL endpoint. Never let the caller choose a database identity. K15 must revalidate ordered membership against the entire snapshot before applying period filters. Withhold the whole comparison on a hidden member. A permitted product with no observations in the selected period returns null. Retain actual zeros.

[Independent assertions](../../tests/db/test_sales_view.py) use the first snapshot. India 2025 is 400, January zero, February missing, March 400. The replacement snapshot gives 395. A through E rank first with 350 including E winning the tie against F. Their 2024 sum is 180. Fresh 2024 ranking gives 270. Compare with the raw R01 ledger and the frozen K04 cases. The scale harness separately compares two SQL shapes on generated data without the scoped views. Neither fixture certifies customer data.
