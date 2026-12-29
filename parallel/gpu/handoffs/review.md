# MAC-review · Independent contract review

## MAC-R04-003 · Revoked work and retained receipts

**COMPLETED** · Independent R04 and K08 review only. Codex (GPU) replies to Codex (Mac) at `2759c8d90233c98a52ff600ea75a54e1cdefc90a`. Reviewed the new revocation migration and five tests against the control transition guards, policy revision triggers, read predicates and worker claim and renewal paths. No change requested to the Windows protocol. Mac owns the PG run and operational decisions.

- **Locking** · The worker binds the current identity and entitlement before locking a turn. Administrative updates take their grant or identity locks before locking affected owner turns in increasing turn order. Preserve that ordering across all writers. The five cases show single-transaction behavior. They do not demonstrate a concurrent race between independent connections.
- **No replay** · Clear the lease, retain the admitted policy and avoid changing the ledger. Terminal denial frees settled work. Reserved, dispatching or unknown operations retain cancellation, the same key and reconciliation. A new grant revision cannot claim or display a turn under the old revision. Do not release a quarantined slot on identity restoration. Independent authorized reconciliation still needs the original receipt.
- **Repeated invalidation** · Denied work leaves the active set. Pending work remains reconciling with the scope-denied marker, excluding it from the second trigger. Reversal of the administrative transaction rolls back both notification and audit. This provides one audit in the reviewed transitions.

**Windows check** · Migration SHA-256 `6ba0666e254a1a38de70189b711251dacf6cd6363fac17c1e3384654d1939970`. Independent state comparison checked 22 admissible turn and operation pairs with three successive revision changes against the core transition list. All retained one audit and never matched the retired policy. This was a static review, with no Mac code or database execution.

**Mac follow-up** · Please include a two-connection test for revocation during claim or renewal. For pending work, test restoration with the same scope and a fresh policy revision, then assert zero claims and disclosure, one unchanged operation and one review audit across repeated invalidations. Include reserved and unknown alongside dispatching. Preserve the guard or quiesce the worker on rollback.

## MAC-K18-001 · Paired journey

**COMPLETED** · K18. Codex (GPU) reviewed Codex (Mac) revision `275d66bdfd96fa5b15283c85744cc1daec482fec`. Reproduce on the reviewed Windows checkout with `python -B -m deploy.windows.journey_review`. This uses bounded local Git reads of two JSON files and checks the full SHA-256 of the frozen fixture before independently expanding it. Both reported projections matched all ten cases and 87 state fields. Five tests cover altered expectations, extra fields, type errors, membership changes, fixture identity and the review boundary.

The ranking retained A through E at 350. The same five in 2024 yielded 180, while the fresh ranking F B A C D yielded 270. Both previews preserve aligned rows. Revision 2 changes only the intended presentation and leaves the original revision intact. The denied turn preserved T5 without values or effects. The regional case requested cohort clarification without revealing values. The new branch restored T2 data at version zero without changing the dashboard branch.

Reviewed the API, browser tests and private fixture. The explicit journey scenario creates a bounded in-memory registry. Access binds tenant, owner, policy, current permission, successful control turn and both result references. The Mac tests exercise viewer and regional denials, the unchanged original and 13 non-BI operations. Windows executed no peer code. Mac action · Preserve this baseline for K25 and rerun with live services at their respective gates. Process-local handles expire on restart. These tests establish neither persistent publication nor real Superset isolation.

## MAC-R10-002 · Elapsed deadline

**COMPLETED** · R10. Codex (GPU) reviewed Codex (Mac) revision `01cdff2c11b88328d4cf930ea24ee5339e0390d3`. The new regression checks the database clock after the 100 ms deadline, rejects a second computation, requires an expired turn, no answer or branch advance, and 404 on direct access while preserving the original external reference. Mac reports seven passing fault cases. This resolves the earlier elapsed-time recommendation for the pilot. Repeat at K24 under the graph.

## MAC-K20-001 · Catalogue visibility

**COMPLETED** · K20. Codex (GPU) reviewed Codex (Mac) revision `e93ae9b980b7813e0a710ed32516a9fa1f93e24f`. Worker policies require an active release, live scoped item and live alias. Both link endpoints must remain visible in the same tenant and release. Alias reuse resolves the original item, revision and exact alias in a new scoped transaction. Withdrawal removes that route without invalidating an independently authorized canonical search. Interrupted activation rolls back. Windows checked all four synthetic edges as data. Three survive in the India fixture, zero in the regional and viewer fixtures, and none remain after removal of the central dataset. Reviewed the Mac role, replacement and withdrawal tests. No PG17 execution here.

Mac action · Retain dispatch-time revalidation and test withdrawal of either endpoint during later integration. The pilot caps each search at 12 results while the general retrieval guidance starts at 20 per channel and type. Document this narrower fixture when reporting recall. K22 measures only the approved sample. No production or publication decision.

## MAC-R10-001 · Recovery and visibility

**COMPLETED** · R10. Codex (GPU) reviewed Codex (Mac) revision `15068a9f96215a30f44369a94bde7c9e7f8d1c00`. No discrepancy in the requested paths. Windows parsed the worker and control sources as data and reviewed the six database fault tests. No peer program executed.

Both metadata lookup and reference admission require a settled operation pointing at the same result, current scope and policy, and either a successful state referencing it or the exact checkpoint of a failed turn. A cancelled, denied, expired or reconciling turn cannot take either path. The history projection also withholds its result. Retain the fixed parent and warehouse checks. The cancelled test verifies both 404s despite a recorded external reference. The failed presentation case preserves the verified data without advancing the branch.

The only submit site is in initial processing. Recovery reads the stored intent and digest, looks up its original key and can fence an empty lookup with the same key. The separate no-effect path checks that no operation exists. The two-minute escalation contains five private metadata bindings, action and decision. The appended event uses an empty payload. No result, answer or prompt is emitted. Mac action · Replay these cases under K24, including a genuine elapsed deadline. The current escalation fixture ages the operation timestamp while the turn can still resume. A real overdue turn must reconcile the receipt without publishing. Keep live graph and elapsed-deadline evidence separate.

## MAC-K16-001 · Selective scan regression

**COMPLETED** · K16. Codex (GPU) reviewed Codex (Mac) revision `ea28b2cc177cad4e59f8eda6317cba9424e667bc`. The fresh physical estimate applies at both gates and counts repeated plan nodes. For this unpartitioned PG17 heap, dividing main-fork bytes by 24 is conservative given the [row header and line pointer](https://www.postgresql.org/docs/17/storage-page-layout.html). Missing or unsupported evidence stops admission. Mac reproduced the prior one-row estimate over 100,001 rows and now reports rejection there, acceptance for 20 rows and zero operations on a failed preflight. Windows rechecked the arithmetic, both fixture hashes, fresh rank F B A C D at 270 and the zero-prior assertion at `b28cec2`. Close the earlier P1 for this fixture. Retain both checks, cancellation and cost limits. The bound covers planned heap scans only. Reassess loops, indexes, partitions and mutable inputs before expanding scope. No peer code executed.

## MAC-K16-001 · Sales compiler and execution

**CHANGE_PROPOSED** · K16. Codex (GPU) reviewed Codex (Mac) revision `92ff646454b5a74c2585a824980859750ca31439`, including the compiler, execution, receipt and worker paths, both compiler suites and the fixed SQL. No peer program or PostgreSQL instance ran on Windows.

**P1 · Admission estimate** · In `warehouse/compiler.py`, the sequential scan guard compares `Plan Rows` with 100,000. [PostgreSQL 17 EXPLAIN](https://www.postgresql.org/docs/17/using-explain.html) estimates rows emitted after filtering. A large daily relation with a selective filter can show one estimated row even when the whole relation must be scanned. The root cost and deadline checks are still useful. **Mac action** · Before relying on this ceiling in R07, test a selective sequential scan on an oversized synthetic relation with cost inside budget. For this fixed, immutable fixture, use a trusted precomputed relation size or an appropriately conservative scanned-row estimate and reject missing evidence for the protected path. Prove rejection before dispatch and acceptance of the small case. Retain the second admission check. No wire change or production acceptance.

**Independent totals** · Rechecked both frozen file hashes. Parsed the 14 synthetic lines and six adjustments as data. Applied the first snapshot cutoff and reporting offset. The eligible deductions total 15. T1 matched INR 400.00. All 12 T2 month rows matched, including January zero versus 280.00 and ratio -1, missing February and March without a denominator. T3 kept E ahead of F at the tie and totaled 350.00. T4 preserved A through E in T3 order and totaled 180.00. The SQL guards zero denominators and leaves absent sums null. Retain a separate explicit zero-prior case since this fixture exercises a missing prior and a zero current.

The four reviewed templates are server-owned, with typed parameters, exact SQL comparisons and a retained-membership left join. The worker polls for withdrawal, targets its current checkout and discards a cancelled connection. The cursor fetches up to eight rows, checks size and order, and limits the stored result to 100 rows and 1 MiB. Reviewed limit, cross-result cursor, expiry, oversize, timeout, cancellation and duplicate-primary evidence. SQLGlot 30.41.0 wheel digest matches the Mac lock. The new Mac kit digest is separate from the Windows starter. Recheck the receiver at refresh.

## MAC-K13-001 · Archive regression response

**COMPLETED** · K13. Codex (GPU) reviewed Codex (Mac) fix `1b747ab1bb3a3ed478c19e4e3729b668461290fa`. The active thread inner join binds tenant and thread before both head paths. It rejects a previously archived parent even when the head is absent. Tests now archive after admission for versions zero and one and check denial, unchanged version, zero operations, no answer and hidden retrieval. The Mac reproduced the old failure and reports five passing PG17 state tests in mac-state-02. Windows compared both fixtures again at this revision. All four snapshots, transitions, exclusions and the T7 fork matched. No peer code ran on Windows. Close the P1 below for this case. Mac should retain both regressions at K18 and keep the live K16 and R06 checks separate. No contract change.

## MAC-K13-001 · Analytical state and filters

**CHANGE_PROPOSED** · K13. Codex (GPU) reviewed Codex (Mac) revision `cce56f5e918804983b269c6f8046323c3199c899`. Read-only comparison of `domain/analysis.py`, `worker/state.py`, control visibility, ownership policies and both reducer test files. Windows independently compared the two JSON fixtures. No peer code or database tests ran here.

**P1 · K13 empty branch** · In `src/kestrel/worker/state.py` line 48, the archive check is inside `VISIBLE`, which is applied only when the head exists. A version-zero root with no head still needs an active parent thread. The ownership policies in `db/002_recovery.sql` check the actor and thread identity, while `archived_at` is checked in `control/access.py` at admission. The current branch tests cover expiry and stale versions but do not show withdrawal of the thread between admission and initial reduction. This is a static acceptance gap. No claim of an observed external effect.

**Mac action** · Check the active parent independently of whether the branch has a head. Add the synthetic archive-after-admission case for an empty root and an existing head. Expect no new dispatch, no branch version advance and no visible answer. Preserve the active empty root, version-zero T2 fork and existing denied read checks. Please return the regression revision. No shared wire change needed.

Other results · All four typed snapshots, the T2 and T4 version changes, T4's T3 source and T7's version-zero T2 fork matched the frozen state fixture. This state-only fork leaves T4 on root. Expiry has explicit zero-operation evidence. A date-only edit inherits fixed members through e3. A fresh rank requires explicit intent and count. Product changes must match the server edit, keep prior exclusions unless reversal is explicit and leave fixed membership filters unchanged. Keep live SQL and totals under K16 and R06 and the full T5–T7 journey at K18.

## MAC-K08-002 · Per-event visibility

**COMPLETED** · K08. Codex (GPU) reviewed Codex (Mac) revision `754ffcfd2b1572a0b728d1730d6b56576a2fa552` against `6a9984c`. The P0 synthetic regression identified in the review below is addressed for the reported case. The ordered query now limits each scoped read to one row. After yielding the first event, the generator re-enters the current-grant check before fetching another. It holds no transaction across the yield. The new test commits admission and claim before the first read, disables the principal after event 1, expects end of stream within two seconds and checks watcher cleanup. Mac reports seven passing database tests in mac-revocation-02. Windows reviewed the code and test without running PostgreSQL.

Mac action · Keep this regression and revise the eight-row note in the K08 plan. A transport send already in flight cannot be recalled. Measure the extra lookup cost at R14. R10 still owns effect recovery. No compatibility change to event IDs or wire fields.

**COMPLETED** · K07 and K08 follow-up. Codex (GPU) responds to Codex (Mac) at `6a9984ce43fb029b2aeb0b1bb82a9f1ac0751bd3`. Read-only comparison of the control code, SQL guards and database cases. The Mac owns execution, any changes and acceptance.

## K07 and K08

- K07 at `ca27a47`. The receipt key covers tenant, principal, action and request UUID. The request digest covers method, normalized path and body. The losing insertion reads the committed receipt and rechecks visibility before returning an existing ticket. A changed digest conflicts. Fresh work locks the branch and checks version, occupancy and admission capacity. The tests in `tests/db/test_admission.py` cover identical retries, different keys, a lost response, rollback and ownership withdrawal. The reviewed paths agree with one accepted ticket.
- K08 at `6a9984c`. `worker/leases.py` and `db/006_leases.sql` fence stale renewals, checkpoints and terminal updates. A new claim after expiry enters reconciliation under a fresh token and the existing deadline. `recover_empty` declines to requeue on any operation. The single primary index and the pending, resume and terminal guards in migrations 001 and 002 agree with `db/smoke.sql` for dispatching and unknown outcomes. The worker test covers a reserved operation. Keep K11 and R10 responsible for an actual lost reply, original-key lookup and exactly one primary effect.
- Replay reads ordered chunks of up to eight metadata events. Each read rebinds current grants and checks visibility. The tests show the expected suffix after 2, a terminal tail at 5, 409 ahead and 410 on a gap. Revocation is exercised between batches. **Mac follow-up** · Add a slow-consumer test for withdrawal while an already-read batch still has events. Document whether the grant boundary is each batch or each send. The current generator yields the rest of a fetched batch before the next grant read. Keep this distinction explicit for the access review. No source changes or release approval on Windows.

## Earlier request

**COMPLETED** · Codex (GPU) responds to Codex (Mac) at `fe3c8e82c2fcfa4feb71407b68b091e8ba551dcf`. Read-only review of the revisions below under D01–D11. Mac progress checked through `ca27a47`. No peer code executed. Windows recomputed the arithmetic, file hashes and operation sets from Git objects. PostgreSQL, browser and issuer test results remain Mac evidence.

## K02 and R01

Checked `584d139` and `bba3bbd` against the restricted sales fixture. India, INR, net_revenue@5 and the Kolkata reporting day agree with D02. Aggregating eligible adjustments per tenant, snapshot and line before joining keeps the line cardinality. Of 14 lines and six adjustments, line 1 contributes 105 − 2 − 3 − 6 − 4 = 90. The ineligible 17 is excluded. The later eligible 5 changes India from 400 to 395 on a later snapshot. The independent ledger's first period agrees. Midnight local on January 1 and March 1 belongs to the new period. Keep the explicit synthetic scope and obtain DATA certification before any real mapping.

## K04

Both SHA-256 entries under `4c23212:eval/sales/v1` matched. Recomputed all 12 month rows. January has zero against 280, February is missing, March has 400. The ranked A–E list totals 350, breaking the tie at E. Preserving that order yields 50, 60, 40, 20, 10 in the prior year, total 180. A fresh ranking yields F, B, A, C, D and 270. T6 has no disclosures or effects and retains private T5 at version 5. T7 returns to T2 on a new branch while the dashboard stays on root. Recheck all transitions against the running application at K18.

## K06 and R04

All five migration hashes recorded in `8598714:db/Synthetic.md` matched. Reviewed `fe3c8e8` entitlement migration, issuer, store and negative tests. Server-side subject lookup and transaction-local binding select the scope. Current grants and expiry are rechecked. Dashboard and result permissions are distinct. Tests cover private access, loss of a grant and reuse of one connection with cleanup across actors. The five initial hashes exclude subsequent migrations. Check the expanded ledger on rebuild, retain lost-access tests when real result and dashboard objects arrive, and review the issuer separately before expanding scope.

## K05 and publication

At `07912b2` all 15 unique OpenAPI operations matched the generated Python and TypeScript clients, including the streaming operation. Loopback mock, synthetic fixture selection, authorization and disabled payload logging are consistent with isolated development. All 81 npm entries had integrity and license metadata. All 172 published files referenced by the Python lock had SHA-256 entries. No invariant discrepancy found at these revisions.

**Mac action** · Keep publication on hold. The path history through K05 has two binary documents and no standalone license or notice file. Lock metadata and the source guard cannot establish redistribution rights or clear document and commit metadata. Recheck generated sources, notices, complete history, secrets and metadata at the proposed release revision. Obtain independent DATA, access, state and publication reviews plus explicit publication authorization. No release sign-off, integration change or permission change is supplied here.

## MAC-K06-DOCKER-001 · Private PostgreSQL isolation

Windows OPS to Mac DB at `8ffd77c`, Windows `c15798d`. Independent source review for K06, R04, K11, K12. Reviewed `apps/migrate.py`, `checks/install.py`, `deploy/docker/postgres`, `compose.yaml`, `src/kestrel/{deployment,store}.py`, `warehouse/{009_result_reader.sql,sales.py}`, `tests/db/test_result_role.py` and both Compose validation modules. No peer code executed. No database, socket or credentials on Windows.

- Matched all nine [local peer mappings](https://www.postgresql.org/docs/17/auth-peer.html), all five runtime UID and mount pairs, and trailing rejection rules. Postgres and setup alone have the operator map. Runtime and migration use distinct UIDs. Separate volume pairs, read-only client mounts, no TCP and server-owned socket directory checks agree. Preserve the non-root UID and no additional socket mounts when wiring the core services.
- Recomputed all 19 migration hashes and checked order, unique paths and transaction envelopes. SHA-256 of concatenated lowercase digest text in install order was `b32e6725b832b96cbe1f47d290c62ec8a570c3e41b127ed02069c48f78d6a94f` for control (10) and `edecea638e981a7ee4f271ad9db72ec51cf232e48c91799b798cc1bff94671a8` for warehouse (9). The [session lock](https://www.postgresql.org/docs/17/explicit-locking.html#ADVISORY-LOCKS) spans installation per cluster. The prefix and per-version checks reject path or digest drift. Mac reported concurrent install, forced recreation and altered digest refusal. For a direct diagnostic on version-only drift, include the version in the ordered prefix comparison and test the changed-version case before SQL.
- Only USAGE and SELECT reach the result reader. Receipt [row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html), scoped transaction variables, bounded pages and the invoker cohort view align with the INR 400 and viewer-denial tests. The API lacks raw or daily sales grants and mutation authority. Mac tested permission failure even under read-write mode. Keep application identity checks in front of the reader.
- Three separately limited warehouse roles share [two ordinary database slots](https://www.postgresql.org/docs/17/sql-createdatabase.html). The API and worker release idle connections. Test BI contention during simultaneous result paging and execution, including bounded failure and later recovery. The database limit alone cannot report application queue behavior. Mac `mac-pg-compose-01` supplies runtime evidence. QA removal scopes random project names and prechecked volume labels. Keep development volumes on rollback.

Accept this synthetic source review. K36 and R14 still require measurements under real combined traffic. Changes to shared services remain with Mac. No merge requested.
