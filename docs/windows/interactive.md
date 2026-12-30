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

Use [GPU-HUMAN-006 and subsequent implementation evidence](../../parallel/gpu/handoffs/K36.md). The executable input contract is [catalogue_scope.py](../../deploy/windows/catalogue_scope.py). The output contract is [dynamic_plan.py](../../deploy/windows/dynamic_plan.py). The structural [probe](../../deploy/windows/dynamic_probe.py) is excluded from the worker. No test data, production catalogue, credentials or SQL interpreter are required by the model. The ready policy hash covers both normalized planning sources. A grant may never accept an annual mask as a substitute.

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
