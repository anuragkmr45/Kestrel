Warning: truncated output (original token count: 37011)
Total output lines: 728

# Mac development log

All entries use synthetic inputs on dev/mac. Evidence is indexed by ID in [cases.csv](cases.csv). Times left blank were not measured. Each entry names the implementation commit by its unique subject and the index below records its hash after commit. Raw run output stays under ignored evidence/. The working workbook stays private. The baseline plan and Windows files are unchanged.

## K01 · Scope and service targets

- Mac decision preparation, no dependencies. Codex (Mac) prepared the draft. PM signatory unassigned.
- Added scope.synthetic.json, plan.md, status.json, checks/scope.py, tests/contract/test_scope.py, cases.csv and this log. Checked the proposed India-only example, resource caps and language mix. The wider role is a synthetic counterexample.
- Python 3.12.12 on arm64 macOS 26.5.2. Ran `python -B checks/scope.py`, `python -B -m unittest discover -s tests/contract -v` and `python -B checks/verify.py`. All three test methods and the baseline passed. The proposal admitted the T1 example and rejected an undefined metric, unrestricted population, out-of-role country and attempts to turn it into approval.
- Blocked on named PM sign-off under D01. Neither K02 nor K04 is released. Next independent work is K03 and K05. Rollback is in plan.md.

K01 commit `c52a4a7`.

## K03 · Verify both development hosts

- Both, no predecessors. Codex (Mac) verified the Mac portion. The Windows owner is Codex (GPU), with image approval assigned to Windows OPS.
- Added checks/isolated_pg.py, checks/pg_cancel.py and tests/contract/test_pg_isolation.py. Updated the Mac plan, status, cases and log. The transfer path and rollback are in plan.md. Fetch over restricted Git resolved the common baseline. No Windows handoff was present.
- Same host as K01, native PostgreSQL 17.12 and psycopg 3.3.11. The sandbox denied shared memory on the first run. Retried with local test access. The database scripts then exposed a queue module collision, corrected in the isolated runner. Ran `python -B checks/isolated_pg.py --scale`. Verified 001 to 002 upgrade, rollback smoke, INR 400, monthly zero vs absent, 350, retained 180 vs fresh 270, INR 85 refund regression, disabled/peer denial, one admission, owner-scoped receipt recovery, racing stop, 1/5/10/20 readers over two sessions, cancellation and read-only connection reuse. The cluster shut down.
- The first completed million-fact run measured median fixed-group times of 164.762 ms heap and 0.107 ms indexed vs 487.051 and 349.112 ms aggregating all products. Five measured passes each. Fixed-group plans wrote zero temp blocks vs 5,068 for the baseline. These are warm, synthetic SQL checks only.
- Six unit tests, baseline verification and capacity self-test passed. Pending combined Windows inventory and image-path evidence for R03, K12 and K19. Next independent task K05.

K03 Mac commit `33090b1`. On 2026-12-29 repeated `python -B checks/isolated_pg.py --scale` on the same Mac with 39.0 GiB free. All reference and cancellation tests passed. Median fixed-group heap and indexed queries took 169.407 and 0.141 ms against 474.692 and 348.288 ms for aggregate-first. The server stopped. The peer was still at `8398115`.

## K01 approved synthetic scope

- Mac decision preparation with no predecessors. Anurag Kumar, Project Owner / Acting PM, approved synthetic development in the conversation on 2026-12-29. Transcribed D01 in decisions/D01.md, scope.synthetic.json, planning/Decisions.csv and its SHA256SUMS entry. Updated checks/scope.py, tests/contract/test_scope.py, the Mac plan, cases, status and log.
- On the K03 Mac with Python 3.12.12 ran `python -B checks/scope.py`, `python -B -m unittest discover -s tests/contract -v`, `python -B checks/verify.py` and `python -B checks/capacity.py --self-test`. All eight tests and both baseline checks passed. Expected and observed INR 400 with a negative test for the wrong period, amount, metric, population and scope. Live data and production approval remain disabled.
- This resolves the earlier D01 blocker. Provisional workload only. See plan.md for rollback. K02 and K04 are released. K05 remains independent.

K01 approval commit `8dace5b`.

## K02 Warehouse discovery

- Mac, DATA. Requires K01. Recorded D02 under decisions/, planning/Decisions.csv and SHA256SUMS. Added analytics/sales/{README.md,source.sql,fixture.sql} and checks/discovery.py. Extended checks/isolated_pg.py and Mac plan, cases, log and status.
- Python 3.12.12, PostgreSQL 17.12, arm64. Ran `python -B checks/isolated_pg.py`, `python -B checks/verify.py` and the eight contract tests. Repeated the DB and baseline checks after allowing shorter retention. Passed. INR 400 on the original period and 395 after the late refund. The March business day remained March. The second market was visible to the regional principal alone. Missing identity, wrong tenant, raw access, duplicate events, unsupported currency, null or unknown line, overlong retention, expiry and withdrawal all failed closed.
- Synthetic mapping only. Roll back by discarding the private test cluster. R01 is next. K06 and K10 also require R01. K04 and K05 remain independent.

K02 commit `584d139`.

## K03 coordination and D01–D11

Codex (Mac) reviewed the project owner’s consolidated approval on 2026-12-29. Updated planning/Decisions.csv, SHA256SUMS, decisions/development.md, status and handoffs/K03.md. D03 covers the choice of local image path. Any privileged changes and actual passthrough still require separate evidence. Mac rechecked `python -B checks/scope.py`, `python -B checks/verify.py`, `shasum -a 256 -c SHA256SUMS` and the reviewed peer queue. Passed. No peer handoff at `8398115`. Approval changes no test result. Keep the decision history when reverting implementation work. R01, K04 and K05 are next.

K03 handoff and decisions commit `7ff1b95`.

## R01 Certify the sales scope

- Mac, PM and DATA. Requires K02. Owner Anurag Kumar approved the synthetic-only restriction and D02. Added analytics/sales/restriction.json, src/kestrel/domain/sales.py, checks/sales_scope.py and tests/contract/test_sales_scope.py. Extended checks/discovery.py and Mac records.
- Same Python and PG17 environment. `python -B -m checks.sales_scope --dataset synthetic_only --environment synthetic_pilot` passed. Substitution of customer failed with exit 2. `python -B -m unittest discover -s tests/contract` passed 11 tests. `python -B checks/verify.py` and `python -B checks/isolated_pg.py` passed. Independent raw ledger using UTC boundaries gave INR 400 for 2025, equal to the scoped reporting-date query. Tested earlier expiry, manifest drift and denied production scope.
- See plan.md for rollback and K10/K37 enforcement. Real metrics are uncertified. K06 still needs K05. K04 is ready.

R01 commit `bba3bbd`.

## K04 Freeze paired evaluation cases

- Mac, AI. K01 passed. D08 approves the initial critical set. Created eval/sales/v1/{critical.json,families.json,SHA256SUMS,README.md}, checks/journey.py and tests/contract/test_journey.py. Updated Mac records.
- Python 3.12.12. Ran `python -B checks/journey.py`, `python -B -m unittest discover -s tests/contract -v` and `python -B checks/verify.py`. Fourteen tests and baseline passed. The oracle admitted the complete expected projection and rejected all 15 mutations, including swapped amounts with the same total, month shift, rank order, an incorrect fork and unauthorized values. A modified file, missing and extra case failed. No model or application score is implied.
- R06 and K22 inherit the fixture when ready. Independent review of the projections is requested for K18. Small holdout only. Rollback in plan.md. Next K05.

K04 commit `4c23212`.

## K05 Contract and repository bootstrap

- Mac, BE. No predecessors. Added pyproject.toml, uv.lock, .python-version, apps/web workspace and lock, both generated clients, src/kestrel/http, the fixture inference adapter, apps/mock_inference.py, checks/{generate.py,offline.sh,source_guard.py}, contract tests, .env.example, CONTRIBUTING.md and SECURITY.md. Expanded .gitignore and Mac records.
- arm64, Python 3.12.12, uv 0.9.18, Node 24.12.0, npm 11.6.2, Next 16.5.3. The generator initially expected required fields on the empty topic command. Fixed optional fields and forward references. A guard match on the word Task-Tracker was a false positive, fixed with token boundaries and regression coverage.
- Exported the staged source with `git checkout-index`. First offline run refused a missing psycopg binary wheel. Populated a separate environment with `uv sync --locked --no-build` using the development source. Repeated `KESTREL_PG17_BIN=… sh checks/offline.sh` on the isolated copy using cached dependencies. All 22 Python tests, 4 TypeScript contract tests, 15 operations, baseline, capacity, client regeneration, invalid turn denial, Next compilation and PG17 checks passed. Also ran `python -B -m apps.mock_inference` on loopback with an ephemeral identity. Health without auth returned 401. Authenticated T4 returned the exact fixed proposal. Stopped the server. `python -B checks/source_guard.py --history` passed.
- This is a warm package-cache build, separate from K12 and R05. No public CI or deployment. See plan.md for rollback. Unblocks R02 and the K05 leg of R03, K06, K07, K09 and K12. Next R02 and K06.

K05 commit `07912b2`. Confirmed a second clean local clone of that commit passed the same offline suite including PG17. No tracked changes remained.

## K03 Joint inventory review

- Both OPS, no predecessors. Mac `33090b1` and GPU `19d9c04` with `7b5b2d4` reviewed by Codex (Mac). See parallel/gpu/handoffs/K03.md at that peer commit and parallel/mac/handoffs/R03.md at Mac `73e579b`. Updated Mac records only.
- Ran restricted Git fetch, checked ancestry from `8398115`, diff paths, status and handoff. Windows confirmed fetch through `07912b2`. Expected both inventories and staging proof. Windows 11, 31.11 GiB, 325.37 GiB free, RTX 4000 Ada 20,475 MiB, driver 536.96, WSL2 2.7.10 and CPU Docker checked by the GPU lane. Windows reports a Linux 3.12 offline validation pass and native 3.14 policy denial. Approved local staging tested. No peer code executed on Mac.
- The driver, approved CUDA image and passthrough remain K19 gates. No policy change needed for CPU checks. Withdraw acceptance if transfer or staging evidence changes. R03 and K12 can proceed. Next R02.

Joint K03 record `ad2b18a`.

## R02 Assign all API operations

- Mac, BE and UI. K05 passed. Added parallel/mac/operations.csv, src/kestrel/{domain/identity,http/routes}.py, checks/api_map.py and tests/contract/test_routes.py. Added the inventory check to checks/offline.sh and updated Mac records.
- Python 3.12.12. Ran `python -B checks/verify.py`, `python -B -m checks.api_map` and `python -B -m unittest discover -s tests/contract`. Baseline, exact one-to-one map and 40 tests passed including 15 named endpoints, peer denial, map drift, malformed bytes, replay, lost response and display-safe errors. Resource doubles are in-process. Live data and viewer acceptance remain K18 and K32.
- Rollback and owner map in plan.md. Pass the bindings to K07, K09, K18 and K32. Next R03 and K06.

R02 commit `c1fcaf6`.

## R03 Establish safe tracing

- Mac, OPS. K03 joint and K05 passed. Added src/kestrel/telemetry.py, integrated http/routes.py, added checks/trace_case.py and tests/contract/test_trace.py and updated Mac records and handoff. API, queue worker and response share one server ID.
- Python 3.12.12. Ran `python -B -m checks.trace_case`, `python -B -m unittest discover -s tests/contract` and `python -B checks/verify.py`. Expected two safe fixture spans, two redacted error paths, malformed and extra fields rejected and unique IDs under concurrency. All matched. 44 tests and baseline passed.
- Synthetic worker only. See plan.md for rollback. GPU stub still needed for joint K07/K11/R08/K33 handoff. Next K06.

R03 Mac commit `1c93999`. Separately authored monitoring work at `ce4c4e2` preserved.

## K06 Install two PostgreSQL 17 databases

- Mac, DATA. K02 K05 R01 and D11 confirmed. Added checks/install.py, db/{003_runtime.sql,Synthetic.md}, warehouse/002_runtime.sql and tests/db/test_install.py. Updated checks/isolated_pg.py and Mac records. Kept existing 001 and 002 control migrations unchanged.
- Python 3.12.12, PG17.12. The first installer probe reached smoke and reported no application tests before cases were added. Ran `python -B checks/isolated_pg.py`, `python -B checks/verify.py` and `python -B -m unittest discover -s tests/contract`. Expected separate migrations and owner-only visibility. Baseline suites, 44 contract tests, reference PG checks and four new database tests passed. Verified migration digests, active ownership, disabled/missing identity, denied cross-connections, receipt scope, two warehouse logins accepted and a third denied, plus reuse.
- Deployment is isolated and synthetic. See db/Synthetic.md for ledger and rollback. R04, K07, K10 and K20 inherit the role matrix. Next R04 and K10.

K06 commit `8598714`.

## R03 Paired review

- Both OPS, K03 and K05. Read the changes, status and four-field event from GPU `2f1f206`. No peer code executed. Added checks/paired_trace.py and tests/contract/test_paired.py, updated handoff and Mac records.
- Mac Python 3.12.12. Piped only the reviewed synthetic JSON line to `python -B -m checks.paired_trace` as shown in handoffs/R03.md. Stored and fresh Mac API/worker spans matched. The mutated ID, duration, order, label, outcome and duplicate-key cases were rejected. Baseline and 45 contract tests passed.
- Withdraw acceptance on fixture drift and rerun paired checks. R03 unblocks the tracing leg of K07, K11, R08 and K33. K19, K21 and live-service tests remain separate. Continuing R04.

Joint R03 commit `4505a0e`.

## R04 Bind authenticated identity

- Mac, BE and OPS. K06 and D04 verified. Added db/004_entitlements.sql, checks/identities.py, src/kestrel/{http/auth,store}.py, tests/{contract/test_auth,db/test_identity}.py and handoffs/review.md. Updated checks/install.py, domain/identity.py, pyproject.toml, uv.lock and Mac records.
- PG 17.12, Python 3.12.12, PyJWT 2.15.1 and psycopg-pool 3.3.4. Renamed the initial reserved SQL column to can_analyze. Replaced a deprecated test transport with direct ASGI. Ran `uv lock --check`, `python -B checks/verify.py`, `python -B -m unittest discover -s tests/contract` and `python -B checks/isolated_pg.py`. Baseline, 47 contract and 10 app DB tests passed. Invalid issuer, dates, audience, client grants, missing and ambiguous identity, disabled owner and stale revisions failed closed. Independent grants, concurrent revocation fencing, rollback cleanup and 20 requests on one reused backend matched expectations.
- Development issuer only. Review request and rollback in plan.md. Next K07 uses this binding on each call.

## K09 Thread workspace

- Mac UI, K05 and R02. Updated apps/web/app/page.tsx, workspace.css and lib/api/transport.ts. Added lib/replay.ts, playwright.workspace.ts and tests/workspace.spec.ts. Used the existing synthetic cohort wire examples and installed Chrome on loopback.
- Node 24, npm run build and npm test -- --config playwright.workspace.ts from apps/web. The initial run lacked the default browser. Installed Chrome exposed an unbound fetch receiver. Fixed the default transport and rechecked. One full browser journey and two stream negatives passed. Observed cursor 1 then 2, a single INR 180 answer after duplicate replay, a clean fork, result paging, feedback and cancellation. Wrong turn and oversized frame rejected. checks/verify.py and capacity self-test passed.
- No real session, service or inference. Revert web changes together to restore the compile probe. K11 and K17 inherit the typed client. K18 needs service evidence.

## Phase 0 review

Mac 4505a0e and GPU c5256e2 share the baseline contract. K03 inventories and R03 paired synthetic spans passed. Four PG17.12 installation tests rerun after K06. No overlapping branch paths or schema edits. K19 remains a driver gate. K21 must verify the 6144 input and 2048 output limits, protected endpoint, deadlines and correlation. K27 and R12 cover the dashboard adapter. No merge or publication requested.

## K10 Synthetic sales view

Mac DATA at b6eadd4. K02 K06 R01 and D02 verified. Added warehouse/005_sales.sql and tests/db/test_sales_view.py, wired checks/install.py and documented analytics/sales/README.md. PG17.12 on a private socket. Ran python -B checks/isolated_pg.py --scale, checks/verify.py and capacity self-test. All 15 application tests passed, including 5 sales cases. INR 400, late 395, ranked 350, fixed 180 and independent 270 matched. Withdrawal withheld the group, January zero and February missing were distinct. Raw reads and projection writes denied.

Five-run medians in ms for the scoped small fixture were 0.105 fixed, 0.085 zero/missing and 0.065 denied, zero temp blocks. Separate million-row scale table, baseline vs fixed, heap 454.583 vs 162.065 and indexed 340.918 vs 0.098. Only the heap baseline spilled, median 5068 blocks. These are SQL microbenchmarks. K11 K15 K16 K20 K27 inherit the synthetic projection. Recreate the disposable database with the previous ledger on rollback. Real data and incremental loads remain outside scope.

R04 commit `fe3c8e8`. Concurrent Mac changes `44b18d9` (K09), `d68f63e` (monitoring) and `d676c0b` (K10) preserved. Independently repeated `npm run typecheck`, `npm run build`, `npm test -- tests/contract.spec.ts --workers=1` and `npm test -- --config playwright.workspace.ts` in apps/web. All seven tests passed in the installed Chrome/Node environment. K10's five PG cases passed, including median 0.116 ms fixed, 0.081 ms missing/zero and 0.066 ms denied with zero temp blocks on small synthetic data.

## K07 Implement request admission

- Mac, BE. K05 K06 R02 R03 R04 passed. Prepared db/005_admission.sql in `b6eadd4`. Updated checks/install.py, src/kestrel/{http/routes,store}.py. Added src/kestrel/control/{access,commands,pages,service}.py, package initializers, tests/db/{support,test_admission}.py and Mac records.
- Python 3.12.12, PG 17.12. Ran `python -B checks/verify.py`, `python -B -m unittest discover -s tests/contract` and `python -B checks/isolated_pg.py`. 47 contract, 22 app DB tests and reference suites passed. One ticket on concurrent retries, one winner across contested keys, 409 on conflicting content or version, no mutation after audit failure, same ticket after a dropped response, scoped cursor/peer denial, one feedback, cancellation retention and 429 with safe retry after freeing a slot matched.
- No real identity, external effects or GPU. Rollback in plan.md. Windows `2b4813c` confirmed the R03 pair and acknowledged review. Next K08.

K07 commit `ca27a47`. Windows `d8b7180` returned its advisory review. See handoffs/review.md.

## K08 Implement leases and event replay

- Mac, BE. K07 passed. Added db/006_leases.sql, src/kestrel/worker/{__init__,leases}.py, control/{history,stream}.py and tests/db/test_leases.py. Updated checks/install.py, control/service.py, http/routes.py, store.py, telemetry.py and Mac records.
- Python 3.12.12, PG17.12. Ran `python -B checks/isolated_pg.py --app-only --pattern test_leases.py`, `python -B checks/verify.py`, `python -B -m unittest discover -s tests/contract` and `python -B checks/isolated_pg.py`. 55 contract tests including 8 concurrent kit cases, 28 app DB tests and reference checks passed. IDs only for event ordering. Live [1,2,3,4,5], replay from 2 [3,4,5], terminal from 5 [], ahead 409, missing first event 410. One claimant won. Stale callback, interrupted stream after withdrawal, owner drift, late progress, oversize state and unsettled requeue failed closed.
- K11, R10 and K29 inherit the lease boundary. See plan.md for recovery and rollback. No real query outcome inferred. Next K11.

## K12 Mac offline kit

Mac OPS, K03 K05. Added checks/kit_stage.py, kit_verify.py, kit_rebuild.py, tests/contract/test_kit.py and [the runbook](offline-kit.md). The private manifest v1 digest is `d9e6835cfde356d6d9496d8a67587a6f5e254fc51657c34b996199ede77344e0`. Only the development dependency set is pinned. Record references and notices separately for release.

Ran the documented staging and sandbox commands with Python 3.12.12, uv 0.9.18, Node 24 and PG17.12. On committed Mac source 526df9c the outbound IP probe was denied, 48 wheels passed offline dependency checks, 41 npm archives installed, PostgreSQL compiled and the disposable socket cluster passed reference suites and 22 application tests. 47 Python contracts, 4 web contracts, capacity and Next build passed. A separate disposable copy without annotated-doc failed verification before installation. Eight verifier cases passed including same-size mutation and an altered lock. No existing database or project dependencies were replaced. Use the prior matched kit and source on rollback. Windows evidence outstanding at d8b7180. R05 remains gated.

## K08 Slow reader revocation

P0 synthetic regression, reported by GPU at fdbfab4. A disposable PG17 test at the eight-event boundary yielded an already-fetched second metadata event after disablement. Reproduced twice. Stopped testing that version. No customer data involved. Changed src/kestrel/control/stream.py to read one event per grant check and added tests/db/test_leases.py coverage. Ran python -B checks/isolated_pg.py --app-only --pattern test_leases.py. All seven passed including access loss between two ready events. Verification and capacity checks passed. Keep the streaming endpoint disabled if this protection regresses. R14 must measure the per-event lookup cost.

K09 8f5b970 also rejects a stale final snapshot or nonterminal response after 204. Five TypeScript replay tests passed covering gaps, duplicates, expired windows and terminal checks.

K08 `6a9984c` with per-event correction `754ffcf`. K09 hardening `8f5b970`. Mac K12 `e4f8a1b`.

## K11 Connect deterministic chat slice

- Mac, BE. K08 K09 K10 R03 verified. Added apps/pilot.py, apps/web/scripts/live.mjs, src/kestrel/{control/results,domain/plan,worker/effects,worker/pilot}.py, warehouse/{006_visibility.sql,sales.py}, tests/db/test_pilot.py. Updated checks/install.py, control/{service,stream}.py, apps/web/next.config.ts, .gitignore, CONTRIBUTING.md and Mac records.
- PG17.12, Python 3.12.12, Chrome, Node 24. Ran `KESTREL_WEB_EXPORT=1 NEXT_TELEMETRY_DISABLED=1 npm run build` in apps/web and `python -B -m apps.pilot --scenario t1` twice against actual loopback HTTP. Chrome showed INR 400.00, reloaded the thread and identical result, then cleared the answer on sign-out. No external browser requests or inference calls. Ran `python -B checks/verify.py`, capacity self-test, contract discovery and isolated PG suite. 55 contract tests, PG reference suites and application tests passed, including five pilot cases. A dropped response after warehouse commit was recovered under a fresh worker lease using the original ID. A second calculation would have failed the test. Expired and revoked results, revoked historical prose, cross-owner access and unsupported input were denied.
- T1 only at this revision. R10 and K18 remain separate. See plan.md for rollback. Windows follow-up `fdbfab4` addressed by the per-event check. K13 and K15 eligible. Next K13.

## K15 mac-cohort-01

Mac DATA. K10 d676c0b and K11 ef58995. Added warehouse/007_cohorts.sql, warehouse/cohorts.py and tests/db/test_cohorts.py. Registered 007 in checks/install.py. The ranked receipt is the only ordered membership record. K16 should use resolve in the same warehouse transaction before fixed.sql. Match the original snapshot, country, actor, policy and expiry. Do not accept caller-supplied members.

Python 3.12 and PG17.12. Ran checks/isolated_pg.py, verification and capacity. A pool-per-case setup exceeded the two-session bound. Shared one single-slot pool across this class. All 41 database tests passed. Seven cohort cases cover source changes after commit, lost reply, retained INR 180, denial, withdrawal and regrant, changed intent, late submit, duplicate members and expiry. Rebuild the disposable deployment from the previous ledger to roll back. Live compiler and full recovery remain K16 and R10.

## R05 mac-receiver-01

Mac OPS. K12 jointly accepted at 69f7b23. Ran checks.kit_receiver with outbound IP denied and the separately retained Mac pin. Verified source, copied to a new private directory and rejected same-name wrong digest, changed byte and missing dependency before installation. Restored only the disposable copy and verified both copies again. Clean rebuild at 69f7b23 passed 55 contracts, 34 PG application cases, 4 web contracts, reference checks and Next compilation. No change to original kit. Repeat per offline-kit.md, preserve prior kit on refresh. Windows, K21 and K27 remain separate.

## K13 Implement analytical reducer

Mac BE. K11 ef58995ce028389900ea31944932b2f39695ddf9. Commit identified by mac-state-01 and recorded with K14. Added src/kestrel/domain/analysis.py, worker/state.py, eval/sales/reducer.v1.json and contract and database reducer tests. Updated domain/plan.py, worker/effects.py, worker/pilot.py, warehouse/sales.py and test_pilot.py. Restrict the public state to four known shapes and one metric revision. Require current evidence, immutable v2 state and explicit changes. Verify legacy T1 recovery. Unsupported shapes at the T1 executor fail closed.

Python 3.12.12, PG17.12. Ran python -B checks/verify.py, python -B -m unittest discover -s tests/contract and python -B checks/isolated_pg.py. Static gates, all 60 contracts, warehouse reference suite and all 44 database application cases passed. T7 restored the T2 monthly comparison including both dates and exclusions on a version-zero fork. T4 still pointed to the T3 cohort on the original branch. Stale versions, expired heads, altered summaries, invalid dimensions, forged or removed aliases and silent reranks failed as expected. State tests inject bounded rows at compute only. K16 and R06 must independently prove SQL and totals. Review requested in handoffs/review.md. Preserve the v2 reader on rollback or recreate only the disposable pilot. Next K14 and K16 here, K17 available to the web lane. K15 completed independently at ccccb18 and a90fc11.

## R05 joint close and K13 review

Mac reviewed Windows 7c37673 receiver evidence against retained 69f7b23 pins. Both starter rebuilds and negative checks passed as recorded in handoffs/R05.md. Close R05 for K19. Mac independently repeated static gates, monitoring, contracts, PG17 and browser suites on a clean cce56f5 export with offline npm install. All passed. K13 reducer evidence accepted for local use, with independent state review requested. K17 web work started.

## K14 Resume clarification and expiry

Mac BE. K13 cce56f5e918804983b269c6f8046323c3199c899. Commit identified by mac-pause-01 and recorded with K16. New control/questions.py and worker/questions.py under src/kestrel. Updated control/service.py, worker/pilot.py and apps/pilot.py. Added tests/db/test_clarifications.py. Bind and serialize one accepted reply with the exact question, version and turn. The API never runs the query. Recheck authority and evidence on resume. Sweep idle questions and release the branch. Preserve questions across disconnects and the checkpoint across active leases.

Ran python -B checks/verify.py, python -B -m unittest discover -s tests/contract and python -B checks/isolated_pg.py with Python 3.12 and PG17.12. All 60 contract, 48 database application and reference checks passed. Simulated a 90-second wait with about 40 seconds active time remaining. Resume stayed within the one-second test tolerance. Identical concurrent requests shared one receipt. Competing keys produced 202 and 409 with one effect. Expired keys returned 410 with no accepted receipt. Replays after completion recovered the same ticket. Two unsupported replies stopped without execution. No model enabled. For rollback drain questions first or preserve the reply reader. Next K16. K17 in parallel. R05 accepted by both hosts at b1e276c and 7c37673. K27 now eligible for BI preparation.

## K17 mac-provenance-01

Mac web lane on b1e276c plus apps/web/app/page.tsx, workspace.css and tests/workspace.spec.ts. Clean offline npm ci, npm run build, npm test -- tests/contract.spec.ts tests/recovery.spec.ts --workers=1 and npm test -- --config playwright.workspace.ts passed in Chrome with synthetic routes. Nine contract/recovery and six browser tests. Static verification, 20 monitor and 60 Python contracts passed. Fixed membership sum 180, India scope, snapshot and metric revision 5 matched. An authorized 410 shows expiry. Hidden 404 clears the workspace. Reset creates an empty branch and clears the draft. Fork and cancellation remained scoped. Reproduce fixed.png, expired.png and hidden.png in ignored test-results. Restore previous UI bundle to roll back. K18 still requires the live API.

## K13 mac-state-02

Mac responds to GPU c4f698a. Reproduced succeeded instead of denied for an archived empty root on dbc93e4. Updated src/kestrel/worker/state.py to join the active parent before either head path. Added two tests in tests/db/test_state.py and released the unused fixture session in the branch journey. Ran checks/isolated_pg.py --app-only --pattern test_state.py with five tests passing and no pool retries, then checks/verify.py. No operation, answer or version advance after archive in either case. Disable workers on regression. The monitor now recognizes a complete PASS sentence in K14, with 21 monitoring tests passing.

## K27 local visibility probe

Mac web lane. MAC-K27-001 proposed at a06da78. Added checks/bi_visibility.py and tests/contract/test_bi_visibility.py. Ran checks/verify.py, Ruff on both files and unittest discover -s tests/contract. All 67 contracts passed. Seven offline BI tests include owner-viewer-owner, incorrect object and identity, excess roles, withdrawal, oversize, redirects, denial body leakage and missing TLS. No session configured. Keep the probe disconnected on rollback or any mismatch. Windows placement, pinned image, refreshed manifest, role review and two real sessions are still required. No completion credit.

## K16 Compile and guard SQL operations

Mac BE. K10 d676c0b and K13 cce56f5, 1b747ab. K14 0edfc46591b9b6f07239b15bb5ac5c1c3b077d39. K16 commit identified by mac-sql-01 and recorded at R06. Added SQLGlot to pyproject.toml and uv.lock, warehouse/compiler.py and execution.py, worker/deterministic.py, tests/contract and tests/db/test_compiler.py. Updated warehouse/sales.py, control/results.py, worker/pilot.py and test_pilot.py. See plan.md for accepted shapes and budgets.

Ran uv lock --check, uv pip check, checks/kit_verify.py with the retained new pin, python -B checks/verify.py, unittest discover -s tests/contract and python -B checks/isolated_pg.py. Python 3.12, PG17.12. 71 contracts, 55 application database tests and reference gates passed. Five compiler PG tests repeated after clipping deadlines. Monthly plan cost 34.82 in isolation and 38.82 in suite, 12 rows, 371 bytes, one primary. Counts matched 12 one-row pages and one 100-row limit page. Initially expected client HTTP failure for 101. Corrected the test to distinguish local InvalidWire and raw HTTP 422 for 0 and 101. One test fixture login plus a single-slot pool removed transient connection pressure. Cancelled live pg_sleep via API, discarded the interrupted connection, proved stopped receipt and subsequent success. Also tested deadline rollback, second primary, oversized cell, changed joins and over-budget plans. Keep cancellation and query limits through rollback. Use matching K12 code and kit to recreate a prior disposable deployment, retaining outstanding receipts. Independent review requested. Next R06, R10 and K18. R07 available in parallel.

## K17 mac-provenance-02

Mac web lane. apps/web/app/page.tsx and tests/workspace.spec.ts on 45cc24a. Kept the server expiry check and added an open-page clock and visibility listener. An expired result now clears possibly dependent cards, the result and the active stream. The user can reopen the branch through fresh permissions. A client cannot retract information already seen. Clean offline npm ci, build, nine contract and recovery tests, seven Chrome cases including a one-day clock advance, checks/verify.py, Python contracts and 21 monitor tests passed. Roll back by disabling the result view on regression.

## K27 revised projection

Mac addressed 25469ff in checks/bi_visibility.py and tests/contract/test_bi_visibility.py. Ten mock cases and all 74 Python contract tests passed, plus checks/verify.py and targeted Ruff. Missing grants, group membership, obsolete deployment, mismatched account and outer ID fail closed. See handoffs/K27.md. Leave the adapter disconnected pending placement and operator evidence. GPU reviewer closed K13 archive review at 25469ff.

## R06 Validate supported sales operations

Mac DATA and BE. K04 4c23212, K15 ccccb18 and a90fc11, K16 92ff646454b5a74c2585a824980859750ca31439. Commit identified by mac-sales-ops-01 and recorded with R10. Added tests/db/test_operations.py and updated plan.md. Ran checks/verify.py, checks/capacity.py --self-test, unittest discover -s tests/contract and checks/isolated_pg.py --app-only under Python 3.12 and PG17.12. Passed the static gates, 74 contracts and 60 application cases, then reran all six operations cases including a new zero-denominator test. Run with --pattern test_operations.py.

Observed the frozen T1 amount INR 400.00, 12 T2 months including January 0.00 versus 280.00 and February missing, T3 350.00 in A–E order despite E and F tying, T4 180.00 in the same order and a separately forked 270.00 in F B A C D order. A 0/0 month returned null growth. Revoked parent in either database hid fixed results. Unsupported dates, currencies, scopes and unresolved references created no query. No BI or live model claim. Fixture changes roll back on test exit and the cluster is discarded. K18 consumes the frozen inputs and sales_turn helper. Next R10 and K18 here. R07 in parallel.

## K16 mac-scan-02

Reproduced GPU 5bc5f5e on a rollback-only PG17 table of 100001 integers. EXPLAIN reported 1 row at 1698.01 cost and the old guard admitted it. warehouse/compiler.py and execution.py now reject with a conservative heap bound, including repeated plan nodes. tests/db/test_scan_budget.py accepted 20 rows, rejected missing evidence and the oversized heap at both gates, and injected a high estimate before dispatch. Zero operations were created. checks/verify.py, 74 contract and 68 application DB cases passed in the shared development tree. The first fixture probe needed explicit generate_series integer casts. Keep sequential scans disabled on regression. Six existing compiler style warnings remain outside the admission change.

## R10 Prove receipt recovery

Mac BE. K08 754ffcf, K15 ccccb18, K16 92ff646 and R06 b28cec241fa00a6773d33343dfc2695ada5e236b. Commit identified by mac-recovery-01 and recorded with K18. Updated worker/effects.py, worker/pilot.py, control/access.py and control/results.py under src/kestrel. Added tests/db/test_reconcile.py. Recovery checks existing dispatches by immutable key, fences delayed work with stop_if_absent, backs off on uncertain inspection and records one escalation.

Python 3.12, PG17.12. Ran python -B checks/verify.py, unittest discover -s tests/contract and checks/isolated_pg.py. 74 contracts and 69 database application tests plus reference gates passed. Simulated reply loss after T4 warehouse commit, changed A from 50 to 950 in the disposable source and restored it afterward. Two contenders yielded one lease. The stale worker failed to settle or publish. The previous result ID still produced INR 180.00 with one primary, one receipt, one state and one answer. Interrupted control settlement, cancellation, unavailable lookup and a late submit passed. A new direct ID regression first reproduced unauthorized visibility of a cancelled turn’s settled result. Fixed reads and reuse, with a positive test for a verified checkpoint surviving later failure. K24 still requires the real graph harness. Preserve the read guard and immutable receipts across rollback.

R05 refresh at 92ff646 passed the outbound-denied checks.kit_receiver with all 91 artifacts. See offline-kit.md. Next K18 live API and Chrome using the private test stub. K27 still needs live BI roles and placement.

## R07 mac-scale-01

Mac after ea28b2c. Run .venv/bin/python -B -m checks.scale_domains. Disposable PostgreSQL 17, work_mem 4 MiB, 192 MiB peak client RSS gate per child. At 10000 and 1000000 rows the ordered streams summed to 45000 and 4500000. Peak RSS 93454336 and 93585408 bytes. Both zero temp blocks. Forced unindexed sort wrote 2225 blocks at one million. Unicode page 43 rows, 1032287 bytes under 1 MiB. Oversized row and field rejected. Independent metadata-only fixtures of 100 and 10000 relations had 5000 and 500000 columns. Both retrieved six fields on a three-table path. 153 and 201 byte-token stub units of 2048, peak client bytes 88375296 and 88047616, zero query temp blocks. Measures exclude database RSS and fixture build spills. Contract boundary and out-of-range rejection in tests/contract/test_scale_domains.py. Initial SQL modulo placeholder corrected to mod. Static checks, 76 contracts and targeted Ruff passed. Drop disposable cluster on rollback. K20, K22 and K36 must repeat with real retrieval and workloads.

## K20 mac-catalogue-01

Mac after R07 f035798. Added db/007_catalogue.sql, registered checks/install.py, src/kestrel/catalogue.py, checks/catalogue.py, checks/catalogue_scale.py and tests/db/test_catalogue.py. Run .venv/bin/python -B -m checks.catalogue. Fixed initial table namespace and transaction context. Three PG17 cases passed for active aliases, forbidden scope, revoked cache and atomic refresh. Expression index exact probes took 150.839, 147.092 and 141.347 ms. Stored normalized keys reduced those probes to 4.032, 3.126 and 1.310 ms on a fresh catalogue of 510000 items with 9999 joins. Build plus verification 14.424 s. Individual development timings only. Static checks and targeted Ruff passed. See parallel/mac/catalogue.md for rollback and scale conditions. Windows accepted K16, K27 adapter shape and R10 static reviews. Live BI and K24 remain open.

## R10 elapsed-deadline review

Mac BE. Original R10 commit 15068a9f96215a30f44369a94bde7c9e7f8d1c00. Windows 7d2f488 verified the recovery and visibility changes and recommended a wall-clock deadline case. Added and ran the new PostgreSQL regression with python -B checks/isolated_pg.py --app-only --pattern test_reconcile.py. All seven passed. A settled late reply remained inaccessible, no second query or branch advance. Evidence in handoffs/review.md. Test-only change. K24 remains gated.

## K22 mac-evidence-01

Mac e93ae9b and 2680a2f. Added src/kestrel/evidence.py and tests/db/test_evidence.py. Extended checks/catalogue_scale.py. checks/verify.py, checks/isolated_pg.py --app-only --pattern test_evidence.py and python -B -m checks.catalogue passed. Three evidence tests, three catalogue tests. Both methods recovered 20/20 endpoints and 10/10 two-edge paths on 510000 items with no repair, maximum 145 byte-token stub units. Median scoped retrieval 5.333 ms exact and 268.640 ms lexical. Synthetic only. Withdrawn bridge returned no evidence after one repair. Preserve hard stop on incomplete paths on rollback. Keep inference and dense gates. Reconciled supplemental Windows K12 and R05 component checks at 0ea396f against both original joint receipts. No change to starter scope.

## K18 Run paired T1–T7 scripted journey

Mac QA. Dependencies K14 0edfc46, K15 ccccb18, K16 92ff646 and ea28b2c, K17 5baf114, R06 b28cec2 and R02 c1fcaf6. R10 deadline test 01cdff2. Commit identified by mac-journey-01. Added apps/private_fixture.py, apps/web/app/comparison.tsx, apps/web/scripts/journey.mjs, tests/db/test_journey.py and eval/sales/observed.k18.json. Updated apps/pilot.py, page.tsx, workspace.css, live.mjs, worker/deterministic.py, worker/pilot.py and warehouse/sales.py. Only the private BI adapter is simulated. Deterministic requests use live application databases. Real Superset and model evaluation remain unqualified.

Python 3.12, PG17.12, Node 24 and Chrome. Ran checks/verify.py, unittest discover -s tests/contract, checks/isolated_pg.py, npm run typecheck, npm run build, npm test -- tests/contract.spec.ts tests/recovery.spec.ts --workers=1, npm test -- --config playwright.workspace.ts, KESTREL_WEB_EXPORT=1 npm run build and python -B -m apps.pilot --scenario journey. Passed 76 contract, 74 database application, nine web contract/recovery and seven workspace tests. All 13 non-BI operations succeeded and denied as expected. All seven critical and three paired API projections matched including 87/87 state fields. Chrome passed reload, INR 400, all monthly rows, 350 and 180 versus 270, two private chart orientations and unchanged prior view, denied Germany without disclosure, regional clarification and cancel, fork and logout. A 390-pixel preview showed a clipped axis and split product heading. Corrected layout and reran with a no-overflow assertion. Roll back by disabling the journey and using a matching static export. No BI database rows, external call or publication. K25 waits for K24. Next R08 independent fixture preparation, K22 integration in parallel.

## Integrated verification · 275d66b

Independent git archive of 275d66b. Python 3.12, disposable PG17.12, offline npm ci, static export and loopback Chrome. Ran checks/verify.py, capacity self-test, unittest discovery on monitoring and contracts, checks/isolated_pg.py, production web build, web contract, recovery and workspace suites, then KESTREL_WEB_EXPORT=1 npm run build and python -B -m apps.pilot --scenario journey. All 21 monitor, 76 Python contract, 78 database application, nine web contract/recovery and seven browser cases passed. Full synthetic T1–T7 and T1 reload checks passed. See Implementation.mmd for the distinction between running and planned paths. K27 Windows 0508aaa remains blocked pending placement, media and real sessions. K19 still requires the Windows operator.

## K22 joint close

Mac 221b5b0 and GPU 29a93ed paired in handoffs/K22.md. All ten expected paths and the maximum byte envelope matched. Dense skipped with cause. Windows also accepted K20 and the elapsed R10 case. K18 review acknowledged. No device or live service inference accepted.

## R08 Private inference transport

Mac backend, OPS and AI. R03 verified. K19 still working at GPU 1adfa01. K18 Mac 275d66b. Commit identified by mac-mtls-01. Implemented src/kestrel/adapters/inference/private.py and checks/inference_smoke.py, tightened fixture.py and apps/mock_inference.py, added tests/integration/test_private_inference.py and extended tests/contract/test_mock_inference.py. Read the MAC-R08-001 handoff for counts, expiry, privacy, retry and reconciliation. Trust material existed only in a private temporary directory. The production adapter remains off.

Ran python -B checks/verify.py, checks/capacity.py --self-test, python -B -m unittest discover -s tests/contract and -s tests/integration, python -B -m checks.inference_smoke and scoped ruff. Python 3.12.12, OpenSSL 3.6.1. Static checks, 78 contracts, nine integration cases passed. Disabled smoke opened no connection. Keep the original synthetic adapter as rollback. No Windows device, live inference, endpoint settings or persistent external effects. GPU 1adfa01 also acknowledges joint K22 and reviewed K18. Next independent work covers bounded memory, proposal and fallback fixtures, pending K21 and R11 for joint qualification.

## R11 Qualify baseline fallbacks

Mac AI. K22 322caad and GPU 29a93ed accepted, K21 still external. Previous R08 preparation 8dc1816. Commit identified by mac-fallback-01. Added eval/fallback/v1, checks/fallback.py, tests/contract/test_fallback.py and tests/db/test_fallback.py. Updated src/kestrel/evidence.py and handoffs/R11.md. Kept the K04 hashes. No holdout inference or model result.

Python 3.12, isolated PG17.12. Initial mixed-alias-time returned no path when a second pass discarded a valid alias. Repaired only missing terms and rechecked the original binding. Three targeted tests passed including concurrent alias withdrawal and catalogue retirement. Ran python -B -m checks.fallback, checks/verify.py, unittest discover -s tests/contract, checks/isolated_pg.py and python -B -m checks.catalogue. 79 contracts, 81 PG application cases including 87/87 K18 fields. Six of six complete, four of four abstained, 88 maximum byte units, p50 6.228 ms and p95 11.365 ms over ten retrieval probes. On 510000 catalogue items both K22 routes still matched 10/10 paths and 20/20 endpoints. Medians 5.493 and 263.494 ms. No live speed or confidence claim. Revert to the exact baseline and keep unresolved paths closed on rollback. GPU f5337d6 requests R08 cutoff checks, next before memory work.

## R08 Elapsed-time and identity review

Mac OPS/AI. GPU f5337d6 review against 8dc1816. Predecessor K19 outstanding. R11 preparation 8c17d80. Commit identified by mac-mtls-02. Updated src/kestrel/adapters/inference/private.py, tests/integration/test_private_inference.py and the paired handoff. Synchronous identity, response and parsing overruns initially returned late in three controls. Cutoffs now span setup through output and one retry. Matching TLS trust without matching DNS identity fails. Ran python -B checks/verify.py, scoped ruff, then unittest discover -s tests/integration three times on Python 3.12.12. All 13 passed each run. Roll back by keeping the private route disabled. No live readiness. Next Mac preparation K23 and R09.

## K23 Explicit product edits

Mac backend. K13 and K22 verified, K21 and R11 pending. Previous R08 de1e111 acknowledged by GPU 54d847f. Commit identified by mac-edits-01. Updated worker/deterministic.py, pilot.py, state.py, warehouse/sales.py and checks/install.py. Added warehouse/008_product_refs.sql (SHA-256 a2d06df7248dc791a390b186a54077d8e37739b4a25f1735b7ca45fbbbf29403), tests/db/test_edits.py and handoffs/K23.md. No changes to shared schemas. Alias selection is a scoped metadata lookup. Exact changes are supported on the deterministic path.

Ran scoped ruff, python -B checks/verify.py, unittest discover -s tests/contract, checks/isolated_pg.py --app-only --pattern test_edits.py and full checks/isolated_pg.py on Python 3.12 and PG17.12. Four targeted, 79 contract and 85 PG application tests passed. F exclusion retained 350 then 180, reversal restored 280, fork stayed 180. Hidden codes, missing codes, quoted reversals, implicit resets and withdrawal before prepare had zero operations. All K18 fields and R06 totals preserved. Roll back by disabling new phrasing with the matching release. Preserve recorded states and immutable snapshots. Next build a bounded proposal context and branch-aware summary memory on this fixture.

## K23 Scoped proposals

Mac AI. K13 K22 accepted. K21 R11 external. Prior 8eefba1. Commit identified by mac-guard-02. Implemented domain/proposal.py and worker/guard.py plus tests/contract/test_proposal.py, tests/db/test_proposal.py and the shared eval/memory/v1/proposal.json. No effects. The guard pins the catalogue, checks both approved paths, scope revision, turn, lease, principal, explicit change and base state before accepting any analysis delta. Recount full context after each optional history removal. No mandatory truncation. The repair contains the allowed context and a fixed reason, no response material. K24 must durably count every repair.

Ran python -B checks/verify.py, unittest discover -s tests/contract and checks/isolated_pg.py on Python 3.12, PG17.12. 84 contract tests including exact shared vector and 89 PG application tests passed. Revoked metrics, missing bridge, cancelled turn, injected edits, wrong aliases, different worker, restored warehouse scope and context overflow all failed closed. Simulated 6144 accepted, 6145 denied. The meter uses synthetic byte counts. GPU 0b35da5 independently verified R11 expectations. GPU 2f435cd keeps the listener off. Rollback is the existing deterministic worker. Next test durable summary compaction and the 100-turn fixture with mock proposals.

## K23 Explicit reversal review

Mac reply to GPU f1e1a28. Based on 8eefba1 and 11761bb. Commit identified by mac-edits-03. Three new assertions reproduced the statement ambiguity in tests/db/test_edits.py. Separated statement checking in worker/questions.py from general normalization and updated worker/deterministic.py. Quoted, question and mixed-punctuation inputs now authorize no edit. Singular undo across several exclusions pauses with no operation. A question cannot confirm it. Cancellation retained two exclusions and 290. Explicit confirmation restored 400.

Ran scoped ruff, checks/verify.py, unittest discover -s tests/contract and checks/isolated_pg.py --app-only --pattern test_edits.py on Python 3.12, PG17.12. 84 contracts and all four filter tests passed. The concurrently tested summary work exposed three stale turns left by disabled test identities, now tracked separately under R04 and K08. Preserve the stricter grammar on rollback or disable edits. Still blocked on K21 and R11. Next fence disabled jobs and rerun all database tests.

## R04 and K08 Revocation recovery

Mac backend. R04 fe3c8e8 and K08 6a9984c with R10 15068a9. Prior grammar fix 3c38352. Commit identified by mac-revoke-03. The combined summary suite found three stale runnable turns under disabled identities. Reproduced after test_install.test_private_control and two access-loss cases in test_leases. Corrected the grant and identity transaction in db/008_revocation.sql, checks/install.py and tests/db/test_revocation.py. No changes to the original tests or summary idle check.

Ran checks/verify.py, scoped ruff and checks/isolated_pg.py --app-only with test_revocation.py, test_leases.py and test_install.py. Five, seven and four tests passed on PG17.12. Reenable did not restore access or a second audit. Rollback restored the still-authorized work. A dispatched operation kept its key and no new worker could claim it. Operator reconciliation of withdrawn external work remains deliberately separate. Keep the guard or stop all work before reverting. Next run the complete R09 suite.

## R09 Cited history and branch recovery

Mac backend and AI. K23 8eefba1, 11761bb and 3c38352 preparation, R04 revocation 2759c8d. K21 and R11 pending. Commit identified by mac-memory-01. Added db/009_summaries.sql, worker/memory.py, tests/db/test_memory.py, eval/memory/v1/protected.json, handoffs/R09.md and handoffs/K21.md. Updated checks/install.py, worker/guard.py and plan.md. The initial integrated suite correctly deferred summaries under three orphaned turns. Fixed the cause in 2759c8d. Added SQL citation revocation and rebind before reading any warehouse reference. Active catalogue and scoped receipts remain mandatory.

Python 3.12.12, PG17.12. Ran scoped ruff, checks/verify.py, unittest discover -s tests/contract, checks/isolated_pg.py --app-only --pattern test_memory.py and full checks/isolated_pg.py. Final run passed 84 contracts and 102 PG application tests. Eight memory scenarios, 900/900 fields in 100 turns, all snapshot and amount matches, four cold reads, 12 summaries, 11 maximum cues, 2330 maximum synthetic units. One explicit undo on turn 101. Duplicate saves returned one ID. Stale version, wrong branch, expired ticket, injected summary, older revoked sources and changed grants could not mandate a change. No raw history or native IDs in model context. K18 and R06 still passed. Drop optional context on rollback. GPU 48ba577 resolved the grammar review. GPU 939b219 CPU-rendered the older test vector in 224 tokens and found unsupported uniqueItems in the decoder. Keep the canonical checks and prepare a stricter specialized copy next. No live model or BI activation.

## K23 Period-only projection

Mac AI. K13 and K22 accepted. K21 and R11 pending. Prior 8ce2820. Commit identified by mac-adapter-04. Paired review of GPU 2899668, ada09c3 and 67ada25 without executing peer code. Added adapters/inference/projection.py and analysis.py, tests/contract/test_projection.py, tests/integration/test_private_inference.py and eval/memory/v1/{adapter,decoder}.json. Returned both hashes in handoffs/K21.md. The client requires an unexpired independent model observation, a passing probe within 30 seconds and the same observation on return. The worker must still reauthorize the turn at use.

Python 3.12.12. Ran scoped ruff, checks/verify.py and unittest discover for tests/contract and tests/integration. 88 contracts, 15 loopback TLS scenarios passed. Tested supported edit only, alias substitution, meter boundary, runtime change, malformed or truncated content, unsupported grammar and an unrequested edit. No live engine, current hardware, real tokenizer or new business result. Roll back by leaving the client disabled. Next prepare K24 offline dependencies and test persisted execution fencing.

## K24 Graph dependency staging

Mac backend. K14 K15 K16 R10 verified. R08 K23 R09 pending. Prior K23 a88ba14. Commit identified by mac-graph-kit-01. Pinned LangGraph 1.3.6 in pyproject.toml and uv.lock. Added conditional package matching and compatibility checks to checks/kit_stage.py and tests/contract/test_kit.py. Updated offline-kit.md and plan.md. First staging run failed on hashed cache names. Switched to installed WHEEL tags, matching the interpreter and the exact locked name and version. The newly installed requests dependency exposed checks/queue.py shadowing Python queue. Corrected direct imports in checks/verify.py and checks/warehouse.py, updated their two hashes in SHA256SUMS. No plan fields changed.

Ran uv sync --locked --no-build --inexact --offline, uv pip check --offline, uv lock --check --offline, python -B -m checks.kit_stage --fetch-locked-wheels pilot-k24, checks/kit_verify.py, 11 transfer tests and shasum -a 256 -c SHA256SUMS. PG17.12, CPython 3.12.12. All passed on rerun. All 91 existing records unchanged, 25 additional wheels, 116 artifacts. Direct, isolated and module verify passed. 91 contracts, 15 TLS and 102 PG tests passed, 87/87 application fields and 900 memory fields. Roll back using the matched K16 source and kit. Next run the new independent disconnected receiver, then worker checkpoints and replays. No model or BI acceptance.

## K24 Local scheduler and worker death

Mac backend. K14 K15 K16 R10 verified. Requires R08 K23 R09. Prior 14d7771. Commit identified by mac-graph-02. Integrated LangGraph 1.3.6 into worker/{graph,flow,pilot,leases,effects}.py and split candidate creation and validation in domain/analysis.py. Only stage names pass between nodes. Control transactions persist cursor, dispatch key, result, visits and events. Receipt inspection wins over replay. A pre-dispatch restart rehydrates current authority. Added tests/contract/test_graph.py, tests/db/{test_graph,graph_fault}.py, handoffs/K24.md and offline-kit.md.

Python 3.12.12, PG17.12. Disconnected kit receiver passed for 14d7771. Ran scoped ruff, checks/verify.py, contract discovery, focused lease, reconciliation and graph tests and full checks/isolated_pg.py. 94 contracts, 107 PG tests and all seven R10 fault cases passed. Real process exit after commit retained one exclusion, one operation ID, one lookup, one state and INR 180 at version 9. Stale cursors, illegal transitions, inherited context, enabled tracing, insufficient visits and an unavailable event write failed safely. T1–T7 projection matched 87/87 fields. Roll back with work drained and original receipt keys retained. No paired live endpoint. GPU bae29c6 also requested R09 deadline checks. New separate timing tests reproduced a late save outside this graph suite. Next fix that race then fence model attempts across workers.

## R09 Ticket expiry and warehouse withdrawal

Mac backend and AI. K23 pending. Prior 5c1fdb1. Commit identified by mac-memory-02. GPU 6dcb5f9 and 7ce104c identified delay and section-budget risks. The initial PG17 timing run failed four assertions. The first combined section test retained a topic too long. Fixed worker/memory.py and adapters/inference/projection.py, added tests/db/test_summary_guard.py and updated tests/contract/test_projection.py. Fresh database clock checks now cover the lock wait and both acknowledgement paths. The original receipt scope cannot revive on warehouse regrant. Kept the narrower 810 allowance, preserved the existing two fixture hashes and recorded GPU's independent 400-token CPU measurement in handoffs/R09.md.

Ran scoped ruff, checks/verify.py, unittest discover for tests/contract and tests/integration, focused summary tests and full checks/isolated_pg.py on CPython 3.12.12, PG17.12. All 95 contracts, 15 TLS and 111 database tests passed on rerun, including 900/900 retained fields, the three timing cases and post-regrant refusal. Roll back by disabling optional history, preserve checks on visibility. K24 live replay pending. Next run the disconnected graph build and add durable inference admission.

## K24 Paired interruption protocol

Mac BE. Graph 5c1fdb1 and R09 d082021. Reviewed Windows 43834ca and 5d1c36f as text. Accepted the single-admission procedure in handoffs/K24.md. No HTTP, identity or shared API change. Checked worker and command UUID formats against the published Windows proposal. Source d082021 passed the disconnected 116-artifact receiver with the scheduler, 95 contracts, PG17 suites, four client contract cases and Next build. CPU-only support. No real operator channel or termination receipt. Roll back by leaving the route disabled and the slot occupied. Commit identified by MAC-K24-002. Next implement and test the Mac proof verifier and durable attempt store.

## K24 One generation across processes

Mac BE. Prior 87093a7, GPU 43834ca, reviewed through 5d1c36f. Dependencies K14 K15 K16 R10 verified. R08 K23 R09 live checks pending. Commit identified by mac-slot-03. Added db/010_inference.sql to checks/install.py, worker/attempts.py, recovery in worker/flow.py, operator-only control/termination.py, tests/contract/test_termination.py and tests/db/test_attempts.py. Updated plan.md and handoffs/K24.md. The SQL slot survives cancellation, lease loss, revocation and process death. No model texts or secrets in the ledger. Only independent operator evidence can settle an unresolved call. No route to that authority from the API or worker.

Initial installation failed on an unqualified relation name. Qualified the table under kestrel. Ran scoped ruff, checks/verify.py, unittest discover for tests/contract and tests/integration, focused installation and attempt checks and full checks/isolated_pg.py. CPython 3.12.12, PG17.12. 97 contracts, 15 TLS and 118 PG application checks passed on rerun. A cross-tenant race admitted one attempt. A stale lease, late reply, counter overflow, second admission, forged or duplicate proof and retired runtime failed. The operator simulation consumed one challenge, with zero effects. Independent R09 review accepted d082021. Roll back by disabling the inference route, preserving the attempt records and current fences. Next integrate transport callbacks and actual loopback interruption. Paired model and operator observations unavailable.

## K24 Transport and cold restart

Mac BE and AI. a03cdfb. K14 K15 K16 R10 accepted. K23 R09 R08 live evidence still required. Commit identified by mac-graph-tls-04. Added worker/model.py, tests/paired/{crash_worker,test_graph_tls}.py. Updated worker/{pilot,flow,guard}.py, adapters/inference/{analysis,private}.py, control/termination.py, warehouse/execution.py, checks/isolated_pg.py, tests/integration/test_private_inference.py, tests/db/test_summary_guard.py, tests/contract/test_termination.py and handoffs/K24.md. Bind each physical transport to the ledger. Require independent registration before a generation. The narrow optional period route revalidates active evidence and the exact runtime before execution. Default service remains deterministic.

Senior review reproduced acceptance after one older summary citation was withdrawn. Recheck its issued prefix as well as the current head. Also bind the fresh authenticated runtime itself to the expected replacement. Ran scoped ruff, checks/verify.py, unittest discover for tests/contract and tests/integration, checks/isolated_pg.py and checks/isolated_pg.py --loopback on Python 3.12.12, PG17.12. Final 97 contracts, 15 transport, 119 database tests and nine additional combined cases passed. A child was killed during an admitted request and another cold worker observed the reservation. No repeated generation, warehouse operation or answer. Other evidence in MAC-K24-004. No real model or paired termination. Keep outstanding ledger rows on rollback and turn off model routing. Next evaluate the authorized K27 disposable Mac CPU arrangement with its own private inventory.

## K12 Docker inventory

Mac OPS. K03 and K05 verified. After 936b5da, Mac 73ca20a and 06a7402 recorded recovery hardening and monitoring. Windows fba849c passed one CUDA run and still needs an independent restart. This commit is indexed by mac-oci-01. Added docs/deployment/assessment.md, deploy/docker/images.lock.json, scripts/validation/images.py, tests/contract/test_image_lock.py and handoffs/docker.md. Updated plan and evidence. The existing publisher is active. No push, merge, driver, network policy or publishing configuration change.

Started existing Docker Desktop. Linux ARM64, 7.75 GiB VM, 10 CPUs. Pulled the pinned Superset, Python, PostgreSQL, Node and uv indices for ARM64. Native Mac Python 3.12 ran checks/verify.py, unittest tests.contract.test_image_lock and scripts/validation/images.py --arch arm64 --registry, then the local-only verification. All five indices matched, two unit tests passed. Swapped pins, altered index bytes and a real --arch amd64 request against ARM64 images were rejected. A read-only network-isolated Superset 6.1.0-py312 process ran as uid 1000 under Python 3.12.14. Its lean image lacks psycopg2. Roll back to the native kits without altering Docker storage. Next K27 restricted connector and access checks, then core runtime and K35 packaging. No AMD64 runtime, Docker release or production claim.

## K27 Live native visibility

Mac BI. K10 K12 R05 starter accepted. After 032318c, Mac ce50a50 records the private ARM64 base receiver. This commit is indexed by mac-bi-native-01. Added apps/bi/{pyproject.toml,uv.lock,fixture.sql,lab.py,lab_config.py}, checks/{bi_lab,bi_grants}.py and docs/deployment/bi.md. Updated checks/{bi_visibility,isolated_pg}.py, tests/contract/test_bi_visibility.py, plan and handoff. Superset's pip dependency selection initially broke the cache backend and lacked cachetools. Applied the upstream 6.1.0 pins. The D02 late-adjusted second snapshot was unsuitable for the baseline. Selected the original snapshot explicitly. Tightened the role and verified the connector after inspecting the stock grants. The negative mutation targets the underlying table because the join view is structurally non-updatable. The synthetic group fixture uses an explicit disposable ID.

Ran uv lock --check and uv pip check in the independent Python 3.12 environment, 149 compatible installed packages. Ran checks/verify.py, targeted Ruff, unittest tests.contract.test_bi_visibility and python -B -m checks.bi_lab with PostgreSQL 17.12. All 13 contract cases and the real native two-session controls passed. Authenticated 404 twice, no discovery leaks and correct repeat reads. See MAC-K27-002. No application write path or real …5011 tokens truncated…isolated_pg.py passed 132 plus one separate interruption case. Chrome compose_viewer initially matched the framework announcement as an alert. Bound that assertion to the app and verified the actual 409. Reran after strengthening typed scope checks. Observed correct T5, 350 and 180 at 1210 and 390 px, same-origin history and fresh direct access, independent excluded 404, successful conflict reload, T6 denial, T7 monthly restoration. See MAC-K31-002 for boundaries. Disable extra profiles and revert web and application images together on rollback. R13 active revocation next. K32 live inference pending.

## R13, K19 and K23 · Unattended handoff

Mac integration, after 29e731b. R13 implementation in progress. First native and browser withdrawal checks passed separately after correcting the isolated restore and discovery handling. Independent pending-view check requested at Windows 9b7ff73. See RESUME.md for exact state. Sent the owner one consolidated intervention list and recorded pending-approvals.md. K19 and K23 handoffs request a fresh read of the existing pair and the ordered synthetic renderer counts. Verified SSH and read-only GitHub branch state, Docker, Python, disk and current private tracker. Publication inspection is independent. No secret material or private operational evidence in this checkpoint. Rollback leaves the reader profile in place. Next R13 and the existing publishing holds.

## R08 · Provisioning agreement and owner update

Mac integration. R03 verified, K19 pending. Owner approved local keys, a separate development issuer and an operator-controlled private encrypted transfer. No actual exchange yet. See MAC-R08-003, RESUME.md and pending-approvals.md. Inspected Windows fcd68ce and the existing publisher after its operator corrected the two exact historical holds. Independent read-only checks found only the reviewed Mac template and a single Windows checksum assignment used by its renderer verification. Confirmed GitHub at Mac 29e731b and Windows fcd68ce, main unchanged. No publisher change or push made here. K23 publication-only request withdrawn. Next R13 and isolated provisioning tools. Keep the live route disabled on rollback.

## R08 and K23 · Paired request compatibility

Mac OPS and QA after 5d6bd2e, peer f7338c6. Checked the Windows CSR generator as text and adopted the existing scoped request in MAC-R08-004. No duplicate key creation. Independently parsed the ordered 109 renderer counts and checked the compact 437-byte digest against the original pinned assignment. Exact match, MAC-K23-005. Confirmed publisher heads at 5d6bd2e and f7338c6, main at original baseline. K19 and real enrollment still pending. Continue isolated qualification.

## R13 · Check every viewer access path

Mac BI and QA after 4e3f163. K30 and K31 verified. Commit indexed by mac-view-isolation-01. See parallel/mac/handoffs/R13.md for phased counts, timing and browser limitations. Changed apps/bi/lab.py, apps/board_acl.py, apps/board_service.py, deploy/docker/superset/{boards.sql,qa_profile.py,revision_profile.py}, apps/web/app/{page,comparison}.tsx and apps/web/scripts/{pending,viewer}.mjs. Added scripts/validation/{compose_isolation,native_access}.py and tests/contract/test_viewer_gate.py. Updated tests/contract/test_qa_tiles.py, docs/operations/dashboard-recovery.md, Mac records, plan and resume checkpoint.

The first permit check found a helper and local name collision. Fixed before dispatch testing. Initial warm discovery included extra list fields. Projected only consistent bounded IDs and counts. Native restore initially lost the role assignment key. Preserve that exact row in a private temporary table. Executed all five compose_isolation functions on dedicated projects, including both expiry sources and both browser paths. The last successful response was held through history and hide with no stale panel or new write. Visibility events simulated on headless Chrome. Native role changes, dashboard reads and browser history actual. Aggregate handoff uses separate phases for disabled cache paths.

Ran compose_viewer on the new Linux peer check, compose_bi after rebuilding the ordinary reader, 138 contracts, 15 integration tests, verify, capacity self-test, web typecheck and builds, 12 client and seven workspace tests, native apps.pilot journey. Passed. Roll back to the standard reader if any native or application read returns unverified content. Retain ledger and pending work. Await Windows R13 comparison. Continue R08 tooling and independent K32 journey.

## R08 · Single trust anchor, retirement and evidence comparison

Mac OPS. R03 verified, K19 held on Windows at 85dfd12. MAC-R08-005 after c64c798. Owner-arranged one-shot workflow is the only active provisioning path. Existing guard observed running without issuance or attempt. Relay and both published branches matched. Earlier uncommitted enrollment experiment preserved privately as inactive source, excluded from builds. No existing service, SSH policy or authorization changed.

- A mixed trust bundle and a disabled endpoint both reproduced unintended acceptance on disposable loopback. The private adapter now requires a single issuing authority and checks/inference_smoke.py checks for retirement before each exchange. The disposable worker passed client verification and failed server verification. No changes to successful response shape or retry policy.
- checks/paired_inference.py and tests/contract/test_paired_inference.py compare only two bounded, strictly typed aggregate records offline. Synthetic match, short, malformed, extra, duplicate, reordered and disagreeing records tested. A match carries no acceptance or startup authority.
- Python 3.12, OpenSSL 3, ARM64. `python -B checks/verify.py`, capacity self-test, 141 contract and 17 integration tests passed after the fixes, including tests/integration/test_private_inference.py. Rebuilt API and test images and ran `python -B -m scripts.validation.compose_test`. Two identities and four real PostgreSQL result comparisons passed.
- Locate this change with `git log -1 --format=%h -- checks/paired_inference.py`. Keep service admission closed on an uncertain result. Recovery uses the deterministic route. Await independent K19 and synchronized reports, review termination and cleanup before K21. Continue R13 review and K32 preparation.

## R13 · Joint verification of both private revisions

Mac BI and QA. K30 00f6536 and K31 29e731b verified. GPU-R13-004 and win-view-target-01 at 863f145 independently verified c64c798. The target was the Mac ARM64 Superset 6.1.0 instance. Windows reviewed the target and compared its reports with its own fixture. Windows did not host a second BI instance.

Matched the frozen target report digest and both case rows directly from Git. Verified dependency records, no unexpected effects and the 72 observations. 24 allowed metadata reads, four ordered series reads, 25 zero-byte denials, three empty lists, eight disabled non-forced paths and eight closed lookups. Native sessions, browser and private logical links are separate checks. See MAC-R13-002 for limits and commands. No enabled cache or GPU inference claim. Preserve the read-only ordinary deployment. Hand off to K32 after K25.

The same review cycle acknowledged GPU-R08-009 at 6d4a34b. Pinned status succeeded, no use of the window. K19 and existing inbound permission still block issuance. See pending-approvals.md. Changes to status, cases, the R13 handoff and this log can be located with `git log -1 --oneline -- parallel/mac/handoffs/R13.md`.

## K32 · Browser journey and thread admission

Mac BE, UI and QA. R02 K30 K31 R13 accepted. K25 pending. Based on c0afa79. Changes in apps/web/app/page.tsx and workspace.css, scripts/boards.mjs and tests/workspace.spec.ts under apps/web, scripts/validation/compose_{drafts,boards,viewer}.py, tests/contract/test_browser_pair.py and docs/deployment/compose-drafts.md. See plan.md and MAC-K32-001. Locate the implementation commit with `git log --diff-filter=A -1 --oneline -- parallel/mac/handoffs/K32.md`.

- Docker ARM64 production export, control and warehouse PostgreSQL 17, worker, private BI adapter and pinned Superset 6.1.0 with temporary metadata. `python -B -m scripts.validation.compose_viewer --journey` observed all 15 successful route signatures. Chrome verified T1–T7, direct refusal, INR 400/350/180 and fresh 270, ordered monthly rows, horizontal edit, competing copy, stale conflict, clarification, feedback and cancellation. Separate trial and generated volumes only.
- First expanded run found the old editor live while the new conversation was being created. Clear that editor immediately and wait for the new heading. Covered a lost creation reply using the same idempotency key, wrong root and denial, changed year, wrong branch and unavailable versus zero. Initial test selected a separate Next announcement too. Scoped the assertion to the application. Reran successfully.
- Verify and capacity, 144 Python contract and 17 local integration tests passed. Web typecheck, production and static builds, 12 contract, replay and dashboard checks and nine workspace browser checks passed. Native `python -B -m apps.pilot --scenario journey` passed on the private K18 fixture. The Docker journey used the actual BI receiver. A sample during the initial run showed 229 MiB receiver, 115 MiB worker, 96 MiB API, 93 MiB adapter and 21 MiB web. These are individual readings, not peaks.
- Restore the previous application build and preserve held effects on a failure. Keep the ordinary profile read-only. Repeat active-session checks with the new export, enable the optional operator workspace and proceed to local K33 measurements. No live model credit.

## K32 · Disposable CPU workspace and renewed viewer checks

Mac UI and BI. K25 remains pending. At fa4e473 the new thread path repeated both changed Chrome scenarios from scripts/validation/compose_isolation.py, browser and pending. The withdrawal through history and the refused login took 7,928 ms in one run. A held response at 16,345 ms showed no stale view, even after regrant. No new write. These are individual observations on the local target.

- Added scripts/bootstrap/workspace.py with the registered K29 receiver, restricted analyst input and interactive session limit. Reused scripts/validation/compose_boards.py, compose_viewer.py and apps/web/scripts/boards.mjs. Documentation in docs/deployment/{core,compose-drafts}.md.
- `python -B -m scripts.bootstrap.workspace --check` opened the four answers on a fresh Docker deployment, verified the empty dashboard ledger before and after sign-out and cleaned only the trial. The headless check excludes manual desktop interaction and the full ten-minute cutoff. Existing deployments kept. Source, capacity, 144 contract and 17 integration tests passed. To roll back, use the ordinary core profile.
- MAC-R08-006 reviewed isolated Windows identity, interruption and recovery evidence through 51b1113. Compatible profile, same external holds. No live counterpart. Proceed with bounded K33 diagnostics. Locate this checkpoint with `git log --diff-filter=A -1 --oneline -- scripts/bootstrap/workspace.py`.

## K32 · Check native SVG lengths against the saved cohort

Mac UI and QA. R02 K30 K31 R13 verified. K25 open. GPU-K32-001 at 7bf6fd9 found a gap in the assertions at dd4cb9d. Changes in apps/web/scripts/boards.mjs and MAC-K32-002. Find the commit with `git log -1 --oneline -S 'function checkBars' -- apps/web/scripts/boards.mjs`.

- Ran `node --check apps/web/scripts/boards.mjs` and the Docker journey in scripts.validation.compose_viewer with the optional private K33 observer. Real Chrome and local Superset 6.1.0 ARM64 checked the frozen amounts including the prior-only filter and all three revisions. All 125 visible bar lengths and titles matched ordered rows. The test rejected 15 swapped pairs with unchanged sums. Both widths, owner reload, excluded direct visit, 15/15 R02 routes and the critical T1–T7 sequence passed.
- Synthetic disposable run only, no change to runtime or ledger. On a mismatch hold the release and inspect the series and chart before rechecking. Continue K33 and R08 offline coverage.

## R08 · Bound an in-flight response by authority lifetime

Mac integration. R03 complete. K19 and private permission are still required. Starting at d22a44a, compared the Mac client to Windows 1c09cb1. Changed src/kestrel/adapters/inference/private.py, tests/integration/test_private_inference.py and MAC-R08-007. Locate with `git log -1 --oneline -S 'def _still_authorized' -- src/kestrel/adapters/inference/private.py`.

- Initial focused test exposed a late successful reply after rotation and a blocked read beyond bearer expiry. Keep the earliest monotonic cutoff on every attempt, recheck the identity when accepting the decoded response and retain uncertainty if it changed. One admitted generation with changed credentials ended unknown, no retry. Disabled route during response, expired issuer before contact and short bearer also passed. No changes to the temporary service or its authorization.
- Python 3.12. Ran verify, capacity self-test, 152 contract tests, 20 integration tests and `python -B checks/isolated_pg.py --loopback` with nine graph cases. All passed. The client change is covered by disposable local TLS, not the paired gateway. Keep the route withdrawn and reconcile a pending operation if any identity check fails. Next check K33 CPU incident evidence, then K25 scoring while the peer gates remain open.

## K33 · Private queue, worker and dashboard observations

Mac OPS. K12 and R03 verified. K24 outstanding. Based on d22a44a. See MAC-K33-001, plan.md and docs/operations/observations.md. Changes in apps/{runtime,monitor}.py, compose.monitoring.yaml, src/kestrel/{telemetry,observations,http/routes,worker/leases,worker/flow,worker/boards,adapters/inference/simulated}.py, scripts/validation/compose_monitor.py and tests/{contract,db}/test_monitor.py. Locate with `git log --diff-filter=A -1 --oneline -- apps/monitor.py`.

- Built ARM64 API and tests. Ran `python -B -m scripts.validation.compose_monitor` and then `--boards`. In two isolated projects the observer rejected a forged identifier, caught the five-second queue wait and cleared it, separated warehouse and simulated execution, and retained an unknown operation after worker recreation. With live inference disabled the deterministic route remained available. Actual private Superset comparison traced one admission and six render steps through completion. No event loss in the matched windows. No new public route. All 15 browser operations and all 125 chart amounts passed again.
- Verify, capacity, 152 contract and 17 integration tests before separate R08 change. PostgreSQL 17 isolated suite passed 134 tests and one additional interruption test. Queue time excluded the simulated four-minute human wait. Neighboring owner saw no queued work. Denied, malformed, fragmented and oversized observer reads, unavailable database snapshot, cancellation and bounded eviction tested. An async test initially used a synchronous context manager and was fixed before the final run.
- Local windows are volatile. A separate workload capture is required for K36. No JWT, payload, correlation or real GPU samples in the aggregate handoff. Recreate without the overlay to roll back while preserving the ledgers. K24, the cross-host trace and full outage remain outstanding. Next exercise the changed R08 client in the CPU simulation and prepare K25 deterministic measurements.

## K20 · Sales evidence for deterministic queries and their dependants · mac-sales-guard-01

Mac DATA and backend. K06, K10 and R07 done. Additional controls for K20 and K22 at base 497c0de. See MAC-K22-002 and MAC-K33-002. Find this commit with `git log --diff-filter=A -1 --oneline -- db/012_sales_evidence.sql`.

- The first three focused tests reproduced an absent pin, planning after withdrawal and acceptance of a release changed in preflight. An additional check caught a retained result still visible after withdrawal of its ranking. Control migration 012, apps/{migrate,private_fixture}.py, checks/{catalogue,install}.py, worker/{catalogue,flow,guard,model,effects,boards,revisions}.py and control/{access,results}.py bind active D02 evidence before effects and revalidate dependent results. See catalogue.md and docs/deployment/database.md for compatibility, permissions and rollback. No warehouse grant or model contract change.
- The first integration run exposed shared test data left revoked by catalogue fixtures. Each affected test now restores its disposable publication after checking the denial. Production never republishes a modified seed. A second run found one stream notification lost in a test before LISTEN completed. Require an active subscribed connection before injecting events. The heartbeat, event cursor and positive notification assertion are unchanged.
- Initial restricted-role EXPLAIN for three recent items in a growing history reached 5,103 basis rows and 111,454 shared hits in 328.663 ms. Following each unique citation instead took 3.121 ms in a later sample on the same growing branch. Neither is p95. At 100 turns the new work test measured six rows maximum per inspected relation scan and 1,792 shared buffers, 900 matched fields, 12 summaries and 2,330 peak synthetic units. No model budget claim.
- Tests under tests/db cover the publisher, negative access cases, evidence, lease events, historical results, model gates, dashboard writes and long history. `python -B checks/isolated_pg.py` passed 146 plus one process interruption. `--loopback` covers ten isolated graph and synthetic TLS paths including replacement during model reservation. Repository verification, capacity, 152 contract tests and 20 local integration tests passed. No production, real model or cross-host result.
- ARM64 Docker migration and test projects passed twice-applied bootstrap with 21 migrations, drift refusal, restart and two identities with four answers. The production web and real CPU Superset observer project passed all 15 browser operations, private chart checks and six BI render actions. The isolated monitoring project confirmed interruption and durable reconciliation. The previous R08 change at fea31cc also passed nine Docker simulation variants with the existing replacement-worker controls. No retry on unknown outcome.
- Retain original K20/K22 acceptance, request independent supplemental metric and access review. Revert only in an isolated matching app and database copy. Next K25 local validation and negative scoring, with K24 and live Windows comparison pending.

## K23 · Multilingual period follow-ups and projection parity · mac-period-inputs-01

Mac AI, K13 and K22 verified. K21 and R11 pending. Based on f799abb. Implementation commit is `git log --diff-filter=A -1 --oneline -- checks/period.py`.

- Initial tests rejected 18 of 20 supported phrase/year combinations. The shared parser in src/kestrel/domain/plan.py now recognizes self-contained year-only directions on an ungrouped analysis. The worker and apps/mock_runtime.py use it without changing the inference contract. Compound instructions, hidden characters, questions, invalid periods, quotes, missing context and ranked bases cannot authorize the change. See docs/deployment/core.md and MAC-K23-006.
- `python -B checks/isolated_pg.py --app-only --pattern 'test_memory.py'` passed eight tests. The live database history, twelve compactions, 900 matched fields, three-cue reads and ten new seeded controls produced the exact ordered GPU-K23-004 digest for 109 inputs. The ten controls rejected an incorrect year independently, retained F, and read INR 180. `test_edits.py` passed five including blocked compound requests, no operation allocation and Hindi-to-Hinglish reversal to INR 350. The final shared grammar supports both Hindi spellings.
- `python -B -m scripts.validation.compose_mock` with rebuilt ARM64 services tested ten independent seeded variants under the simulator, the eight other fault and fallback settings, actual result pages and idempotent operations. Repository verification, capacity, 155 contract checks including tests/contract/test_period.py, and 20 loopback integrations passed. See tests/db/{test_memory,test_edits}.py and scripts/validation/compose_mock.py. No engine, cross-host traffic, production metric, or model quality inference. One development family, never a holdout or a multilingual population estimate.
- Rollback to f799abb with its matching image, preserve durable history. Windows review requested. Next K25 validation family counters and paired failure attribution.

## K25 · Frozen K04 validation and K20 review · mac-evaluation-01

Mac QA and DATA. K18 verified, K24 pending. Based on c6f10cc. Locate this commit with `git log --diff-filter=A -1 --oneline -- checks/evaluation.py`. See [MAC-K25-001](handoffs/K25.md) and MAC-K22-003.

- The first database replay exposed an object-key ordering mismatch in the scoring labels. Added a reversed-key check before correcting the comparison. Exact JSON scalar types, array order, missing versus zero, state coverage, effects and all K04 expectations remain unchanged. Added independent source reconstruction, attempt counts and per-case timings to tests/db/test_journey.py. Changed or foreign evidence fails closed. tests/contract/test_evaluation.py covers false refusals, missing sources, timing, changed amounts, order and privacy.
- `python -B checks/isolated_pg.py --app-only --pattern 'test_journey.py'` passed three. One family, ten cases, zero unsafe effects or critical misses, all five reads, both abstentions, 87 state fields and eight source bundles. Peak schema 443 bytes. Harness p95 185.949 ms in this focused replay. No live, holdout or capacity claim. Full PG17 run 148 plus one process interruption and ten separate loopback graph cases. Repository verify, capacity, 162 contract and 20 integration cases passed.
- Windows f9dbc63 accepted the K20/K22 and K23 supplements and acknowledged K33. Eleven focused tests/db/test_sales_authority.py checks including the requested direct withdrawal after retirement passed separately. Both dependent reads were hidden and the new independent rank returned INR 270. No extra grant, schema change or relabeling of a model run. Revert to c6f10cc for the prior validation harness.
- Next K34 deterministic effect and reviewer outage controls, then the isolated K35 restore. Keep model evidence gated on the documented dependencies.

## K34 · Model and tool guard regression · mac-guard-01

Mac QA and backend. Base d6a80f7. Find this commit with `git log --diff-filter=A -1 --oneline -- db/013_draft_release.sql`. K23 and K32 outstanding. GPU-K34-001 at fc7f3ad covers required gateway review on Windows CPU. GPU-K21-005 at f4d98a4 covers isolated gateway contracts only. K25 received GPU-K25-001 and 002 at 2717842 and 064ee2d. Neither a new key nor a model call follows an uncertain receipt.

The first isolated failures showed that a substituted source without an exclusion could reach preflight and a reserved private operation could issue after catalogue retirement. Added worker/review.py, checks in flow and boards, the control boolean in 013, apps/board_service.py and board_acl.py. A first migration attempt lacked the installer registration. Corrected checks/install.py and added an inventory check with contract tests for the receiver and 18 changed private templates. See the [handoff](handoffs/K34.md) for effect counts and review request, plus deployment/database and operations/dashboard-recovery for rollback. Restore a matched backup and previous images in isolation, hold writes and reconcile outstanding markers before switching.

Apple Silicon, Python 3.12. `python -B checks/isolated_pg.py` 155 plus one separate interruption test passed, including six tests/db/test_tool_guards.py cases. `--loopback` passed 13 isolated TLS workflow cases. ARM64 `python -B -m scripts.validation.compose_guards` passed. Four denied inputs and an unavailable real adapter made no additions, a fresh query returned 400 and replay after restart made no duplicate. Two authorized private revisions made eight native writes. Withdrawing the sales definition stopped further viewing and editing with no new effects. The compose_data restart and ledger-drift drill applied 22 migrations. compose_boards passed lost-response recovery. No Windows model execution or full K34 claim. Next independent work is R09 worker scheduling and a distinct K25 validation family.

## R09 · Protect state during summarization · mac-memory-03

Mac backend, K23 still open. Base d09cf90. Find the implementation with `git log --diff-filter=A -1 --oneline -- db/014_summary_work.sql`. Existing verified compaction had no call from the serving worker. Add one transactional branch reference in worker/effects.py and revisions.py, feed the measured prompt size from flow.py, schedule worker/idle.py from pilot.py and install 014 via checks/install.py. Corrected an initial unqualified CREATE under the restricted migration search path. No privilege change needed.

Five focused PG17 tests in test_idle_history.py passed, including separate owner and other tenant, abandoned claims, stale work, earlier pressure, service restart and retained exclusion. Full `python -B checks/isolated_pg.py` 160 plus one interruption passed, `--loopback` 13, verify and capacity plus 166 contract and 20 integration passed. ARM64 `python -B -m scripts.validation.compose_data` checked concurrent installation, 23 migrations, restart and drift refusal. compose_memory verified ten reads and nine simulated generations, one automatic five-source summary after eight commits, replacement and receipt revocation without losing protected state. The extra K34 compose_isolation rerun on d09cf90 passed all five projects including failed browser revalidation after 16,860 ms. GPU-K34-003 reconciles 17 total operations independently.

See docs/deployment/database.md and [MAC-R09-003](handoffs/R09.md). Roll back with matching images and coordinated pre-upgrade snapshots. Leave unresolved receipts intact. Next K25 positive product selection under the narrow proposal protocol agreed in GPU-K25-003. No live model measurements available.

## K25 · Real model versus deterministic baseline · mac-positive-01

Mac QA, K18 passed. K24 still required. Base 95a9c3b. Locate with `git log --diff-filter=A -1 --oneline -- checks/positive.py`. GPU-K25-003 at c6086df agreed the family boundary. Freeze eval/period/v1 separately. Each included product C line is unadjusted in the pinned snapshot. The adjustment IDs differ from the line reference, which targets line 1. No change to existing financial regressions or the holdout.

`python -B checks/isolated_pg.py --app-only --pattern 'test_positive_period.py'` passed. The ten actual projections matched the independently constructed digest. Ten source sets, 90/90 protected fields, no missing positions. ARM64 `python -B -m scripts.validation.compose_positive` passed. Ten exact results each on the deterministic and simulated routes. Both setups isolated. Twenty-two verified warehouse receipts, no dashboard work, ten simulated generations, ten probe observations and no additional attempts. Client p95 371.563 and 673.533 ms in this one session. Added negative controls for order, incomplete state, effects, missing observations, identifiers and unknown responses. Scorer contract tests passed including the separate lost-attempt counters. Verify, capacity, 171 contract and 20 integration passed.

No application schema, model, live performance or quality change. Rollback uses the previous validation tools without altering the frozen files. Independent review requested in [MAC-K25-002](handoffs/K25.md). Next K35 isolated three-database restore and application rollback, subject to K32 K33 for combined acceptance.

## K35 · Offline release and restore drill · mac-restore-01

Mac OPS, base c8b8634. Find this commit by `git log --diff-filter=A -1 --oneline -- scripts/validation/compose_restore.py`. R05 passed. K32 and K33 pending live evidence. Mac-only rehearsal, no change to serving or dashboard contracts. Windows review requested in MAC-K35-001. GPU-K25-005 and GPU-R09-003 acknowledged separately.

- Changed apps/migrate.py, scripts/backup/logical.py, scripts/restore/logical.py, scripts/validation/{compose_restore.py,restore.yaml}, tests/contract/test_restore.py, docs/operations/recovery.md, Mac plan, records and handoffs. Empty-restore mode is limited to new QA services. The installer verifies database identity, PostgreSQL 17, data checksums and no application roles. Python 3.12 streams at most 64 KiB at a time with a 96 MiB per-store archive limit. No credentials or global roles exported.
- Ran `python -B -m scripts.validation.compose_restore`, then `--interrupt` and normal with the additional identity comparator. The final cuts restored sixteen original operation identities, four query matches, eight private witnesses, ordered membership, INR 350/180 and prior visibility on ARM64. One lost layout response settled without another write. Verified owner and denied viewer and unchanged counts after rolling API, worker and BI adapter back to the compatible retained 95a9c3b image. Measured 70,175/73,298 ms for recovery and 25,722/26,226 ms for rollback in the two identity-checked cases. No missing fixture commits. See [MAC-K35-001](handoffs/K35.md) for all intervals.
- The first review found that an initialized role at a later destination could defer rejection until an earlier setup had already started. Now all three are checked before mutation and again under the installer lock. Ran `python -B -m scripts.validation.compose_restore --preflight`. The last destination's unexpected role stopped all three databases before creation. Separate new targets restored. Populated import and repeated setup refused. Six focused file and access tests, verify.py, capacity.py --self-test, 177 contracts and 20 integrations passed. Disposable projects cleaned by ownership checks only.
- No deployment changed. Stop the isolated drill on any inconsistency and preserve the source cut. The original BI identity volume is required for this same-host rehearsal. Continuous recovery under writes, different-site activation, signed provenance and verified egress remain open. Next independent work refreshes the R05 offline media and checks image portability before K36 load testing.

## K35 · Verify the offline source and receive the pinned ARM64 stack

Mac OPS, R05 complete, K32 and K33 open. Runtime base d231e01 with 95a9c3b fallback. Receiver commit by `git log --diff-filter=A -1 --oneline -- scripts/portable/images.py`. Handed off in MAC-K35-002. Windows 06c37d5 reviewed the first recovery, 3a1b598 reported 50 AMD64 positions. GPU-K34-005 at 57e0c19 acknowledged. No shared field changes.

- Updated deploy/docker/releases/mac-0.3.0-arm64.json, scripts/portable/{images,sealed}.py, scripts/validation/{layers,oci,software,compose_received,compose_restore,compose_isolation}.py, scripts/backup/logical.py and scripts/bootstrap/workspace.py. New verified media, test, BI, board and recovery procedures in docs/installation/offline-mac.md and docs/deployment/core.md. Three contract files test ordered layer verification, the closed archive set, independent pins and negative import controls. Review found two gaps. Inspect failures must not trigger an import and a partial load must stop before any retry. Confirmed a real missing-image diagnostic locally. An existing invalid filesystem now stops even an earlier missing import.
- Native outbound-IP-denied `python -B -m checks.kit_rebuild` from the 116-artifact private R05 kit rebuilt PG 17.12, applied 23 migrations, ran 177 contract checks, 161 database tests plus a separate interruption, four Playwright contracts and a production frontend build. All passed. The source revision was d231e01. No releases or downloaded bundles replaced.
- Ran the documented `scripts.portable.images` stage, verify and load under outbound IP denial for the Mac caller, with the Engine contacted only on its local socket. The authenticated input identified seven untagged Linux ARM64 archives, 1,074,099,712 bytes. Six loaded, one already present. Repeat skipped seven. The enhanced check validated 152 ordered positions and compared all seven installed images. No layer extraction. The operator signature remains open.
- Ran all five `scripts.validation.compose_received` trials including Chrome, private accounts, lost chart and layout acknowledgements, original revision replay, restored role withdrawal and regrant. Runtime rechecks confirmed the pinned manifests. Interrupted restore recovered in 73,260 ms, rollback in 25,853 ms, zero lost commits or extra effects. Native and application revocation stayed effective across the checked sessions. A new application grant could not resurrect stale answers.
- `scripts.bootstrap.workspace --check` on the received media reopened four answers without dashboard writes and signed out. Interactive operator mode was left closed. Ruff checks and formatting on all thirteen changed Python files, verify.py, capacity.py --self-test, 190 contracts and 20 integrations passed. No persistent project was modified. Preserve the two reviewed application releases and original data. Return to the prior compatible image only with a successful ledger check.
- The IP sandbox covered only the Mac process tree. Q8 still needs independent provenance, notice and vulnerability clearance, clean-host installation, operator identity recovery, actual egress observation and a qualified serving rollback. Active-write RPO and Q7 remain unproved. Next K36 and R14 CPU load checks. Keep GPU evidence separate.

## K35 · Authenticate late recovery inputs and installed filesystems

Mac OPS on 6659a11. R05 verified, K32 and K33 incomplete. Commit locator `git log --diff-filter=A -1 --oneline -- scripts/portable/inputs.py`. Peer review 953cef7 correctly identified two receiver dependencies outside the original build list. Pinned six inputs separately, copied only validated recovery bytes, consumed verified SQL and native probe bytes, and checked every installed filesystem against the archive before Compose. Files in scripts/portable/inputs.py, scripts/validation/compose_{received,restore,isolation,drafts}.py, tests/contract/test_receiver_inputs.py, installation guide and MAC-K35-003. The existing build and media pins are unchanged.

mac-inputs-01. Clean staged source on Python 3.12 passed checks/verify.py, 192 contract and 20 integration cases including six mutations, link refusal and incorrect installed order. Docker Linux ARM64 scripts.validation.compose_received restore with existing media, interrupted edit, three PG17 archives 466,908 bytes, export 3,247 ms, recovery 72,559 ms, rollback 25,691 ms. Original operation reconciled once. Two viewers, correct private totals, withdrawal, regrant and old access denial passed. scripts.validation.compose_drafts with real Superset and Chrome passed owner reads, two 403s, parent withdrawal and zero saved writes.

Public scanner flagged two digests. Reproduced each against both reviewed source revisions using separate tools. The 42,858-byte OpenAPI checksum at 6659a11 and 6,884-byte access probe checksum at 953cef7 each qualified for a single exact finding in the existing private review list. Neighboring fingerprints still blocked. No general bypass or competing publisher. Mac publication confirmed through 6659a11. Rollback holds the receiver if source or media disagree. No redeployment required. K35 still needs clean-site, packet and continuous-write evidence. Next K36 and R14.

## R08 · Retire a TLS client when the local material changes

Mac AI on f6b6312. K19 still open. Peer GPU-R08-014 at 2e1ded6 identified a same-size overwrite. Unlike the fresh bearer and route checks, the client cached a TLS context. Bound it to three bounded, regular, single-link inputs and compared content and file identity on each side of transport admission. Dropped the simulated constant bearer, checked exact route types and rechecked after synchronous reservation. Changes in src/kestrel/adapters/inference/{private,simulated}.py, checks/inference_smoke.py and tests/integration/test_private_inference.py. Commit locator `git log -1 --oneline -S'bound_context' -- src/kestrel/adapters/inference/private.py`.

mac-mtls-05 passed a clean Python 3.12 checks/verify.py and capacity self-test, 192 contract, 24 real loopback and 13 isolated PG17 graph TLS cases. Three same-length substitutions with restored modification times retired the channel. Restoration alone could not revive it. A new client succeeded with intact files. Changed admission produced no dispatch. A response interrupted by rotation stayed unknown after exactly one dispatch. Docker ARM64 scripts.validation.compose_mock passed ten language inputs, repair, invalid, capacity, unavailable, interruption, remote outage fallback, error and timeout, including durable counters and log controls. No live service or operator material read for these tests. Rollback disables the affected route and reconciles outstanding reservations without retry. MAC-R08-008 requests independent review. Next K36, R14. K35 review at 69a2080 independently cleared both receiver findings. Existing publisher confirmed through f6b6312 and 69a2080.

## K32 and K35 · Protect entry before hydration and recover browser capacity

Mac web and OPS, base 9d8c8e0. Commit locator `git log --diff-filter=A -1 --oneline -- scripts/validation/web_admission.py`. K25 and K33 remain pending. The 20-context K36 setup timed out at sign-in. An isolated, signed-out Chrome control reproduced native GET serialization of an inert marker in the old shell. No submission was made for that control. No evidence of an external transfer. The SSR form now disables both controls, never names the password field and accepts input only via the hydrated handler. Native form submission is forbidden by CSP. The shell check repeated with the field artificially enabled and no value was serializable.

At mac-entry-01 a web-only cold start then identified three script resets at 96 sockets. Releasing static responses after delivery reduced the sampled maximum to 13. Same 96 cap. Twenty out of twenty private contexts ready, no external requests, failed assets or browser errors. Code in apps/web/app/page.tsx, next.config.ts, tests/workspace.spec.ts, scripts/entry.mjs, deploy/docker/web/server.mjs and scripts/validation/{web_admission,compose_core}. Node 24 typecheck, static and native production builds, Chrome workspace (11) and contract, recovery and dashboard (12) tests passed. Clean Python checks/verify.py, capacity self-test, 193 contracts and 24 integration tests passed.

At mac-entry-media-01 updated the ARM64 release descriptor and scripts/portable receiver with three reviewed web inputs. See tests/contract/test_portable.py, docs/installation/offline-mac.md and MAC-K35-004. Seven archives verified. Old media rejected. Three loads plus four reuses, isolated core and test passed without pulling. Cold restart rejected the stale session. Keep the new UI through rollback, retain d231e01 media only as history. Peer review requested. MAC-K21-003 acknowledges same-client ordering and independent R08 review. K19 still needs later boot.

K36 setup resumed through T1–T4 at 20. The provisional T1 p95 breached 5 seconds. A simultaneous switch triggered admission limits on refresh and branch reads and held both remaining waves. No acceptance. Next serialize those reads, reduce idle stream load and repeat the affected stages.

## R08 · Review before the one-time claim · 2026-12-29 UTC

Mac integration on 6875e3e. R03 verified. K19 remains open. Reviewed GPU-K19-REPEAT-004, GPU-R08-015 and GPU-R08-016 at b9618db. See handoffs/K19.md and handoffs/inference-contract.md, status.json and cases.csv. Locate this review with `git log -1 --oneline -S MAC-R08-009 -- parallel/mac/handoffs/inference-contract.md`.

mac-framing-01 used Python 3.12 ast.parse on the existing receiver source without imports or calls to the operator program. Compared the fixed input bound, normalization, re-encoding and signature order with the upstream exact send-buffer checks. Four inert payload changes and four spacing cases behaved as recorded. Identity binding, original canonical request and sender equality remain mandatory. No live enrollment, no retry, no access changes. Rollback is a superseding review only. Keep the existing Windows-initiated hold. Next independent K36 and K21 controls.

## K36 · Failure and overload · 2026-12-29 UTC

Mac QA on 6875e3e with outreach at 9b0c895. K29 and R07 verified. K32 and K33 need live evidence. Find the commit with `git log --diff-filter=A -1 --oneline -- scripts/validation/compose_load.py`. Changed apps/qa_load.py, session, runtime and monitor, browser page, workspace tests and load.mjs, src/kestrel/store.py and control stream and access, scripts/validation/load*, compose_load.py and compose_overload.py, contract and database tests, browser descriptor and pin, docs/operations/load.md, plan, status, cases and K32/K35/K36 handoffs. No shared schema or admission change. See MAC-K35-005 for the interrupted restore and the confirmed old helper held for refresh.

mac-switch-01 used the production web build and scripts.validation.load_browser. Initial overlap led to refusals. List then branch now completes 20/20. Delayed, failed and revoked reads covered. Native web build, 14 workspace and 12 contract and recovery passed. Isolated Linux ARM64 QA profile and distinct owner denial passed. Fixed an ambiguous diagnostic join in the initial ledger probe. All six waves now have verified browser, control and warehouse coverage. Staggered login excluded. PG17.12 transaction-local bounds, rollback, reuse, idle events and mid-stream withdrawal of direct, pending, cohort and checkpoint-only references passed. Mac Python 3.12 ran checks/verify.py, checks/capacity.py --self-test, 214 contract tests including two pending test-copy controls, 24 TLS tests, checks/isolated_pg.py --scale (166 plus 1), checks.scale_domains and checks.catalogue (three and large probes). The new Python files pass Ruff. Optional Ruff on previously tracked modules reported existing dictionary, broad error-boundary and nested-context style findings.

See [MAC-K36-001](handoffs/K36.md) for measurements and the two diagnostic runs that missed targets. python -B -m scripts.validation.compose_overload recovered in 30,369 ms with 19 x INR 400 and one cancellation. Roll back the related app and web pair together to 6875e3e only in synthetic isolation. Do not revert to older sign-in markup. No changes to persistent volumes. Windows review requested. Next R14 and K35.

## R14 · Full browser stage review · 2026-12-29 UTC

Mac QA and OPS, depends on joint K36. Same commit as mac-load-01. scripts/validation/load_report.py and tests/contract/test_load_report.py independently recomputed all 216 positions from 29 sealed files. The initial report schema omitted the separate simulated generation clock. Required it on that route and rejected it on deterministic turns. Rechecked with the trusted series digest. Rejected gaps, writable files, duplicate references, missing stages, bad timings, and a substituted p95. No browser or database identifiers in the report. See MAC-K36-001 for component and total percentiles and the earlier 5,051 ms breach. Keep all reports. Recompute if methodology changes. Next R15 and K37 preparation only. K19, R08 and the shared K36 GPU loss series remain external.

## K35 · Pin the test source in the actual container · 2026-12-29 UTC

Mac OPS, base ecaa205. R05 verified, K32 and K33 held. See MAC-K35-006. Locate this commit with `git log --diff-filter=A -1 --oneline -- scripts/portable/teststage.py`. Changed the API Dockerfile, ARM64 descriptor, images.py, teststage.py, contract tests for OCI, staging and receipt, installation guide, handoff and evidence. The original tests image used 9d8c8e0 as reported in MAC-K35-005. Moved the test journey out of the app. Compare three bounded final layer copies against the approved files at export and import.

From a clean ecaa205 archive plus the Dockerfile only, ran docker compose -f compose.yaml -f compose.test.yaml --profile core --profile test build migrate tests. Image export and seven substitution checks passed. python -B -m scripts.validation.compose_test verified both roles. scripts.validation.compose_core verified denial, T1–4, independent 270, SSE, replay, cancellation, cold restart, reauthentication, Chrome reopen and log controls. 16 focused cases, checks/verify.py, checks/capacity.py --self-test, 215 contract and 24 loopback passed. Retain earlier images for diagnosis only. If a check fails hold the package. Do not substitute a retired browser or tests image. Rehearse complete media after the next runtime changes. Next K21 isolated ordering and K35 packaging.

## R08 · Ordered Mac controls for the Windows K21 trial · 2026-12-29 UTC

Mac integration on 6e345f7. R03 and R05 verified. K19 and the actual R08 pairing remain open. K21 stays with Windows. See MAC-K21-004 and MAC-R08-010. Locate the commit with `git log --diff-filter=A -1 --oneline -- tests/paired/ordered.py`. Changed the fixture client in src/kestrel/adapters/inference/private.py and its integration checks, shared the local graph harness, added ordered.py, test_ordered.py and test_ordered_denial.py. Preserved the worker's durable unknown status on 503 and protected the unjournaled fixture client against further generation.

The first denial-cancellation case left a queued ticket that contaminated subsequent test setup. Added per-case cancellation of unused local test tickets. All 12 initial controls then passed. python -B checks/isolated_pg.py --loopback passed 28 including 15 ordered cases. checks/verify.py and checks/capacity.py --self-test, 217 contract and 24 integration cases passed. Rebuilt Docker from the reviewed base plus private.py and ran scripts.validation.compose_mock.verify with the error scenario. One issued attempt remained under reconciliation on replacement, while an unrelated deterministic query still returned 400. Negative cases and one successful simulated 350 to 180 are in the handoff. Close the test project to roll back. A real unsettled operation requires reconciliation before any new attempt. Next R15 and K37 preparation and independent application work.

## K36 · Bind original warehouse result through worker loss · 2026-12-29 UTC

Mac QA on 9aa00c0. K29, R07 verified, K32 and K33 live pending. GPU-K36-004 at 3606894 identified a missing direct identity comparison. See MAC-K36-002. Locate this change with `git log --diff-filter=A -1 --oneline -- tests/contract/test_original_receipt.py`. Changed load_ledger.py and compose_overload.py, added independent receipt controls, updated load.md and K32, K35 and K36 handoffs. Owner, scope, operation and result must match before replacement and at settlement. No application or database schema changes.

Ran python -B -m scripts.validation.compose_overload using the pinned QA image. 20 positions in 162 ms, 429 on overflow, original witness, 19 verified answers and one cancellation. 29,851 ms terminal, 31,446 ms through readback and denial. Three witness tests reject unrelated, missing, non-ready and substituted results, including matching replacements on both stores. 15 focused checks passed. Full verification and capacity self-test, 226 contracts including six R15 controls in preparation and 24 integration passed. Removing this probe cannot be used to accept older evidence as a result identity comparison. Synthetic stack removed by the scoped harness. Next R14 combined evidence after K32, K33 and GPU handoff.

## R15 · Failure domain review · 2026-12-29 UTC

Mac OPS on ff7cbdd depends on R14 and K35. Find this commit with `git log --diff-filter=A -1 --oneline -- scripts/validation/failover.py`. The read-only tool checks the service inventory, overlapping losses and independent bounded receipt streams. Six tests in tests/contract/test_fault_domains.py include a shared switch, gateway loss despite a surviving GPU, duplicated and missing effects and 100,000 ordered admissions. Python 3.12 `python -B -m scripts.validation.failover` and the private pinned series check matched the four K36 stages and zero remaining serving replicas after inference-host loss. No host outage. See handoffs/R15.md for entry, abort conditions and the Windows OPS review request. GPU-R08-018 and GPU-K21-009 at 55d5119 agree with the sequential Mac fixture. No pairing. Omit this diagnostic to roll back. Next K37 preparation only.

## K37 · Pilot decision preparation · 2026-12-29 UTC

Mac integration on ff7cbdd, same commit as MAC-R15-001. Requires K26 K34 K35 K36 R14 R15. Compared documented Q1–Q8 criteria with the local and peer handoffs. pilot-review.md limits participation under R01 and preserves both early latency breaches and missing GPU, outage and offline evidence. equipment.md records the no-model GPU observation and existing capacity limits, with no procurement request. `python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu` confirms the six dependencies. These are advisory drafts and may be superseded. Anurag Kumar retains the decision. Next K32 browser work under the existing synthetic scope.

## K32 · MAC-K32-005 compatibility review request · 2026-12-29 UTC

Mac integration on 21d3858. K30 K31 R13 and R02 verified, K25 outstanding. Reviewed the existing oldest-first v1 listTurns, turns_history index, current browser memory and viewer scope. Sent the optional order proposal to Windows QA through handoffs/K32.md and updated plan.md. No API change in this handoff. GPU-K25-006 reviewed in handoffs/K25.md. Keep the existing path if the opt-in comparison fails. Next verify the independent product drill-down and exercise the proposed read in isolation.

## R15 and K36 · Private binding after a shared loss · 2026-12-29 UTC

Mac OPS on 25542b9. R15 needs R14 and K35. K36 needs K32 K33 K29 R07. Locate with `git log -1 --oneline -S intact_pairs -- scripts/validation/failover.py`. GPU-R15-001 at 7f940e1 supplied a counterexample reproduced on the original diagnostic. Replaced a count of surviving roles with explicit intact private bindings, and retained physical model totals separately. Updated tests/contract/test_fault_domains.py and handoffs/R15.md. GPU-K36-005 independently accepted the original result witness. See handoffs/K36.md for separate CPU observations.

Python 3.12 `python -B -m unittest tests.contract.test_fault_domains` 9/9. The pinned series check, verify.py, capacity self-test, 229 contract and 24 loopback checks passed. Shared loss left all role types but zero serving paths, tied rack losses left three pairs. No outage performed. Disable the offline comparison if site bindings differ. Next K32 Chrome and results.

## K32 · Inspect fixed products with the keyboard or chart · 2026-12-29 UTC

Mac web on 279fa64. K30 K31 R13 R02 verified, K25 pending. Find with `git log --diff-filter=A -1 --oneline -- apps/web/tests/interaction.spec.ts`. Changes in apps/web/app/comparison.tsx, workspace.css, playwright.workspace.ts, scripts/viewer.mjs, tests/dashboard.spec.ts and interaction.spec.ts. docs/operations/dashboard-recovery.md covers the selection. See MAC-K32-006. Only the selected index lives in this view. Changes use exact integer paise. Reject mutually consistent but misordered series.

Node 24 typecheck and Next build, 13 web contract and replay checks, 17 browser tests, Python 3.12 verify, capacity, 229 contracts and 24 TLS passed. ARM64 production web build, `python -B -m scripts.validation.compose_viewer --journey` passed T1–T7 and 15 routes. First two projects of compose_isolation passed the native and active Chrome withdrawal checks, including the new product detail. Additional isolated expiry controls running separately. Rebuild the prior web release to roll back. Next verify bounded result navigation. No live GPU claim.

## K17 and K32 · Exact row validation and page-local filtering · 2026-12-29 UTC

Mac UI on 935b1a9. K09 and K13 verified, K25 still pending for K32. See `git log --diff-filter=A -1 --oneline -- apps/web/app/rows.tsx`. Added bounded result view and immutable source checks in apps/web/app/rows.tsx, workspace.css and tests/rows.spec.ts. Two typed Playwright checks passed, including changed filters, columns, snapshot, fixed cohort, repeated cursor, invalid decimals, integer precision, empty pages, missing values and timestamps. Typecheck, verify.py, capacity, 229 contracts and 24 local TLS passed. Next bind to the signed-in client, verify the browser and refresh its deployment pins. Remove this component to roll back. The five R13 projects from 935b1a9 all finished successfully. See MAC-K32-006.

## K17 · Bind and verify bounded results · 2026-12-29 UTC

Mac UI on f9d0cd0. K09 K13 accepted. Find via `git log -1 -S 'Checking access and loading results' -- apps/web/app/page.tsx`. In page.tsx bind first result to the selected turn and subsequent pages to the immutable manifest. Remove the previous view during a bounded read. interaction.spec.ts and docs/deployment/core.md cover search, missing, empty, loading, withdrawal and replacement. Changed manifest blocked. One ambiguous test included the framework announcer. Scoped the selector to the application and made the mismatch notice explicit.

Node 24 typecheck, build, 15 web checks and 21 browser cases passed. Rebuilt the ARM64 API, tests and web from f9d0cd0 plus the reviewed page. Updated deploy/docker/releases/mac-0.3.0-arm64.json and scripts/portable/images.py. All seven test image copies and mismatch holds passed. `python -B -m scripts.validation.compose_core` passed Chrome, denied access, T1–4, fresh 270, SSE, cancellation, cold restart and session renewal. Python 3.12 verify, capacity, 229 contracts and 24 TLS checks passed. Roll back the matched web and descriptor together. Next bound recent conversation history without changing existing oldest-first clients.

## K09 · Committed history window · 2026-12-29 UTC

Mac UI and backend on b60d98b. K05 and R02 verified. See the introducing commit with `git log --diff-filter=A -1 --oneline -- db/015_turn_order.sql` and mac-history-01. MAC-K32-005 reviewed by GPU-K32-005. Windows uses no listTurns caller. Add the optional order in contracts/openapi.yaml, both generated clients, the installer, history and pages modules. A pending turn leaked into the original first listing after commit in the pre-fix PG test. Additive migration 015 and a committed ceiling close that race. Zero prior timestamps or role grants changed. db/Synthetic.md and docs/04-API.md describe scope.

PG17.12 private sockets. `python -B checks/isolated_pg.py` 170 plus one interruption, `--loopback` 28. Four new history tests with tied sort keys, backward clock, pending transaction, two directions over 100 turns, late insert, byte cap, cross-policy, cross-branch and cross-viewer negatives. `python -B checks/verify.py`, capacity self-test, generated check, 229 contract, 24 integration, typecheck, production build, 16 web and 21 Chrome tests passed. The browser currently requests the original order.

K35 side effect. Release descriptor, portable loader, restore probe, contract tests and installation and operations guides bind all 74 inputs and both identical 24-file ledgers. Real 65,132,032-byte test export passed and all seven changed copy pins held. `python -B -m scripts.validation.compose_restore --interrupt` on ARM64 restored three fresh stores, original uncertain layout and all synthetic commits after 78,348 ms. Rollback to the compatible old reader took 31,988 ms. INR 350/180, excluded viewer and revoked grants passed with no duplicate. `python -B -m scripts.validation.compose_history` passed 100 admissions via the actual proxy with the worker absent, viewer denial, rejection of the new option by the old image, admission 101 and a successful switch back with retired cursors. For rollback use the verified old reader with 015 retained. Rebuild replacement media after browser changes. Next verify the bounded browser window against both readers. K25 still required for K32.

## K09 and K32 · Latest conversation and read-only history · 2026-12-29 UTC

UI and QA on Mac e501a07. K05 R02 and K30 K31 R13 verified. K25 pending. Locate the change with `git log -1 --diff-filter=A -- apps/web/lib/turn-window.ts`. The page, validated reader, Chrome scripts, browser test suite, deployment guide, history drill, release descriptor, portable loader and manifest tests now cover both supported API releases. The desktop and mobile views replace each page, clear prior results and recheck authority before replying. Active messages deduplicate. No additional writes. See mac-window-01.

The first browser run found an active fixture that continued to serve a completed request and two selectors matching the empty Next.js announcement. Advance the fixture version on completion and select only the application's alerts. Typecheck and production build, 16 web contract/recovery and 34 Chrome tests passed, including a 30-command session and 13 new history cases. `python -B -m scripts.validation.compose_history --browser` opened 100 private messages through both API images and 101 on return. `compose_core` cold restart, cancellation, reauthentication and Chrome passed. `compose_viewer --journey` checked T1–T7, 15/15 operations, ordered 350/180, independent 270, 125 actual bars, 15 negative swaps, private revision conflict and viewer isolation. Native browser plus ARM64 synthetic services. Verify, capacity, 229 contract and 24 TLS checks passed with these changes.

The e501a07 publication hold was exactly the SHA-256 of the committed 43,180-byte OpenAPI input. Two digest tools matched. Only that immutable scanner finding is recorded in the existing local publisher. Four negative variations still held. Public e501a07 confirmed after scheduled publication. No secrets or rule changes. Roll back via the prior reader with the same ledger. Existing media remains historical. Next run K36/R14 with fresh host readings and stage replacement media.

## R08 · Withhold the reply across final authorization changes · 2026-12-29 UTC

Mac integration and backend at 3051ccf. K19 and private route pending. Find the commit with `git log -1 --oneline -S 'completed receipt records' -- src/kestrel/adapters/inference/private.py`. Reviewed GPU-R08-019 at 73937ba. Two isolated TLS tests first returned answers after observer or journal withdrawal. The ordered PostgreSQL graph test incorrectly succeeded. Keep the last authority check inside admission after the observer, then recheck on return from a durable commit before handing the answer ID or output to the caller. No retry or receipt rewrite. See docs/06-Inference-and-BI.md, tests/integration/test_private_inference.py, tests/paired/test_ordered.py and the offline counter mismatch test. Centralize the immutable Compose overlay format for development and offline tests. The rebuilt API and test images bind the reviewed adapter through a 76-input descriptor with the same 24 migrations.

Mac synthetic checks after the fix. `python -B checks/isolated_pg.py --loopback` 29 and `python -B -m unittest discover -s tests/integration` 26 passed. The ordered case now preserved the answered receipt, no tool work and branch version 1, even after resubmission. Before settlement the outcome remained unknown. `python -B -m scripts.validation.compose_mock` 10 language and eight additional controls passed, including unavailable, interrupted worker, error and timeout. Verify, generated clients, capacity, contract suite including paired counters, Ruff on affected modules and all seven test-image copy negatives passed. The private guard was running without issue or attempt. No cross-host call. Rollback requires keeping the model route disabled. Next K36 and R14 then refresh the CPU-only offline kit.

## R14 · Measure full chat capacity · 2026-12-29 UTC

Mac QA on `69e8168`, dependent on K36. See `git log --diff-filter=A -1 --oneline -- apps/web/scripts/host-cpu.mjs`. Updated browser load.mjs and host-cpu scripts, scripts/validation load fixture, Compose overlay and driver, browser and report with host_cpu, corresponding contract tests, operations/load, plan and MAC-K36-003. Use the existing synthetic QA overlay with release-pinned services only.

- First held for a stale local variable after T1, next held for HTTP 400 on history after T4. Confirmed the old load tag lacked the current API. No held sample entered the comparison. Enforce the effective service references and running IDs.
- `python -B -m scripts.validation.compose_load --users 1 5 10 20` on ARM64. The complete series passed 216 checks in 24 waves. `load_report --require-host` and a second sealed read verified all 29 records. The sealed failover input was also accepted. See MAC-K36-003 for all p95 classes, queue, resources and caveats. Three Node tests and 236 contract checks include missing, out-of-wave and altered records. Capacity, verify and 26 TLS tests passed.
- Independent Mac CPU result only. Keep older failures, including the 5051 ms simple breach. Revert harness together if necessary and retain evidence under its original profile. No BI, live GPU or production claim. Next K36 loss and K32 rollback controls.

## K36 · Failure and overload test · 2026-12-29 UTC

Mac QA, K29 K32 K33 R07. Same pinned fixture change as mac-host-01. `python -B -m scripts.validation.load_fixture` passed five synthetic identities, denied foreign reads, 350/180 and a single simulated dispatch. `python -B -m scripts.validation.compose_overload` accepted 20 in 161 ms, refused an extra, replayed the original ID and denied foreign cancellation. One owner cancellation. The actual worker stopped with a ready receipt. Original warehouse result and owner survived replacement. 20 terminal events by 29865 ms, all 19 reads, one cancellation and viewer denial by 31427 ms. No residual alerts. Project removed after verification. Roll back the harness with the matching image lock. Windows QA review requested in MAC-K36-003. K32 K33 and live paired loss remain open. Next K32 rollback reader.

## K32 · Browser integration and K35 compatible rollback · 2026-12-29 UTC

Mac QA on `a1a618c`. K25 K30 K31 R13 R02 gate the combined run. See `git log -1 --oneline --grep='K32 Recheck'` and MAC-K32-009, MAC-K35-007, MAC-K21-005.

- Before correction, both isolated PostgreSQL tests in tests.db.test_history_window for pending admissions and clock overlap failed on f9d0cd0 plus the installer and 015. Running the same two tests after the history and receipt backports passed. Preserved the original image and built a distinct local ARM64 image.
- Reproduced the stale single-page legacy view. Updated app/page.tsx and tests/history.spec.ts to enforce the returned page's head check. Typecheck, production build, 16 component and 46 Chrome checks passed. 12 new scenarios. `python -B -m scripts.validation.compose_history --browser` passed 100 private admissions in both directions, 101 after write, access denial, rollback, stale cursor and fresh listing.
- Release descriptor, portable/images and validation/compose_restore now verify the approved backports in both images. tests/contract/test_portable rejects each wrong file. Verify, capacity, 237 contracts, 26 TLS and Ruff passed. See offline, recovery and core guides. Retain historical images offline. If rollback cannot verify, hold writes and restore the corrected reader. No live qualification. Next K09/K29 lost-reply controls and new release media.
