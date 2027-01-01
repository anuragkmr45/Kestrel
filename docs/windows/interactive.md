# Windows catalogue planner

This is the Windows portion of I03, I05 and I06 in the Mac interactive workstream. These checks do not change the original 60-task baseline. Use only synthetic development data. The live client, PostgreSQL, SQL validation, user identities and dashboard permissions remain on the application host.

```mermaid
flowchart LR
    U[Signed-in browser] --> A[Mac application]
    A --> C[Authorized catalogue slice and validated state]
    C -->|One probe and one question| W[Private mTLS gateway]
    W --> S[Validate projection and scope]
    S -->|Private pipe| V[One offline 4B worker]
    V --> G[Validate plan and actual token use]
    G -->|Typed reply only| A
    A --> B[Rebind snapshot, filters, joins, permissions and cost]
    B --> R[(Read-only PostgreSQL)]
    R --> A
    A --> U
```

## Scope audit

| Class | Existing behavior | Live boundary |
|---|---|---|
| A. Generalize | Business geography, currency, annual periods, fixed product codes and a single measure in the early planner | v3 selects typed aliases, date fields, measures, permitted operations and approved links per request. Names and definitions are data. |
| B. Preserve | Original qualification, year edits, frozen comparison, replay and workload series | Existing protected operators and their inputs remain separate. No access to prior credentials. The early v1 implementation is archived at db08274. |
| C. Enforce | Tenant access, private identity, SQL and transport controls | The Mac reauthorizes metadata, filters, aggregation, joins, snapshot, query and result. Windows independently rejects unknown fields and scope violations. A plan grants no permission. |
| D. Bound | Context, response, memory, timing and concurrency | The application projects only relevant authorized metadata. The worker checks actual tokens on the verified tokenizer. A missing object or a full budget calls for a smaller authorized slice or clarification. |

## Wire and execution

Use [GPU-HUMAN-006 and subsequent implementation evidence](../../parallel/gpu/handoffs/K36.md). The executable input contract is [catalogue_scope.py](../../deploy/windows/catalogue_scope.py). The output contract is [dynamic_plan.py](../../deploy/windows/dynamic_plan.py). The structural [probe](../../deploy/windows/dynamic_probe.py) is excluded from the worker. No test data, production catalogue, credentials or SQL interpreter are required by the model. The ready policy hash covers the normalized catalogue contract, label handling, calendar handling, independent constraints and dynamic decoder in that order. Both hosts must agree on the exact hash before a different release is admitted. A grant may never accept an annual mask as a substitute.

1. Mac selects a scope and compact aliases for the **current** snapshot. Never merge alias maps from different turns. Rebind any retained state to current authority before projection. Keep row samples, raw statements, internal identities and unrelated objects out of the request.
2. Admit a new correlation for a single authenticated health exchange and a single original completion. The Windows service checks the peer, identity and token on each exchange. The application reserves the attempt and never repeats an uncertain generation.
3. Supply one bounded user content object. The untrusted question, text, metadata and previous state stay in the user role. The system prompt and constrained grammar come from the reviewed policy. IDs in the response refer only to this request. Missing concepts require clarification or refusal.
4. Resolve basis, grain, exclusions, timezone, conversion policy and current authorization on Mac. A permitted link is insufficient proof of mathematical join safety. Apply the approved compiler and independently validate the query and result. Label a response as live only with current model and application evidence.
5. Compare the two independently recorded ordered receipts. Retire access, observe empty queues, close the resident and verify removal of the temporary permission. A positive transport report says nothing about the business correctness of a proposal.

## Safety and verification

The text-only 4B runtime uses BF16 in the approved offline Linux AMD64 image with no network, read-only media, a dedicated bounded cache, a single active generation and no interactive wait queue. The Windows host owns the authenticated gateway. There is no published model or Docker endpoint. The default-deny program and peer restriction must be effective before the Mac activation request.

The first joint proof has a 15-minute maximum grant, 450-second listener and up to 360 seconds of input, ten unique questions maximum. A single generation has a 15-second deadline. A late response, uncertain command, revoked permission or resource fault holds the session. Reconcile before opening separate access. No automatic renewal across an unsettled attempt. A longer personal session requires verified fresh short leases and a separate hard expiration.

The model never receives more than 6,144 measured input tokens. It can return at most 2,048 tokens within 8,192 total. Caller limits may reduce these budgets. The workflow's individual section caps apply. The catalogue includes at most 6 entities, 32 fields, 8 links, 8 metrics and 20 scoped filter candidates. Only the application binds filter values to database parameters.

On the verified host, these read-only checks require no private service or model start.

```powershell
python -B -m deploy.windows.resident status
python -B -m deploy.windows.schema_probe --dynamic
python -B -m unittest tests.windows.test_dynamic_plan
```

Use the isolated Docker checks image for the repository verifier. An operator must separately confirm both hosts' current gates, offline media, clock, network, identity store, scoped permission and reviewed activation. Do not start a new session to clear an ambiguous result. If a receipt remains open, inspect the matching process, gateway and operator observations before reconciling. The existing simulator stays separate and explicitly labelled.

## Evaluating a new projection

Prepare independent synthetic QA cases in a protected local workspace outside the repository. Each contains a v3 request and the exact expected proposal, including grouping, dates, limit, edits and display. Before opening a test worker, use `dynamic_review.freeze` on those pairs. Keep question content and reference material separate from the application. No scoring logic is present in the worker.

Pass the frozen reference and the accepted observations to `dynamic_review.compare`. Each position supplies the original request, completion, engine measurements and round trip in milliseconds. Never substitute a successful response at a different position. Omitted and refused positions remain in the denominator. Report accepted timing, intent, exact plan matches, component errors and abstentions separately. Use engine totals for costs including withheld generations. The application must still measure retrieval, run independent reference SQL and inspect the signed-in browser.

## Personal use is a separate authorization

The browser proof uses the DYNAMIC scope. PERSONAL is an independent, short supervised development session. Both use the same pinned v3 grammar and transport semantics. Only enroll PERSONAL after both hosts have reconciled the earlier browser evidence, retired the previous authority and verified the absolute cutoff. Its service key, request, trust material, correlation ledger and temporary rule are separate. A previous live, pending or incompletely retired identity prevents switching. Both scopes retain ten questions, a six-minute submission cutoff and one active 4B generation with a 15-second limit. Withdraw access before running any competing evaluation or load series.

The code alone creates no identity, authorization or rule. The two-hour goal requires independently checked fresh leases with an outer deadline and confirmed retirement at every boundary. Never extend an issued identity or reuse an uncertain request.

## Interrupted and held evidence

Only the supervised catalogue gateway writes per-turn evidence. Each authenticated exchange has a bounded outcome. An admitted model command reserves a write-once record before the worker call. For a validated proposal the gateway saves its intent class, follow-up, change and filter indicators, counts and usage before sending a reply. No text, data values, scoped aliases or SQL enter the evidence. The protected records can be joined locally by runtime and correlation. Never export the raw files or identifiers.

Distinguish reservation, handler dispatch, actual worker call, engine measurement, response drain and peer acceptance. A missing stage confers no credit. Refuse a conflicting reservation before entering the worker. A storage fault after dispatch remains uncertain. Preserve the compared transport counters before attempting close, including a held prefix. A complete-set failure never authorizes a retry. Check both independent reports and terminal resource state before any new session.

## Review after a held proof

Keep the original DYNAMIC evidence intact, including unresolved work. REVIEW uses a new service key, enrollment, restricted permission and correlation space. Require the previous authority to be retired, a fresh decision and joint preflight, then a new explicit readiness exchange. Never submit an omitted or uncertain case again. PERSONAL requires independent proof acceptance and retirement of both earlier scopes. Every scope has the same short limits. A local preflight or a key pair grants no network access.

The v3 planner selects a source and an authorized relationship path within the supplied catalogue fragment. For compact graphs it samples linked group and filter fields with a reachable tree. Dense proposals still pass the graph validator. On changed sources, missing context, mismatched types or incompatible aggregates, do not substitute another business definition. Treat model intent and predicate retention as separate review points. Keep an independent check on Mac before computing any database result.

## Independent post-run check

After withdrawal, the protected operator passes an independently verified worker identifier, ACL-checked journal entries and the decoded local counters to `interactive_audit.inspect`. Supply only the five dynamic record types as (kind, internal UUID, original bytes) tuples. Retain private material in the protected location. The function bounds input, requires canonical encoding and an unbroken chain from each unique probe to its reservation, plan and terminal record. It cross-checks usage, engine timings, transport coverage and positive shutdown. A missing or negative record preserves the available diagnostics and cannot produce a local match. A different runtime, duplicate, conflicting correlation or unexpected field fails closed.

A local match must still agree with the separate Mac receipt and retirement. No counter establishes SQL correctness. In the seven-turn review all seven model responses matched the private transport records. Five queries matched all ten reference rows, one absent concept clarified and one omitted currency restriction was safely withheld by Mac. Keep the last case in the failure count.

## E04, E05, E06, E08, E13 and E15 controls

Authorized projection aliases, typed state and the current question provide independent evidence for the decoder and the post-generation validator. Explicit substitutions on prior equalities require a replacement and the new alias. Complete predicate sets cannot gain extra restrictions. Grouped, untimed metrics and explicit untimed aggregates have neutral date slots. Temporal language, ambiguous sources and an existing state require a separate decision. A multiword negation takes precedence over the affirmative word it contains. Treat a projected literal placeholder separately from SQL NULL. These tests do not cover every language construction. Preserve the independent application checks for missing evidence, protected edits, grain, units, time rules and approvals.

The original 240 projections and 360 transfer projections contain 555 distinct synthetic question strings across eight source models, 50 intent families and three languages. These are development cases. They are excluded from the deployed prompt and are separate from K25 and any final holdout. Never promote a reference to a runtime example. Run `python -B -m unittest tests.windows.test_plan_constraints tests.windows.test_transfer_cases` and the offline image tests. The full schema check uses the image. Inspect authorization, peer, resource, coverage and existing reservation records before any GPU run.

For a changed reviewed policy only, `python -B -m tests.windows.enterprise_eval --transfer` selects one frozen 30-position panel with 21 English, six Hinglish and three Hindi entries. The authenticated loopback client uses one worker, no SQL, no private route, no application state and no repair. Compare plan components separately, report abstention apart from exact intent, and preserve all omissions. A validated proposal alone gives no credit for a displayed numerical answer.

A separate `python -B -m tests.windows.enterprise_eval --languages` development panel checks ten three-language groups across eight sources. Each group uses identical authorized metadata, state and reference with new wording in English, Hindi and Hinglish. It shares no question string with either earlier selected panel. It uses the same development families, so keep it separate from any independent holdout. The deliberately balanced sample measures differences within groups. Use the separate transfer panel for the requested language mix.

In the report, `correct` retains the original safe-negative criterion. `exact` adds intent and reason to the normalized semantic match. `literal` compares the complete wire proposal. Report incomplete groups separately from mixed outcomes and groups with no exact match. Column selection counts explicit projected fields only. Metric internals and catalogue retrieval are Mac measurements. A held operation gets no success credit. A controlled interruption produces a partial report with unresolved reservations separated from unreserved omissions. Never rerun a reserved panel. A hard stop can leave only the protected position records. Require a separate worker retirement check.

## Reviewing a planner candidate

The v3 interface stays unchanged. [Label handling](../../deploy/windows/plan_labels.py) matches only the projected names. Exact labels take precedence over inflections. Approved values retain their identity. [Period handling](../../deploy/windows/plan_periods.py) uses the supplied reference date, distinguishes thresholds from time bounds and checks exclusive ends. [Independent constraints](../../deploy/windows/plan_constraints.py) bind explicit operand pairs, grouping, exclusions, null tests and edits to the last admitted state. The sampler can narrow a query or leave only non-executing intents. It cannot grant an additional column, join, value or operation.

Mac still owns entity lookup, certification, calendar policy, SQL checks, ties, execution and state commitment. In particular, a percentage change and an absolute difference can order a ranking differently. Preserve the direction and comparison type in the plan. An implicit single leader allows the application to include ties. An explicit limit uses the requested count. A missing filter, an ambiguous reference, a stale prior constraint or a scope rejection must never cause a second generation or a relaxed query.

Run the offline image tests including `test_plan_fields`, `test_plan_edits` and `test_plan_bounds`. For an inherited delta, first check the original reference. If it repeats accepted measures or dimensions, only exact prior values can be omitted, and the resulting effective plan must still match every semantically scored field. Tokenizer and grammar compatibility do not measure live accuracy. Keep reserved browser cases out of the development corpus.

Release from a separate reviewed snapshot after matching policy checks, independent retirement of the previous service and confirmation of the new authority. Roll back the planner, its two staging lists and the peer policy pin as one compatible revision. Use a new authorized deployment. Keep previous histories, terminal receipts and closed grants immutable.

## Research applied to the Windows planner

These are design references for the synthetic interactive workstream. They provide no authorization or accuracy evidence for Kestrel. The application team owns the canonical register.

| Engineering decision | Basis |
|---|---|
| E04, E08 and E15. Separate source selection, field pruning and plan validation. Treat schema fragments as data and require the active permission set on every turn. | [Uber QueryGPT](https://www.uber.com/us/en/blog/query-gpt/) describes separate intent, source and field selection. [AWS and Cisco](https://aws.amazon.com/blogs/machine-learning/enterprise-grade-natural-language-to-sql-generation-using-llms-balancing-accuracy-latency-and-scale/) describe narrowing the data domain and resolving named resources. |
| E04 and E05. Keep comparisons, exclusions and missing-value definitions explicit. Distinguish permission to reference a field from approval of its aggregate. | [Microsoft Fabric agent context](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-context) distinguishes contextual descriptions from query examples. [Google Cloud](https://cloud.google.com/blog/products/databases/techniques-for-improving-text-to-sql) discusses schema annotations, ambiguity and evaluation. |
| E06, E09 and E10. Publish only bounded validation outcomes and keep a scoped relationship between sources, typed edits and approved queries. Preserve incomplete observations. | [LinkedIn SQL Bot](https://www.linkedin.com/blog/engineering/ai/practical-text-to-sql-for-data-analytics) exposes validation checks. [Meta SQL analysis](https://engineering.fb.com/2022/11/30/data-infrastructure/static-analysis-sql-queries/) uses semantic representations for analysis and lineage. |
| E11 and E13. Keep reviewed examples distinct from any independent evaluation family, preserve held cases and observe user corrections without promoting them into the model. | [Snowflake verified queries](https://docs.snowflake.com/en/user-guide/views-semantic/verified-query-repository) uses semantic definitions for approved examples. [Databricks Genie benchmarks](https://www.databricks.com/blog/building-confidence-your-genie-space-benchmarks-and-ask-review) separates benchmarking and review. |
| E13 and E17. Score requested meaning, dispatched work, query execution and returned rows separately. Use independent results and unusual distributions to distinguish answers. | [OpenAI internal data agent](https://openai.com/index/inside-our-in-house-data-agent/) discusses comparative evaluation beyond literal SQL equality and retaining the user's own access limits. |

## Prevent stale answers on analytical edits

A presentation request can return saved rows without a new calculation. The Windows planner checks the current message for one explicit tool, an unambiguous view, a prior authorized source and a matching grant. It applies the same check to the decoding grammar and the returned plan. A request to change an analytical condition must pass analytical validation. Explanations, SQL inspection, charts and dashboards cannot substitute for that change. Clarification and refusal remain available. The Mac application must independently verify the request before it reuses saved rows.

Value selection uses request-local labels. Literal names can contain operator words. An explicit qualifier must match the selected column, even when it follows the label. An instruction to retain a grouping must refer to the accepted frame. A single member edit may change only the appropriate filter. Preserve the prior measure, date, grouping, rank, join path and unrelated filters. Conflicting qualifiers, unknown operands and unrepresentable alternatives require clarification. A clarification cannot create a checkpoint.

The v3 wire format is unchanged. Review the new planner digest with both peers before a future deployment. The offline grammar probe now explicitly requests explanation of an existing result. Keep the assessment library and all previous receipts unchanged. For rollback, leave the candidate unselected and preserve the prior pinned release and quality hold.
