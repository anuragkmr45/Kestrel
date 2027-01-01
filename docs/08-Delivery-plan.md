# Phase-wise implementation plan

The 60 tasks include 52 through pilot acceptance, five for production readiness and three for expansion. All 17 engineering actions are required. The workbook tracks live status. Use the CSV and agent briefs for implementation. Reference checks in 0.3 do not complete application tickets.

## Ownership and execution

Assign K01, K03 and K05 in parallel. Check the decision register before taking dependent work. PM owns product scope, DATA owns data, OPS owns infrastructure, AI owns models, BE owns services, UI owns the client, BI owns dashboards and QA owns verification. For shared work, name a lead and attach evidence from each required environment.

## Phase exits

| Phase | Task IDs in dependency order | Exit evidence |
|---|---|---|
| 0 · Scope and setup | K01 K02 R01 K03 K04 K05 R02 R03 | Approve sales scope, host inventory, API ownership and tracing fixtures. |
| 1 · First working chat | K06 R04 K07 K08 K09 K10 K11 K12 R05 | Reopen INR 400 offline without inference. Prove identity isolation and manifest integrity. |
| 2 · State and SQL | K13 K14 K15 K16 R06 R07 K17 K18 K19 R08 | Distinguish 180 from 270. Exercise large inputs and secure the mock endpoint. |
| 3 · Local inference | R10 K20 K21 K22 R11 K23 R09 K24 K25 K26 | Verify state, receipt replay and measured model fallbacks. |
| 4 · Private dashboards | K27 K28 R12 K29 K30 K31 R13 K32 | Test private writes, lost replies, prior revisions and revoked viewers. |
| 5 · Pilot acceptance | K33 K34 K35 K36 R14 R15 K37 | Decide pilot scope using measured full chat results. Keep Q7 open. |
| 6 · Production readiness | K38 K39 K40 R16 K41 | Prove independent failover, rehearse rollback and record approval or hold. |
| 7 · Domain expansion | K42 R17 K43 | Retest both domains. Require parity only if Oracle is selected. |

## Parallel work and blockers

The critical path runs through signed data contracts, state and ledger implementation, guard and retrieval verification, the dashboard integration and final drills. Start BI identity discovery once the certified view and offline kit exist. Keep UI work active with captured fixtures. Keep real GPU deployment gated by the Windows compatibility check.

- **Driver approval delayed.** Continue with the local fixture generator. Mark structured-output, GPU throughput and real model quality checks pending.
- **Superset isolation unproven.** Keep text analytics and local previews active. Require K29 reconciliation and a two-role test proving privacy of the charts, dataset, cache and dashboard.
- **No warehouse time travel.** Use a controlled expiring cohort snapshot and label its version. A new computation always needs a new identity.
- **No independent GPU host.** The development team can test timeouts, retries and resumption. Production Q7 remains open until measured survival of the largest failure domain.
- **Unknown model quality.** Hold the proposed route, retain deterministic output for eligible cases and collect labelled failures. Fine-tuning is a later experiment.

## Engineering ceremonies and review evidence

| Review | Required artifacts | Decision owner |
|---|---|---|
| Contract review | OpenAPI diff, examples, migration compatibility, threat cases, data type and timezone checks | Backend and data leads |
| Sprint demo | Live journey from a clean branch plus the failed variant. Record release and catalogue UUIDs. | PM and QA |
| AI release | Frozen held-out report, old-versus-new trace comparisons, policy errors and GPU measurements | AI lead and QA |
| Dashboard acceptance | Reference results, tile values, acting identities, ownership, reconciliation proof and screenshots | BI and data owner |
| Production admission | Peak-after-loss evidence, rollback and restoration, network capture, residual incident queue | Operations and accountable product owner |

The rollout starts with a named test group, one domain and a writable private draft scope. Disable affected capabilities on a critical discrepancy. Freeze new work, retain evidence, reconcile side effects, restore the prior compatible release and rerun the failing case. A database restore is a separate recovery decision.

## Definition of done for a code change

1. Trace one user outcome to its requirement, ticket, contract change and named test.
2. Add one success path and one failure or recovery path at the correct boundary. Record expected status, committed data and visible result.
3. Add diagnostic reason codes with a bounded label set. Keep user text, prompts and result data outside routine traces.
4. Rebuild from the internal mirror and confirm old readers still handle the data or document the migration order.
5. Obtain a review independent of the author and attach a tested rollback or reconciliation procedure.

## Linked interactive expansion

Keep [the original backlog](../planning/Backlog.csv) and K/R phase inventory fixed. The separate [engineering register](../planning/Interactive-Engineering.csv) links E01–E18 to [I01–I08](../planning/Interactive.md). The [extension graph](../diagrams/InteractiveDependencies.svg) shows capability inputs. The Mac working tracker mirrors both registers. Return peer results by stable ID. I08 requires human acceptance. K35 remains deferred by owner decision.
