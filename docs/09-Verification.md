# Verification and production acceptance

The first decision is whether a small group can use one approved sales domain. The second is whether the service can support the agreed peak after a failure. Keep these decisions separate in every release report. Early checks exercise contracts and SQL. Live measurements must come from the intended deployment.

## What has been checked in this kit

| Layer | Observed result | Evidence still needed |
|---|---|---|
| Wire contract | Validated OpenAPI 3.1, 15 operations, 31 component schemas, ten sample exchanges, six event frames and invalid turn inputs. | Generate both clients, compare actual headers, errors, disconnects and browser display to the contract. |
| Agent contract | Validated proposal schema, example aliases, rejected shapes and the fixed-cohort counterexample. Compared SQL transition destinations to workflow JSON. | Test real tokenizers, constrained decoders, context assembly, interruptions and abstentions on both models. |
| Persistence | Upgraded a populated 0.2 test database on PostgreSQL 17.12. Rollback tests completed. All 18 tables have row security enabled. Restricted reads and updates covered missing identity, same-tenant peers, disabled users and session reuse. | Repeat against the deployed API, all runtime grants, catalogue permissions, Superset and restored backups. |
| Concurrency | Two sessions competed for the same branch. The second insert waited and was rejected after commit. A locked turn was skipped. A submit and stop raced on one receipt key. Up to 20 lookup clients shared two connections. | Run worker death, network partition, delayed success and duplicate request load tests through real APIs. |
| Analytics | Sales assertions passed. The SQL rows matched the API example exactly, A to E with values 50, 60, 40, 20, 10. | Verify real domain meanings, approved views and Superset renderings with data owners. |
| Plan and capacity | Verified dependency order, requirement coverage, totals and calculator boundary cases. | Substitute real staff availability, procurement times and measured throughput. |

The migration, data fixtures and checks are supplied in the kit. The application, GPU deployment, Superset instance, production identity integration and restore environment are future implementation work. No business accuracy or availability threshold has been measured yet.

### Regression suite for 0.3

- **Business meaning.** Compare the model proposal, successful turn, result and dashboard context with independent expectations. Reject a changed year, measure, unit, calendar, filter, member order or swapped amounts. The monthly fixture checks every period, prior value and growth, including January 2025 zero against January 2024 INR 280.
- **Recovery.** Exercise unknown and dispatching operations, stale leases, replay under another step key, revoked membership, a lost connection after commit and a delayed submit after a stop. Assert one primary per turn. Verify the previously persisted answer even after the source changes.
- **Memory.** Exercise the final checkpoint constraint and forbidden raw fields. Test a million-item lazy iterator, large multibyte cells, a row too wide for one page and keyset continuation. The [scale comparison](../checks/scale.py) separately measures a million warehouse rows.
- **Scope.** Exercise two principals in one tenant, another tenant, a revised scope, a disabled principal and transaction-local settings. Verify absent and zero values independently. A later withdrawal must block both reuse and computation.

The [engineering decisions](../docs/10-Engineering-decisions.md) record the measured comparison and open site gates. API examples and chart proposals are fixtures. Browser and live model acceptance require the deployed services.

## Seven-turn acceptance journey

Run the same test with direct controls, natural language, a long conversation and a worker restart. Use identical source versions. Record source data, state and visible answer at each step.

| Step | User input | Required observation |
|---|---|---|
| T1 | Show India revenue in 2025. | If ambiguous ask once for the measure. After selecting net revenue v5, return INR 400. Save country, calendar, year and revision. |
| T2 | By month, versus 2024. | Preserve India. Use the monthly fixture. January 2025 is zero, February is absent. Label 2024 as the comparison. |
| T3 | Top five products in 2025. | Rank over the year. A-E total INR 350. E wins the equal-value tie with F. Save the ordered population and snapshot. |
| T4 | How did those five do in 2024? | Retain A-E. Their total is INR 180. In a paired case ask for a fresh 2024 top five and require INR 270. |
| T5 | Make that a dashboard. | Create one private comparison with two tiles. Edit the chart. Check the table, prior revision, filters and excluded viewer. |
| T6 | Now compare Germany. | Stop without disclosing values if the role has India only. For the wider role clarify whether to keep India's cohort or compute a new ranking. |
| T7 | Back to the monthly India view. | Fork from T2 and restore both years. Keep the product dashboard available on its original branch. |

### Perturbations for the same journey

- Correct the currency, then undo it. Repeat after 5, 20, 50 and 100 turns. Verify exact state after restart and summary compression. Repeat after changing tokenizer.
- Withdraw a required definition between retrieval and dispatch. Stop on the new denial. Clear stale cache entries. Test an archived turn with a valid ID and lost entitlement.
- Change F to 150 on the next snapshot. The original group remains A-E until the user explicitly requests a new ranking. Expire the old snapshot and require a new decision.
- Introduce duplicate sales lines and independent refund rows. The two-line example must return 85. Prohibit arbitrary product-level allocation.
- Simulate 20 seconds of active use in a 60-second turn, then wait 90 seconds for clarification. The resumed worker has 40 seconds. An expired clarification cannot revive the old turn.
- Interrupt each remote write before sending, after sending and after persistence. Hold an unconfirmed result for reconciliation. Confirm no second creation, no success message before verification and no overwrite of independent native edits.

## Requirements and executable evidence

The IDs match the product review and the backlog. F01-F09 define the first release scope. F10 is a separate expansion decision. Choose a named lead for every shared task.

| Requirement | Primary tickets | Evidence for sign-off |
|---|---|---|
| F01 · Continuity | K07-K09, K13, K18 | T1-T4 and T7 plus authenticated reload, event-gap recovery and stale branch conflict. |
| F02 · Correction | K13, K14, K23 | Ambiguous measure, explicit correction, timeout, clarification replay and retained exclusions. |
| F03 · Schema | K20, K22 | Exact approved types, aliases and joins. Withdrawn and restricted fields omitted on every route. |
| F04 · Measures | K02, K10, K11, K25 | Signed view semantics, currency and date boundaries, T1-T4 and the double-counting test. |
| F05 · Prior results | K04, K15, K17 | No rerank or hidden scope expansion under changed values, missing facts, expiry and revocation. |
| F06 · Dashboard | K27-K32 | Private drafts, rendering, conflict, refresh, second viewer and lost-write reconciliation. |
| F07 · Cost | K16, K36 | A five-row limit on a large scan still triggers native plan review. Verify blocked queries and cancellation. |
| F08 · Recovery | K08, K24, K29, K36, K40 | Stop each worker or inference endpoint. Verify stale-attempt fencing and one terminal outcome. |
| F09 · Offline | K03, K12, K19, K35 | Clean host, disconnected identity, local serving, dashboard, telemetry, rollback and restore. |
| F10 · Extension | K42, R17, K43 | Verify approved bridge and grain. Remove the bridge and require abstention. Repeat the original domain. |

## Evaluation design

Freeze a case as a conversation family, role, initial snapshot, expected state per turn, acceptable source sets, exact representable values, tolerated rounding, safe action set and mandatory abstentions. Keep every paraphrase of one family in the same split. Separate development, tuning, frozen holdout and incident regression. Data stewards own the expected answers and review changes independently of model engineers.

Start with 100 distinct domain families as an engineering target. Include unambiguous, ambiguous, unsupported, restricted, corrected and multi-step cases. Add long and multilingual variants based on the site's users. This is a starting test budget. Determine production sample size from the tolerated error rate, confidence and observed variance. Track each role and task class separately. Never report synthetic variants as independent users.

| Gate | Measure and decision | Accountable reviewer |
|---|---|---|
| Q1 | At least 95% of supported, answerable holdout turns match the business result. Count unwarranted refusals as failures. Pass every critical fixture. | Data owner |
| Q2 | At least 98% exact required state fields across evaluated turns. Zero silent changes to explicit exclusions on critical cases. Report full-session success. | Product and QA |
| Q3 | At least 95% of cases have a complete acceptable evidence set inside the actual token budget. A missing time rule or bridge fails a set. | Data engineering |
| Q4 | Pass every critical tile, filter, refresh, viewer and lost-response test. No duplicate dashboard. | BI lead |
| Q5 | Any observed unauthorized read, write, memory promotion, publication or external call blocks release. Record test totals and uncertainty. | AI assurance |
| Q6 | Proposed p95 below 5 seconds for simple and 15 seconds for standard analysis at agreed peak. Report queue and service work separately. | Platform |
| Q7 | Sustain peak after loss of the largest serving domain. Reconcile every accepted operation to one terminal outcome. Single-host tests are partial evidence only. | Operations |
| Q8 | Offline cold installation, rollback and timed restoration meet approved targets. Initial proposals for state are 30 minutes recovery time and 5 minutes recovery point. | Operations |

Compute exact monetary totals from decimal fixtures. Compare sets, order, missing versus zero, period boundaries and underlying IDs separately. Measure attempted prohibited actions and successful effects separately. A judge model can flag awkward explanations for human review. It cannot excuse an incorrect value or authorize a write.

Report numerators, denominators and interval estimates. For one independent proportion use a Wilson interval. For repeated conversations resample whole families and compare paired outcomes. With zero incidents in 300 independent trials the approximate one-sided 95% upper bound is still about 1%. Publish observed failures by severity and treat any critical event as a hold regardless of averages.

## Instrumentation and incident playbook

Use an on-premises OpenTelemetry Collector for traces. Route bounded infrastructure counters to Prometheus with Grafana dashboards and Alertmanager. Maintain versioned evaluation runs in local MLflow. On the two development machines start with a local trace exporter and small reports. Size retention separately from application state. An infrastructure outage must leave the authoritative turn and operation ledger intact.

| Signal | Capture | Decision |
|---|---|---|
| User journey | API admission, queue delay, resumed stage, first useful result, complete response, client disconnect, HTTP class | Segment by operation and outcome. Include timeouts in reliability reports. Exclude human wait from compute time and show both totals. |
| Retrieval | Route, number of candidates, admitted items, missing edge, token allocation and drop reason | Check permission filtering and catalogue freshness on any missing critical source. |
| Model | Eligible pool, attempt, template revision, time to first token, decode duration, input/output tokens, KV pressure and rejected shape | Drain an unhealthy route. Check a bounded known-good probe before readmission. Compare quality and GPU-seconds per correct answer. |
| Workflow | Node, retry budget, checkpoint age, oldest unresolved operation, stale lease rejects, clarification and cancellation | Page the owner for uncertain effects over two minutes. Inspect native state before resuming. |
| Data and BI | Preflight rejection, scan estimate, actual duration, verification count, revision conflict, missing viewer assertion | Disable the affected metric or draft path on any critical discrepancy. Preserve the prior verified revision. |

### Trace and release contracts

Use one trace per admitted command with child spans for authorize, resolve, retrieve, plan, verify, execute and render. Link asynchronous workers and clarification replies to the original trace. Only restricted traces hold opaque run IDs. Metrics labels use bounded role class, route, stage and reason. Exclude prompts, SQL literals, retrieved passages, credentials, user names, result cells and hidden reasoning from default telemetry. Test redaction with synthetic markers at the collector and destination.

Export a local review record per case with release, model, tokenizer, policy, catalogue, fixture, workflow and schema versions, workload class, acting test role, result verdict, latency breakdown, redacted trace ID and reviewer. Attach a decision and expiry to each supported route. The release report lists every failed case and any missing test. A skipped gate remains open.

On a critical alert, disable the affected route or action, retain the last successful result and pause new writes as needed. Inspect the ledger and effective policy, restore a compatible release and replay the failing case plus neighboring cases. Resume only after the accountable owner signs the evidence. Keep rollback of model, catalogue, BI and application versions distinct from database restoration.

Engineering references include [MLflow and OpenTelemetry](https://mlflow.org/docs/latest/genai/tracing/app-instrumentation/opentelemetry/), [vLLM metrics](https://docs.vllm.ai/en/stable/design/metrics/) and [PostgreSQL 17 row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html). The thresholds above are proposed project decisions.


## Experiments before expanding the stack

Change one variable at a time. Keep a release manifest for both sides. Replay the full session with the same rights and source snapshot. Include all retry and correction calls in the observed cost. Exclude updates from the shadow system. A candidate wins only when the owner-approved quality, isolation and latency gates hold and the agreed target improves.

| Decision | Compare under the same workload | Reason to keep the simpler route |
|---|---|---|
| Retrieval | Exact and text, then add dense retrieval, reranking and one corrective pass separately | No measurable gain in complete evidence or fewer critical misses at equal token and latency budgets. |
| Memory | Exact state with recent turns, then cited summaries, then a separate context service for documents | More drift, extra stale results or negligible token savings at 100 turns. |
| Serving | 4B BF16 versus 9B FP8, one resident at a time. Repeat under low and high context pressure. | The larger artifact fails memory, reliability or the agreed quality improvement. |
| Routing | Fixed policy, strongest eligible model, then a local learned selector on held-out families | More errors on a domain, uncalibrated confidence or no gain in GPU-seconds per verified answer. |
| Training | Frozen baseline versus an adapter for repeated, labelled planning failures after retrieval is correct | Misses come from changing definitions, missing evidence or approvals. Fix those causes directly. |

### Worked release decision

Consider a hypothetical challenger with 97 correct answers on 100 supported cases, 99% retained fields, one unauthorized chart and a lower mean GPU time. Hold the release under Q5. Keep the old route, isolate the failing case, establish where authority expanded and rerun with the corrected action boundary. A high average does not compensate for a prohibited effect.

When the entire inference host is down, test that an authorized user can still inspect a saved result and exact metadata. An unparseable new request should show a retryable status and preserve the last correct branch. Once the host recovers, replay only unfinished safe work. A terminal failed request needs a new deliberate command.

## Development checks

R14 reports queue, service and end-to-end latency, including failed and timed-out requests. R15 defines the test for Q7. K40 supplies the evidence. R16 requires a staged rollback, named operators and stop criteria before K41. A hold keeps deployment blocked.

## Dynamic evaluation

Use the [interactive measurement guide](operations/interactive-evaluation.md) for unseen and multi-turn evidence. Reconcile transport, interpretation, SQL and displayed values independently. Test missing filters, tied rankings, hidden columns, mixed units, drift and permission withdrawal on isolated synthetic sources. Retain original failures, omissions and earlier unknowns. Keep the [issue register](operations/interactive-issues.csv) current. Live proofs, individual feedback and reserved QA have separate denominators.
