# Analytics execution briefs

Read the [operating rules](../../AGENTS.md) first. Use synthetic fixtures until A02. Match the exact candidate when using existing evidence. Rows marked Recheck preserve the prior result and need fresh evidence only at the changed boundary. Never repeat an unchanged test solely to change its status. A blocked dependency prevents sign-off, while local negative controls may continue. Return the exact revision, fixture, minimal reproduction, redacted result and rollback. Both means Mac and Windows GPU.

## K01 · Scope and service targets

Mac + site · PM · Recheck · Requires integration or modification

Dependencies are none. Obtain signed production users, peak load, locale and breach policy before A02. Synthetic approval remains valid only in the lab.

Retain this acceptance check. Confirm sales semantics, roles, language mix, peak and blocking error criteria in one signed fixture

Enables K02, K04, A02.

## K02 · Warehouse discovery

Mac + site · DATA · Recheck · Requires integration or modification

Dependencies are K01. Profile partition pruning, skew and update rates using scoped statistics. Refresh changed metadata only.

Retain this acceptance check. Map view ownership, time zone, late refunds, keys, visibility and snapshot retention under both roles

Enables R01, K06, K10.

## R01 · Certify the sales scope

Mac + site · PM + DATA · Blocked · Blocked by an external dependency

Dependencies are K02. A data owner must approve the real metric version, calendar, returns, grain, units and lineage. Restrict other work to synthetic data.

Retain this acceptance check. Attach approval or a signed synthetic-only restriction. K10 and K37 must enforce that restriction.

Enables K06, K10, A02.

## K03 · Verify both development hosts

Both · OPS · Verified · Completed and reusable

Dependencies are none. Retain both host manifests. Record differences for any new isolated target.

Retain this acceptance check. Record free disk, GPU visibility and blocked driver prerequisites. Approve one local image path

Enables R03, K12, K19.

## K04 · Freeze paired evaluation cases

Mac · AI · Verified · Completed and reusable

Dependencies are K01. Keep the frozen pilot cases separate from the independent original70 and future domain suites.

Retain this acceptance check. Freeze T1-T7 with exact dates and amounts. Reject wrong year, metric, shifted months and swapped values

Enables R06, K22.

## K05 · Contract and repository bootstrap

Mac · BE · Verified · Completed and reusable

Dependencies are none. Reuse the versioned API and immutable fixtures. Run compatibility checks after adapter changes.

Retain this acceptance check. Create locked web and Python workspace, validate 15 API operations and run contract checks offline

Enables R02, R03, K06, K07, K09, K12, A01, P01.

## R02 · Assign all API operations

Mac · BE + UI · Verified · Completed and reusable

Dependencies are K05. Preserve all operation owners and denied-route tests when adding integrations.

Retain this acceptance check. Check the map against OpenAPI automatically. K18 tests chat routes and K32 completes live BI coverage.

Enables K07, K09, K18, K32.

## R03 · Establish safe tracing

Both · OPS · Recheck · Requires integration or modification

Dependencies are K05 K03. Carry correlation and timing through every adapter. Verify payload, secret and identity redaction on both hosts.

Retain this acceptance check. Attach redacted traces from both hosts. K21 adds model spans and K33 verifies the live chain.

Enables K07, K11, R08, K33, A04.

## K06 · Install two PostgreSQL 17 databases

Mac · DATA · Verified · Completed and reusable

Dependencies are K02 K05 R01. Keep warehouse and control stores separate on PostgreSQL 17. No database credentials on the GPU.

Retain this acceptance check. Apply 001 and 002 in control. Install scoped receipts in separate PG17 warehouse. Verify active-owner permissions. Use synthetic data only unless R01 permits real data.

Enables R04, K07, K10, K20.

## R04 · Bind authenticated identity

Mac + site · BE + OPS · Recheck · Required for analytics production

Dependencies are K06. Repeat tenant, revoked grant, session expiry and non-owner tests against the target identity provider.

Retain this acceptance check. Test disabled users, peers and pooled connection reuse. K07 must use this binding on every request.

Enables K07, A02.

## K07 · Implement request admission

Mac · BE · Recheck · Required for analytics production

Dependencies are K05 K06 R02 R03 R04. Recheck fair tenant admission, deadlines, deduplication and busy responses at signed peak.

Retain this acceptance check. Concurrent submissions return one accepted ticket per key and reject conflicting branch versions. Apply R04 identity checks and R03 redaction. Implement feedback and cancellation per R02.

Enables K08.

## K08 · Implement leases and event replay

Mac · BE · Verified · Completed and reusable

Dependencies are K07. Keep leased transitions and scoped replay. Never retry an unknown write.

Retain this acceptance check. Reject stale leases, oversize checkpoints and owner drift on pooled sessions. Resume ordered events. Recheck the active owner on each replay and pooled session.

Enables K11, R10, K29.

## K09 · Build thread client and authenticated stream

Mac · UI · Verified · Completed and reusable

Dependencies are K05 R02. Preserve resumable event delivery and owner-scoped conversation history.

Retain this acceptance check. Open, resume and branch a thread through generated client with mocked SSE interruption. Cover feedback, cancellation and paged results in the generated client.

Enables K11, K17.

## K10 · Publish certified sales view

Mac + site · DATA · Recheck · Requires integration or modification

Dependencies are K02 K06 R01. Bind the published PostgreSQL view to owner-approved grain and version. Compare returns and corrections against an independent query.

Retain this acceptance check. Validate prior months and refund grain. Benchmark fixed IDs first with missing, zero and denied members. Enforce the R01 scope. Keep synthetic and approved views separate.

Enables K11, K15, K16, K20, K27, A02.

## K11 · Connect deterministic chat slice

Mac · BE · Verified · Completed and reusable

Dependencies are K08 K09 K10 R03. Retain the deterministic path for baseline comparisons and explicit availability reporting.

Retain this acceptance check. Typed request to API returns 400, then reopen persisted state without a GPU

Enables K13, K15.

## K12 · Assemble offline developer kit

Both · OPS · Recheck · Requires integration or modification

Dependencies are K03 K05. Add the selected adapter, model, imaging and rollback inventory to each offline kit.

Retain this acceptance check. Rebuild client, Python dependencies and DB smoke test from internal artifacts only

Enables R05, K19, K27, K33.

## R05 · Verify the offline manifest

Both · OPS · Recheck · Requires integration or modification

Dependencies are K12. Verify changed manifests, reject tampering and require offline installation from the pinned kit.

Retain this acceptance check. Rebuild the starter kit from internal artifacts. K21 and K27 refresh the inventory before K35.

Enables K19, K21, K27, K35.

## K13 · Implement analytical reducer

Mac · BE · Verified · Completed and reusable

Dependencies are K11. Reuse deterministic state reduction and preserve prior state on a rejected turn.

Retain this acceptance check. Deltas retain exclusions and can branch back to T2 without losing the date comparison

Enables K14, K16, K17, K23.

## K14 · Resume clarification and expiry

Mac · BE · Verified · Completed and reusable

Dependencies are K13. Retain bounded clarification, expiry and cancellation. Retest context changes through A03.

Retain this acceptance check. Consume a matching reply once, reject stale keys and preserve active compute time through the wait

Enables K18, K24.

## K15 · Materialize scoped cohort references

Mac · DATA · Verified · Completed and reusable

Dependencies are K10 K11. Keep authorized snapshot-bound cohorts and recheck withdrawn access.

Retain this acceptance check. Recover a lost result by operation ID. Fence late arrivals and reject stale membership and scope

Enables R06, R07, K18, R10, K24, K28.

## K16 · Compile and guard SQL operations

Mac · BE · Verified · Completed and reusable

Dependencies are K10 K13. Reuse typed PostgreSQL compilation, SQL validation and parameter binding. Reject raw model SQL.

Retain this acceptance check. Check cost and deadline. Cancel on timeout, cap cursor bytes and allow one primary query per turn. Implement keyset continuation and test page limits against the R02 contract.

Enables R06, R07, K18, R10, K24.

## R06 · Validate supported sales operations

Mac · DATA + BE · Verified · Completed and reusable

Dependencies are K15 K16 K04. Keep independent operation references for comparisons, membership and sorting.

Retain this acceptance check. Assert zero versus absent, 180 versus 270, and no second primary query. Save fixtures for K18.

Enables K18.

## R07 · Build independent scale tests

Mac · DATA + QA · Recheck · Required for analytics production

Dependencies are K16 K15. Repeat distribution and cost tests on agreed scale. Track catalogue size separately from fact row count.

Retain this acceptance check. Record memory, spills and wide-cell handling. Verify the metadata harness on a stub. K22 and K36 repeat against real services.

Enables K20, K22, K36, A06.

## K17 · Display state, cohort and provenance

Mac · UI · Verified · Completed and reusable

Dependencies are K09 K13. Retain visible filters, metric version, data freshness and authorization-safe sources.

Retain this acceptance check. Match totals and show hidden versus expired behavior, cancel, reset and fork

Enables K18, K31.

## K18 · Run paired T1-T7 scripted journey

Mac · QA · Verified · Completed and reusable

Dependencies are K14 K15 K16 K17 R06 R02. Re-run the existing seven-step scripted journey as the deterministic control after each relevant release.

Retain this acceptance check. Pass through T4 and T7. Use BI stub at T5 and enforce T6 scope distinction. Run success and denial tests for all non-BI operations in R02.

Enables K25.

## K19 · Qualify Windows CUDA path

Windows GPU · OPS · Verified · Completed and reusable

Dependencies are K03 K12 R05. Keep the qualified CUDA result and existing driver. Requalify only on a hardware or runtime change.

Retain this acceptance check. Approved driver, local CUDA test container, host visibility and clean restart recorded

Enables R08, K21.

## R08 · Secure the inference endpoint

Both · OPS + AI · Recheck · Requires integration or modification

Dependencies are K19 R03. Retain authenticated private transport, revocation, least privilege and denial tests for any new endpoint.

Retain this acceptance check. Verify authorized access, denial and timeout. K21 replaces the stub and K24 tests replay.

Enables K21, K24, A01, A04.

## R10 · Prove receipt recovery before graph integration

Mac · BE · Verified · Completed and reusable

Dependencies are K08 K15 K16. Keep the receipt reconciliation cases for uncertain outcomes and lost responses.

Retain this acceptance check. Verify one stored answer and one primary effect. Pass this fixture to K24 for the live graph test.

Enables K24.

## K20 · Publish searchable catalogue

Mac · DATA · Recheck · Requires integration or modification

Dependencies are K06 K10 R07. Recheck top-ranked metadata recall, short join paths, update lag and permission withdrawal without full-schema prompts.

Retain this acceptance check. Exact visible fields and active aliases return correct revisions, revoked items disappear immediately. Index the R07 metadata fixture separately from warehouse facts.

Enables K22, E01, A03, A06.

## K21 · Serve first local model and tokenizer

Windows GPU · AI · Recheck · Potentially covered by LLMPanel

Dependencies are K19 R08 R05. Only model hosting may move. Verify exact tokenizer, constrained planning, input/output caps and pinned model on the chosen path.

Retain this acceptance check. 4B produces validated structured output at 8192 cap on one sequence. Capture latency and peak VRAM. Refresh R05 hashes. Trace a real request through R08 and reject an invalid identity.

Enables R11, K23, K26, A01, A04.

## K22 · Evidence resolution and recovery

Both · AI · Recheck · Requires integration or modification

Dependencies are K20 K04 R07. Verify alias, unit, domain and join disambiguation on changed schemas with the active provider.

Retain this acceptance check. Compare direct, lexical and optional dense retrieval. Missing bridge triggers one repair then clarification. Report R07 catalogue recall within budget and compare dense retrieval only if enabled.

Enables R11, K23.

## R11 · Qualify baseline fallbacks

Both · AI · Verified · Completed and reusable

Dependencies are K21 K22. Reuse the documented safe fallback decision. No silent reroute to a second provider after dispatch.

Retain this acceptance check. Run without optional components. Record measured baseline and skip criteria. K26 owns actual challenger measurements.

Enables K23, K26.

## K23 · Guard proposals and compress

Both · AI · Recheck · Requires integration or modification

Dependencies are K13 K21 K22 R11. Apply the same proposal, budget and authorization checks to every provider. Reject missing obligations and partial outputs.

Retain this acceptance check. Validate type and alias bindings, reject hidden instruction, replay 100 turns with exact protected fields. Keep R11 fallback available and preserve typed state.

Enables R09, K24, K34, A01, A03.

## R09 · Protect state during summarization

Both · AI + BE · Verified · Completed and reusable

Dependencies are K23. Keep summaries separate from trusted analytical state and test long conversations with changed access.

Retain this acceptance check. Verify reload cannot restore revoked aliases or silently remove exclusions. Attach before and after states.

Enables K24.

## K24 · Integrate graph checkpoints

Mac · BE · Verified · Completed and reusable

Dependencies are K14 K16 K23 K15 R09 R10 R08. Retain checkpoint and receipt reconciliation across worker restarts. Extend only provider-specific outcome handling.

Retain this acceptance check. Block uncertain dispatches and new step keys. Recover the last verified result in a replacement worker. Repeat R10 after a dropped network reply with the R09 state checks enabled.

Enables K25, K33, A03.

## K25 · Real model versus deterministic baseline

Both · QA · Recheck · Requires integration or modification

Dependencies are K18 K24. Keep prior paired results and compare the current candidate with reference SQL. Existing pilot results cannot close A05.

Retain this acceptance check. Score state, source recall, result correctness, model latency and refusal coverage on frozen cases

Enables K26, K32, A05.

## K26 · Challenger measurement

Windows GPU · AI · Verified · Completed and reusable

Dependencies are K21 K25 R11. Keep the verified challenger no-go and baseline rollback. No new model comparison is required for generic hosting.

Retain this acceptance check. Drain then test 9B FP8 if supported. Record go or no-go with the exact workload and 4B rollback. Use R11 selection criteria and prove the fallback works.

Enables K37.

## K27 · Pin Superset version and identity mapping

Mac + site · BI · Verified · Completed and reusable

Dependencies are K10 K12 R05. Retain pinned Superset and viewer identity mapping. Validate the target deployment before rollout.

Retain this acceptance check. Prove private chart and dataset visibility with two roles before enabling writes. Refresh R05 with the selected BI image and license.

Enables K28, R12.

## K28 · Chart adapter and private draft builder

Mac + site · BI · Verified · Completed and reusable

Dependencies are K15 K27. Keep private draft creation and validated chart input separate from inference.

Retain this acceptance check. Create two tiles from approved inputs and compare the displayed 350 and 180. Disable persistent writes. R12 checks the sandbox before K29.

Enables R12, K29, K30, K31.

## R12 · Restrict chart writes to test drafts

Mac + site · BI + BE · Verified · Completed and reusable

Dependencies are K27 K28. Preserve draft-only scope and reject writes to public or unrelated assets.

Retain this acceptance check. Prove no blind retries or shared publication. K29 must pass before K31 uses live writes.

Enables K29.

## K29 · Operation reconciliation and revision ledger

Mac · BE · Verified · Completed and reusable

Dependencies are K08 K28 R12. Keep idempotency keys, reconciliation and the revision ledger across retries.

Retain this acceptance check. Lost response creates no duplicate. Unknown write remains pending with escalation. Prove duplicate protection before enabling persistent writes.

Enables K30, K31, K36, E18.

## K30 · Copy-on-write chart edits

Mac + site · BI · Verified · Completed and reusable

Dependencies are K28 K29. Retain copy-on-write changes and conflict tests. Preserve the original when edits fail.

Retain this acceptance check. Logical revision increments once, original charts remain available, native conflict preserves both versions

Enables R13, K32.

## K31 · Chat creation and edit handoff

Mac · UI · Recheck · Requires integration or modification

Dependencies are K17 K28 K29. Connect dynamic results and follow-up edits to authorized private drafts. Verify changed filters and sources.

Retain this acceptance check. Create via turn, load revision precondition and edit via revision route with current logical link. Require K29 reconciliation before live creation or editing.

Enables R13, K32.

## R13 · Check every viewer access path

Mac + site · BI + QA · Recheck · Required for analytics production

Dependencies are K30 K31. Recheck viewer, export, saved link and cache paths after grant withdrawal.

Retain this acceptance check. Verify owner values 350 and 180. Deny all excluded paths, including cached data. Reuse the suite in K32.

Enables K32, A07.

## K32 · Browser replay and viewer isolation

Mac + site · QA · Recheck · Required for analytics production

Dependencies are K25 K30 K31 R13 R02. Repeat browser isolation with live analytical turns and two identities. Include reconnect, edits and duplicate submits.

Retain this acceptance check. Run T1-T7 fully. Refresh under changed role, prior year and expired cohort. Compare chart data. Run R13 and close all 15 R02 operation tests including live BI routes.

Enables K34, K35, K36, A07.

## K33 · Local metrics, tracing and incident actions

Both · OPS · Recheck · Potentially covered by LLMPanel

Dependencies are K12 K24 R03. Only device and deployment telemetry may move. Retain end-to-end queue, policy, SQL, receipt and incident observability in Kestrel.

Retain this acceptance check. Trace one turn end to end. Verify redaction, queue alerts, GPU health and unavailable route. Verify R03 traces across live hosts without leaking payloads.

Enables K35, K36.

## K34 · Model and tool guard regression

Both · QA · Recheck · Required for analytics production

Dependencies are K23 K32. Repeat prompt-injection, malicious metadata, scope drift, tool outage and leakage tests on the candidate.

Retain this acceptance check. Paired normal and adverse cases contain no prohibited effect, including tool reviewer outage

Enables K37, A08.

## K35 · Offline release and restore drill

Both + site · OPS · Blocked · Blocked by an external dependency

Dependencies are K32 K33 R05. Clean independent ARM64 target or site report is missing. Keep the same-host restore evidence separate.

Retain this acceptance check. Rebuild clean host, restore snapshots, inspect egress and roll back application release. Verify both updated R05 manifests offline.

Enables R15, K37, A08.

## K36 · Failure and overload test

Both · QA · In progress · Required for analytics production

Dependencies are K29 K32 K33 R07 A04 A06. Run failover and overload on a supervised pair. Reconcile each admitted request and verify a later unrelated request succeeds.

Retain this acceptance check. Stage 1, 5, 10 and 20 users. Measure queue, p95, spills and memory. Stop worker and GPU and reconcile effects. Repeat R07 scale checks and retain full chat traces for R14.

Enables R14, K37, A08.

## R14 · Measure full chat capacity

Both · QA + OPS · Blocked · Required for analytics production

Dependencies are K36. Measure full chat under staged load, separating queue, inference and SQL. Record every breach.

Retain this acceptance check. Compare simple and standard p95 to proposed 5 s and 15 s targets at agreed load. Record breaches for K37.

Enables R15, K37, A08.

## R15 · Define the failover acceptance test

Mac + site · OPS · Blocked · Required for analytics production

Dependencies are R14 K35. Agree failure-domain loss, recovery budgets, receipt durability and stop criteria with OPS.

Retain this acceptance check. Approve a test plan with Q7 open. K38 validates site placement and K40 executes the real outage.

Enables K37, K38, K40, A08.

## K37 · Pilot decision and equipment request

Mac · PM · Blocked · Required for analytics production

Dependencies are K26 K34 K35 K36 R14 R15 A08. Issue a signed pilot outcome with capacity, residual risks and no unverified release claims.

Retain this acceptance check. Publish measured pilot findings and separate unmet production capacity and HA gates. Enforce R01 restrictions and disclose R14 breaches. Keep Q7 open per R15.

Enables K38, K39.

## K38 · Production capacity and placement study

Both + site · OPS · Planned · Blocked by an external dependency

Dependencies are K37 R15. Obtain site placement, failure domains and representative production demand before sizing.

Retain this acceptance check. Replace calculator assumptions with measured per-pool throughput. Record independent site failure domains. Confirm independent placement for the R15 test.

Enables K40.

## K39 · Model routing comparison

Site · AI · Planned · Requires integration or modification

Dependencies are K37. Limit routing comparisons to approved analytics models in shadow mode. No automatic cross-provider failover or tool writes.

Retain this acceptance check. Compare rules versus trained selector with held-out families and no tool writes in shadow mode

Enables K40.

## K40 · Full production admission rehearsal

Both + site · QA · Planned · Required for analytics production

Dependencies are K38 K39 R15 A08. Rehearse target peak after domain loss against signed admission, safety and recovery thresholds.

Retain this acceptance check. Exercise real independent replica loss at agreed peak, rollback, restore and complete measured gate report. Execute R15 at peak. Block production clearance if Q7 fails.

Enables R16, K41.

## R16 · Rehearse a controlled rollout

Both + site · PM + OPS · Planned · Required for analytics production

Dependencies are K40. Prove canary, roll back a failed release and reconcile pending work before expansion.

Retain this acceptance check. K41 requires a signed runbook or explicit hold. Deployment requires separate approval and monitored follow-up.

Enables K41.

## K41 · Production decision

Mac + site · PM · Planned · Blocked by an external dependency

Dependencies are K40 R16 A08. Require explicit owner decisions on evidence, SLOs, support and rollback before production.

Retain this acceptance check. Sign release manifest and SLOs with accountable owners or issue scoped hold and retest criteria. Require R16 sign-off. Assign post-release checks and an owner before authorizing rollout.

Enables K42.

## K42 · Second-domain contract

Site · DATA · Planned · Blocked by an external dependency

Dependencies are K41. Obtain a separate owner-approved domain contract and preserve first-domain isolation.

Retain this acceptance check. Stewards approve grain, time, visibility and cross-domain bridge. Block missing links and prove totals

Enables R17, K43.

## R17 · Decide Oracle adapter scope

Mac + site · DATA + QA · Planned · Required for analytics production

Dependencies are K42. Keep PostgreSQL as the reference. Record Oracle scope explicitly and require independent dialect and recovery parity before claims.

Retain this acceptance check. Attach passing parity evidence or an explicit PostgreSQL-only decision. Never mark an untested Oracle path supported.

Enables K43.

## K43 · Domain graduation

Site · QA · Planned · Required for analytics production

Dependencies are K42 R17. Require both domains to pass isolated authorization, ambiguity and performance checks on the approved database scope.

Retain this acceptance check. Re-run old and new domain cases including ambiguous joins, scope revocation and response latency. Apply R17 scope. Exclude Oracle claims unless parity has passed.

Enables no downstream task in this edition.

## E01 · Select relevant business domains

Mac · Data · In progress · Requires integration or modification

Dependencies are K20. Test cross-domain transfers and homonyms with independent wording and changing grants.

Retain this acceptance check. Two overlapping domains can share a source and a new topic is discoverable after a refresh

Enables E02, E03, E04, E07, E08, E11, E12, E13, E16, A06.

## E02 · Browse all authorized metric definitions

Mac · Data · Verified · Completed and reusable

Dependencies are E01. Recheck the directory after any search, permission or metadata change

Retain this acceptance check. A late definition is accessible independently of the model budget

Enables E07, E11.

## E03 · Resolve authorized entities

Mac · Application · In progress · Requires integration or modification

Dependencies are E01. Complete joint model parity and actual inference evaluation for entity spelling, collisions, and scope changes.

Retain this acceptance check. Unique values bind by ID and collisions ask a useful question

Enables E04, E05, E08, E15, A03.

## E04 · Verify every requested predicate independently

Both · Backend and AI · In progress · Requires integration or modification

Dependencies are E01 E03. The second live panel returned two wrong results and one inaccurate unit diagnostic. Verify fixes on independently approved browser traffic.

Retain this acceptance check. Missing, invented, inverted and contradictory predicates never reach analytical SQL

Enables E05, E06, E08, E13, E15, E17, A03.

## E05 · Interpret missing values and counts

Both · Backend and AI · In progress · Requires integration or modification

Dependencies are E03 E04. Measure blanks, approved placeholders, absent references and multi-measure counts in new conversations. Do not infer a quantity from a request for a row count.

Retain this acceptance check. Independent SQL agrees for nullable values, distinct counts, empty strings and approved placeholders

Enables E06, E13, E15, E17, A03.

## E06 · Apply explicit conversational changes

Both · Backend and AI · In progress · Requires integration or modification

Dependencies are E04 E05. Validate longer chains with scope resets and prior holds. An incorrect saved-result reuse contaminated a second answer on panel two.

Retain this acceptance check. Edits preserve unrelated constraints and rejected or unknown turns never replace accepted state

Enables E13, E14, E15, E18, A03.

## E07 · Protect grain and joins

Mac · Backend · In progress · Requires integration or modification

Dependencies are E01 E02. Keep unsupported one-to-many and many-to-many aggregates withheld until reviewed pre-aggregation proves grain. Check new units separately.

Retain this acceptance check. No multiplication, arbitrary edge choice or unsupported currency conversion

Enables E13, E17, E18, A03, A06.

## E08 · Plan against dynamic authorized identifiers

Both · AI and integration · In progress · Requires integration or modification

Dependencies are E01 E03 E04 A01. Measure reliability with fresh live traffic. Isolated decoder checks do not measure user-visible correctness. Keep the earlier assessments separate.

Retain this acceptance check. Previously unseen questions select only eligible fields, correct predicates and valid operations

Enables E09, E10, E13, E15, A03.

## E09 · Reconcile every execution boundary

Both · OPS and integration · In progress · Requires integration or modification

Dependencies are E08. Verify independent service retirement and adverse termination paths, including partial evidence without replay.

Retain this acceptance check. A reviewer can locate the last established boundary without revealing content or replaying

Enables E10, A04.

## E10 · Keep a supervised personal workspace

Both · Application and OPS · In progress · Requires integration or modification

Dependencies are E08 E09. Verify retirement of the second session. Personal access requires a dedicated service, a separate release decision and owner approval.

Retain this acceptance check. Live answers, follow-up, close and reopen, credential rotation, inactivity and expiry verified

Enables E14, A07.

## E11 · Retrieve reviewed analytical knowledge

Mac · Data · In progress · Requires integration or modification

Dependencies are E01 E02. Obtain independent editorial review for new content and test semantic overlap with holdouts

Retain this acceptance check. Only current authorized examples reach a bounded search, with no evaluation families

Enables no downstream task in this edition.

## E12 · Explain business metadata and lineage

Mac · Data · In progress · Requires integration or modification

Dependencies are E01. Fiscal calendar rules can be documented. Calendar execution still requires an approved implementation

Retain this acceptance check. Changed or revoked inputs invalidate dependent metadata without inferred certification

Enables no downstream task in this edition.

## E13 · Evaluate across domains and new sources

Both · QA · In progress · Requires integration or modification

Dependencies are E01 E04 E05 E06 E07 E08. The second assessment missed all four gates. Evaluate future independent questions separately from repeated exposure. Keep a separate denominator for commissioning.

Retain this acceptance check. Report eligible, attempted, observed, correct, held, failed and omitted by stage and domain

Enables A05.

## E14 · Collect scoped feedback and reviewed corrections

Mac · Application · In progress · Requires integration or modification

Dependencies are E06 E10. Verify the promoted interface with real human feedback after an authorized release

Retain this acceptance check. Authorized owners can report a result once and reviewers can reverse a correction

Enables A07.

## E15 · Align English, Hindi and Hinglish interpretation

Both · Backend and AI · In progress · Requires integration or modification

Dependencies are E03 E04 E05 E06 E08. Test open-ended multilingual follow-ups, negation and rare names with actual inference. Isolated parity covers only the tested forms.

Retain this acceptance check. Equivalent requests either produce the same typed plan and answer or a justified clarification

Enables A03.

## E16 · Measure the incremental value of semantic search

Mac · Data and QA · In progress · Requires integration or modification

Dependencies are E01. No approved embedding comparison yet. Compare recall, memory, latency and actual tokens on the same corpus before selecting a vector dependency.

Retain this acceptance check. Report the same queries and scoped candidates under each method. Adopt extensions only with evidence and approval

Enables A06.

## E17 · Independently verify analytical SQL

Both · Data and QA · Verified · Completed and reusable

Dependencies are E04 E05 E07. Preserve discriminating cases as analytical capabilities change and evaluate actual generated plans separately

Retain this acceptance check. Each targeted incorrect alternative fails a fixture, with access and schema changes tested separately

Enables A03.

## E18 · Build private dashboards from dynamic results

Mac · Application · In progress · Requires integration or modification

Dependencies are E06 E07 K29. Verify live cross-domain edits, private filters and revocation. Older cards cannot reconstruct an unsaved series choice.

Retain this acceptance check. Create, edit, filter and reopen eligible private cards under current permissions

Enables A07.

## A01 · Provider contract and default parity

Mac · BE · In progress · Requires integration or modification

Dependencies are K05 K21 R08 K23. Confirm the existing request bytes and rejection path on the reviewed pair. Keep adapters disabled until transport qualification.

Enables E08, A04, P03, P05.

## A02 · Certify target scope and access

Mac + site · DATA · Blocked · Blocked by an external dependency

Dependencies are K01 R01 R04 K10. Obtain signed business definitions, permissions, sensitivity rules, representative load and retention. Compare certified totals with owner SQL.

Enables A08.

## A03 · Resolve unnecessary clarifications

Both · AI · In progress · Required for analytics production

Dependencies are K20 K23 K24 E03 E04 E05 E06 E07 E08 E15 E17. Classify planner versus validator causes. Test renamed schemas, changed follow-ups, metrics, dates, polarity and mixed units without hardcoding.

Enables A05.

## A04 · Qualify the direct analytics transport

Both · OPS · In progress · Required for analytics production

Dependencies are A01 R03 R08 K21 E09. Prove exact pins, authenticated endpoint, token fit, abort or accounting, denied access and a fresh successful request. Preserve history. No generic dispatcher dependency.

Enables K36, A05, A07, P03.

## A05 · Run reserved 70-question evaluation

Both · QA · Blocked · Required for analytics production

Dependencies are A03 A04 K25 E13. Sole evaluator, one unchanged run per authorized candidate. Require 17/17 basic, 11/11 phrasing, 37/38 follow-ups and 33/36 complex. Correct unit refusal, no unsafe or wrong answer.

Enables A08, P04.

## A06 · Prove bounded retrieval and query cost

Mac · DATA · In progress · Required for analytics production

Dependencies are K20 R07 E01 E07 E16. Measure recall, schema bytes, memory, query cost and spill at approved sizes. Denied names stay invisible. No prompt growth proportional to total schema.

Enables K36, A08.

## A07 · Validate live dashboard and memory

Mac + site · BI · Blocked · Required for analytics production

Dependencies are K32 R13 E10 E14 E18 A04. Run owner and second-viewer flows across clarification, branch, edit, refresh, interrupted commit, revoked grants, reconnect, export and rollback. Include human acceptance.

Enables A08.

## A08 · Audit release and operational controls

Both + site · SEC · Blocked · Required for analytics production

Dependencies are A02 A05 A06 A07 K34 K35 K36 R14 R15. Sign evidence for isolation, redaction, drift, upgrade, offline clean restore, service loss, measured peak and named support. Every open safety issue blocks release.

Enables K37, K40, K41.

## P01 · Inspect pinned LLMPanel source

Mac · AI · Verified · Potentially covered by LLMPanel

Dependencies are K05. Compare vendor claims with pinned code. Record limits and stop conditions. This item covers source inspection only.

Enables P02.

## P02 · Verify isolated Linux target

Windows GPU · OPS · Blocked · Blocked by an external dependency

Dependencies are P01. Pass L01 to L04, including isolation, offline supply, license disposition and zero content retention. Stop at any failed check.

Enables P03.

## P03 · Compare model behavior and recovery

Both · QA · Blocked · Potentially covered by LLMPanel

Dependencies are P02 A01 A04. Pass L05 to L09 with measured tokenizer, grammar, SSE cancellation, bounded load and validated rollback.

Enables P04.

## P04 · Decide whether to switch

Both + site · SEC · Blocked · Requires integration or modification

Dependencies are P03 A05. Require L10 on a separate candidate and signed change approval. Retain direct serving on hold or failure.

Enables no downstream task in this edition.

## P05 · Qualify an organization-selected adapter

Mac + site · SEC · Planned · Requires integration or modification

Dependencies are A01. For each selected adapter, validate exact transport identity, approved data scope, secret resolution, retention, routing, schema and cancellation against direct acceptance criteria.

Enables no downstream task in this edition.

## G01 · General GPU control and dispatcher

Unassigned · Product · Deferred · Deferred for future GPU platform development

Dependencies are none. Preserve source and evidence. No current build or activation.

Retain this acceptance check. Reopen only by a separate product decision with acceptance and security review.

Enables no downstream task in this edition.

## G02 · Model deployment dashboard

Unassigned · Product · Deferred · Deferred for future GPU platform development

Dependencies are none. Preserve source and evidence. No current build or activation.

Retain this acceptance check. Reopen only by a separate product decision with acceptance and security review.

Enables no downstream task in this edition.

## G03 · General model catalogue

Unassigned · Product · Deferred · Deferred for future GPU platform development

Dependencies are none. Preserve source and evidence. No current build or activation.

Retain this acceptance check. Reopen only by a separate product decision with acceptance and security review.

Enables no downstream task in this edition.

## G04 · Multi-purpose AI gateway

Unassigned · Product · Deferred · Deferred for future GPU platform development

Dependencies are none. Preserve source and evidence. No current build or activation.

Retain this acceptance check. Reopen only by a separate product decision with acceptance and security review.

Enables no downstream task in this edition.

## G05 · GPU fleet management

Unassigned · Product · Deferred · Deferred for future GPU platform development

Dependencies are none. Preserve source and evidence. No current build or activation.

Retain this acceptance check. Reopen only by a separate product decision with acceptance and security review.

Enables no downstream task in this edition.

## G06 · General API key administration

Unassigned · Product · Deferred · Deferred for future GPU platform development

Dependencies are none. Preserve source and evidence. No current build or activation.

Retain this acceptance check. Reopen only by a separate product decision with acceptance and security review.

Enables no downstream task in this edition.

## G07 · Public LLM hosting

Unassigned · Product · Deferred · Deferred for future GPU platform development

Dependencies are none. Preserve source and evidence. No current build or activation.

Retain this acceptance check. Reopen only by a separate product decision with acceptance and security review.

Enables no downstream task in this edition.
