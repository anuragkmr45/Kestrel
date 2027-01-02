# Kestrel Analytics

**Release status · Hold.** Keep PostgreSQL 17 and the direct private vLLM path as the baseline. Prioritize correct conversations, private dashboards and recoverable workflows. The LLMPanel experiment is independent of this release. No new engine, deployment, prompts or credentials are activated by this edition.

![Proposed application and data flow](../diagrams/Analytics.svg)

## Current and proposed architecture

| Area | Existing evidence | Direction and owner |
|---|---|---|
| Client and workflow | Authenticated chat, structured analytical state, event replay, BI drafts and graph checkpoints. | Mac keeps admission, leases, correlation, receipts, cancel and replay decisions. Model calls cannot own the workflow. |
| Memory | PostgreSQL holds original messages, summaries, structured state and approved knowledge. | Persist a validated change to the prior metric, cohort, dates and filters. Ask a targeted clarification when genuinely ambiguous. A rejected or revoked turn leaves the last successful state intact. |
| Schema and scale | Authorized catalogue lookup and bounded joins precede inference. | Mac incrementally refreshes changed metadata. Rank only permitted sources and fields. Prefer exact business definitions, then lexical and measured fuzzy retrieval. Keep vector search behind E16 evidence. Expand only permitted join paths with known cardinality. |
| Model | The existing Bridge prepares a bounded v4/v5 payload for a private controlled Windows planner. | Branch 117b510 places preparation and response checking behind PlanningProvider. The default route still uses the existing payload and strict completion reader. An alternative can only return a proposal. |
| Query execution | Typed operations, PostgreSQL compilation and read-only access. | Mac verifies the original request, every predicate, metric version, grain, units, dates and selected identifiers. Check SQL shape and cost before execution. Recheck authorization before release. Oracle is a separate dialect and authorization qualification under R17. |
| Delivery | Viewer-scoped chart drafts, provenance and revision ledger. | Show validated numbers and calculations. Apply copy-on-write edits and deny revoked results, including cached cards. Never let a provider publish a chart. |
| Operations | Direct model qualification and separate SSH dispatcher work. | Windows verifies serving, tokens, reliability and performance. Pause dispatcher, public hosting, fleet, model catalogue, deployment UI, generic gateway and general key administration. Retain analytics-specific identity and rate controls. |

## Large databases and conversations

Warehouse size and schema size have different bottlenecks. Keep facts, filtering and aggregations in PostgreSQL. Review partition pruning and indexes with representative plans and safe read-only timeouts. Page metadata and results. Do not ingest business rows into application memory for search. Use an authorization-filtered index and a versioned catalogue. Invalidate cached evidence after a grant or schema change. Rebind a follow-up to the latest source release before dispatch and again at completion.

Current context defaults in apps/interactive/context.py include four tables, 18 columns, six links, five metrics, 12 choices, 4,400 schema bytes and 100 rows. The candidate keeps the 24,000-byte inner and 32,768-byte outer message limits. These are separate from 6,144 input and 2,048 output tokens. Meter the actual model template plus schema on the selected engine. On overflow narrow the projection or request a smaller scope. Never omit a required condition to fit.

The [earlier metadata-only test](../planning/Interactive.md) covered 10,000 synthetic relations, 500,000 columns and 9,999 links. Ten probes recorded 11.95 ms median retrieval, a 28.57 ms maximum and a maximum projection of 2,786 schema bytes. It did not measure physical introspection, GPU latency or fact queries. Preserve this result separately from full-chat capacity.

For A06 qualify representative fact queries separately. TPC-DS SF10 and larger scales are proposals subject to storage. Real demand, signed metrics and production data remain unconfirmed. Begin with bounded warehouse and model queues. Increase capacity only after comparing end-to-end and queue p95, failures, RAM, spills and VRAM on the same workload.

## Provider contract

The [provider code](../apps/interactive/providers.py) defines two pure steps. prepare receives the authorized Context and Fragment and returns bounded bytes plus a trusted snapshot held locally. accept reads a final metered response against the original context. The [Bridge](../apps/interactive/bridge.py) retains request correlation, dispatch state, fresh authorization checks, SQL and receipts. For rejection, uncertain completion, interruption and cancellation, retain the existing accounting path. Do not replay, silently change models or treat a partial stream as a plan. An independent healthy request must remain possible after reconciliation.

| Route | Configuration and behavior | Qualification |
|---|---|---|
| Direct private vLLM | Default LOCAL. Existing operator sets the endpoint, pinned model, identity and limits. No new secret or runtime setting. | Byte parity and scoped SQL control passed offline. Recheck changed releases on a supervised pair. |
| LLMPanel, vLLM HTTP or compatible | Exact allowlisted private HTTPS chat URL, pinned model and credential and trust references. The adapter requests strict schema output. | Synthetic contract only. LLMPanel must clear L01–L10. The generic schema lacks the direct path's runtime grammar guarantees. |
| [OpenAI](https://developers.openai.com/api/docs/guides/structured-outputs) and [Azure OpenAI](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/api-version-lifecycle) | Set a version-specific model or deployment and exact v1 chat route. The candidate requests strict output and disables store. | Optional and disabled. Deployment name versus returned model ID, supported schema subset, policy retention and token metering need live verification. |
| [OpenRouter](https://openrouter.ai/docs/guides/routing/provider-selection) | One allowed upstream, no fallbacks, require parameters and request data collection denial and zero retention. | Disabled. Enforce the actual processing location, routing and retention by policy and observed evidence. |
| Additional providers | Implement PlanningProvider and a separately approved transport. | Require the same independent SQL, identity, privacy, recovery, performance and rollback gates. |

Example of an offline qualification profile, using placeholders only. Keep policy entries in a separately reviewed deployment manifest. A user request cannot authorize its own profile.

```python
profile = Profile(kind="compatible", endpoint="https://127.0.0.1:8443/v1/chat/completions",
                  model="approved-model", credential_ref="ref:lab", trust_ref="ref:lab-ca")
adapter = ChatAdapter(profile, trusted_policy)
```

Policy defaults to an empty allowlist. External endpoints require explicit egress and projected-context approval as well as exact profile membership. The offline adapters deliberately contain no network client. For P05, resolve secrets only inside the controlled transport, validate server identity, pin destination and egress, reject redirects, enforce a total timeout, authenticate every request, and verify response correlation and token accounting. Never put secrets, database credentials, traces or raw results in configuration or provider logs. Configuration alone cannot enable a cloud path. A failed provider requires a reviewed rollback, never an automatic retry.

## Quality and release

The historical sixth assessment returned 39 correct numeric answers, 30 unnecessary clarifications and one correct currency refusal. Of the 30, 14 originated at the model boundary and 16 at local validation. Prioritize E03–E08, E15 and E17 using renamed synthetic controls, including alias collisions, measure changes with filters, calendar qualifiers, missing operands and permission withdrawal. Preserve the original evaluator separately. No training on held-out questions. Inspect [the joint evidence](../parallel/mac/handoffs/K36.md) before authorizing a new run.

![Pilot and production gates](../diagrams/AnalyticsRelease.svg)

Follow [the release checklist](../planning/analytics/Production.csv) and [the operating guide](../planning/analytics/README.md). Reuse the earlier pilot evidence within scope. K35 needs an independent clean target. K36 and R14 need paired live testing. R15, K37 and the target-site decision remain open. Neither code review nor an optional provider evaluation closes these gates.
