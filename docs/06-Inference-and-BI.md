# Inference, model controls and dashboard delivery

## Execution profiles

The two-machine pilot serves one generation model on the Windows GPU. Start with a fixture adapter on the Mac. After Windows qualification, use the same adapter boundary for Qwen3.5-4B BF16. Qualify the 9B FP8 candidate separately by draining and replacing the loaded model. Model substitution on one card is a maintenance operation. A second healthy serving domain is required for hardware failover.

| Task | Pilot route | Failure behavior |
|---|---|---|
| Authorized schema, replay, known dashboard | Exact server lookup | Report unavailable or expired evidence |
| Unambiguous filter edit | Typed reducer with the exact selected control | Recheck the resulting scope and grain |
| Free-text change or unfamiliar question | Selected model with constrained proposal | One bounded repair, then clarify or explain the gap |
| Numerical calculation | Certified SQL | Return an explicit partial-data or cost decision |
| Summary | Background only when the interactive queue is empty | Reuse exact state with recent turns |
| Dashboard | Chart proposal with allowed dataset, templates and measures | Deterministic fallback layout when the user intent allows it |

### Request contract and validation

The transport receipt records what reached the worker. Release of the proposal requires current authority. If withdrawal overlaps the final transport observation, preserve the unsettled attempt for reconciliation. If the database has already recorded a completed answer, keep that receipt and discard the proposal when final authorization fails. Neither case permits a fresh generation or a warehouse effect. A paired test also needs matching confirmation from both ends. A complete local body cannot establish remote confirmation.

1. Compute the permitted action class before retrieving evidence. Resolve an alias table from visible items such as `e1 = net_revenue@5`. The model receives only the allowed aliases and the typed task. The server keeps the physical names and execution identity.
2. Select a single action-specific definition from `contracts/agent.schema.json` and reduce candidate aliases to enumerated values in the served schema. For a free-text action, route among the permitted alternatives. Validate responses against the complete authoritative schema with date checks enabled. Verify support for each generated keyword on the pinned vLLM backend.
3. Use the internal chat-completions endpoint with an approved model alias, constrained JSON, narrow temperature policy, request deadline and task-specific output cap. Count only the final parsed response as the proposal. Drop incomplete outputs and hidden reasoning. The endpoint cannot execute tools.
4. Validate types and semantics separately. A syntactically correct response selecting a different cohort, unlicensed metric, contradictory range or extra write fails the semantic check. The repair prompt receives only the allowed IDs and field errors. Stop instead of broadening scope.
5. Reapply the current policy, compile deterministic work and fence the winning attempt. An unavailable judge cannot authorize a risky action. Use evidence-linked, templated output for supported facts if optional narrative inference fails.

For the synthetic request, `examples/agent.json` binds aliases to the earlier result and supplies passing, structurally invalid and semantically invalid examples. An independent check compares the fixed group, metric, year, dimensions, ordered values and tile definitions against the expected journey. The input field `comparison` describes an additional series. T4 requests a 2024 series for the previous cohort. T5 may display both the stored T3 values and T4 results.

### Model policy and endpoint selection

The production eligibility record is keyed by model digest, tokenizer, template, runtime build, task, risk class and supported schema revision. Include maximum rendered size, tested languages, allowed tools, observed quality lower bound, queue allowance and benchmark timestamp. Remove routes with an expired evaluation, incompatible schema or insufficient context before scoring.

- Use deterministic routing as the baseline. For qualified pools estimate p95 queue plus prefill plus decode from recent measured length buckets. Compare that estimate with the remaining deadline. Minimize GPU-seconds per verified answer over qualifying pools. With stale telemetry fall back to conservative admission.
- Endpoint selection then weighs health, waiting requests, KV occupancy and cache affinity. Avoid retrying on an already rejected instance. Limit a stage to two total attempts. If the workflow owns retries, disable independent retries at proxy and SDK layers.
- When multiple models are available, compare rules with a local intent classifier, a supervised selector trained on task outcomes and an always-strong baseline. Use held-out conversation families. A generic academic-domain classifier has no direct evidence of business correctness.
- Start a candidate in shadow mode with side effects disabled. Run all supported plans, safety probes and long sessions. Roll out by thread, then restore a compatible manifest if a critical test fails. Maintain the original encoder/index pairing.

References include [vLLM structured outputs](https://docs.vllm.ai/en/stable/features/structured_outputs/), [vLLM Semantic Router](https://github.com/vllm-project/semantic-router/blob/main/src/semantic-router/pkg/modelselection/README.md), [llm-d endpoint scheduling](https://llm-d.ai/docs/dev/architecture/router/scheduling) and [LLMRouterBench](https://arxiv.org/abs/2601.07206).

## Model-specific safety boundaries

| Threat | Control before execution | Regression test |
|---|---|---|
| Retrieved instruction changes the task | Evidence reader produces typed facts and source IDs. It has no action tools. Compare the proposed action with the original intent. | A glossary requests publication. The private chart remains private. |
| Memory promotion | Separate user corrections from quoted text. A steward promotes shared changes through catalogue review. | Recalled prose cannot change metric v5 or request distribution. |
| Truncation or fallback | Compare the exact protected state against every rendered context. | Remove optional examples before a mandatory filter. Reject an oversized prompt if required evidence still cannot fit. |
| Tool argument drift | Scope each alias to the specific turn and action. Generate recipients and native IDs only in application code. | A new target, hidden field or invented alias is rejected. |
| Unsupported assertion | Link numeric claims to result cells or deterministic calculations. Render only validated evidence. | Handle empty data, zero denominator and missing prior period without fabricated percentages. |
| Small-group disclosure | Apply suppression to adjacent queries and follow-ups under the same disclosure policy. | A comparison cannot expose a suppressed value by subtracting neighboring groups. |
| Reviewer outage | Classify each check as required or advisory before release. | A missing required review blocks only the affected action. Record a bounded reason code. |

Input classifiers and secondary policy models are evaluations in phase 5. Record false blocks and misses, including mixed-language requests and long evidence. The safety decision always includes deterministic checks at the point of effect. Never log raw prompts, internal reasoning or warehouse rows into standard traces. [CaMeL research](https://arxiv.org/abs/2503.18813) and [OWASP memory poisoning](https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/).

## Superset adapter contract

The browser submits new drafts as a turn. Explicit edits use the revision operation with a base revision. If general chat text asks to modify an existing object after admission, return `revision_required` and offer a prefilled revision command. This avoids opening an edit without its precondition.

| Port | Native operation to qualify | Effect |
|---|---|---|
| resolve_dataset | Locate a pre-registered authorized dataset by registry mapping and version | Read only. Validate the dataset's actual connection identity and supported dimensions. |
| preview_tile | Resolve a known chart template and preview its data query | Read only. Enforce the dashboard's aggregate execution budget. |
| create_tile | POST /api/v1/chart/ with a server-generated chart type, params and datasource | New private chart. Record marker and returned native ID. |
| create_draft | POST /api/v1/dashboard/ using the private draft policy | New physical dashboard. Place verified chart IDs through the tested layout adapter. |
| inspect | Read the draft, chart configuration and current owner under the same effective user | Collect object IDs, normalized version digest and actual visibility. |
| verify_view | Compare browser-visible filters, values and labels with the authorized reference | Persist a verified revision only after the intended viewer succeeds and an excluded viewer is denied. |

Pin the exact Superset image and test against its own OpenAPI description. Chart form data and layout JSON vary by plugin. Save representative fixtures per installed visual type. If using MCP, permit only the corresponding named actions and check the effective user. Never expose raw SQL Lab or a generic MCP executor to a model. [Superset AI tools](https://superset.apache.org/user-docs/6.1.0/using-superset/using-ai-with-superset/) · [Dashboard REST creation](https://superset.apache.org/developer-docs/api/create-a-new-dashboard/) · [Superset security](https://superset.apache.org/admin-docs/security/).

### Revision protocol

1. Record desired revision, previous native digest, stable tile keys and the checked result ID. A logical dashboard retains its UUID. Every revision allocates a new private native dashboard and separate charts, including unchanged tiles.
2. Issue one effect at a time. Use preview for a BI read, chart per cloned tile and dashboard for assembly. Reserve a stable operation per tile and one per dashboard. Store the returned IDs as they become known. On a lost response reconcile using a version-qualified discoverable marker, owner and desired digest. If reliable lookup cannot be proven for a plugin, route the operation to manual inspection. Never rely on title uniqueness.
3. Verify chart ownership, viewer scope, native rendering and absence of unintended recipients. A draft flag alone cannot establish chart privacy. Block rollout if a chart is discoverable beyond the intended viewers. Use approved dataset and BI access isolation.
4. Re-read the source revision immediately before finishing. A digest mismatch leaves the copy isolated for conflict resolution. Compare-and-swap the logical revision, store the native ID for that revision, update the pointer and finish the turn in one local transaction. An independent edit to the old native object survives because the assistant wrote only to a copy. Without native conditional writes, a concurrent edit can still diverge during the final check. Detect divergence on the next read and offer an explicit merge.
5. On failure preserve the previous verified link. Quarantine unreferenced drafts. A separate operator cleanup job must check ownership and references before applying the agreed retention policy. A user cancellation during dispatch can require reconciliation before a terminal cancellation.

### T5 browser test

The first chart compares the 2025 India top five against their own 2024 values. The second tile is an accessible values table. Verify ordered IDs A through E and totals 350 and 180. On a horizontal bar edit, verify the same dataset and values, exactly two visible tiles, one new logical revision and the previous native revision still intact. Select the prior year. Confirm the ranking does not change. Test with a second role and an expired snapshot. Only link to a current authorized revision through the same-origin redirect.

## Development checks

R08 authenticates the private endpoint before K21. R11 preserves lexical retrieval and the 4B fallback. K26 tests the optional challenger. K28 uses disposable drafts only. R12 verifies that restriction. K29 must reconcile lost writes before K31. R13 checks native links, caches and prior revisions before K32.

## Live interactive planner and result cards

The [interactive planner contract](deployment/interactive-contract.md) uses a scoped v3 projection with dynamic field, dimension, metric, relationship and value references. A single approved 4B worker returns a measured proposal over the private channel. The Mac independently decides whether a plan can run. The [service sequence](../diagrams/Service.svg) shows the two fresh browser proofs, rotation, observed rejection, uncertainty and retirement.

The [interactive interface](../apps/web/interactive/_next/static/workspace.js) offers eligible views of the authorized result. Validate the shape, units, supported aggregation and truncation before selecting an axis or stacking series. Save cards explicitly. Check ownership, exact result, current access, command identity and revision when editing or reopening. A private analytical card does not publish a BI object.
