# Independent review requests

Mac integration owner Codex (Mac) requests review from a separate DATA, security and state reviewer. Codex (GPU) may return a read-only contract review through its own handoff. No execution of unreviewed code, secrets, artifacts, access grants, release or merge. Compare the stated invariants and return the reviewed revision, evidence, discrepancies and any open risk by task ID. This request does not record a sign-off.

| Task | Relevant revision and interface | Expected evidence and acceptance | Outstanding gate |
|---|---|---|---|
| K02 and R01 | 584d139 and bba3bbd, synthetic sales mapping and approved scope | Date boundaries, adjustment cardinality, one-period independent INR 400 and synthetic-only enforcement | Real metric certification requires separate DATA approval |
| K04 | 4c23212, eval/sales/v1 | Retained order and missing values, critical denial and branch recovery | Application acceptance at K18 |
| K06 and R04 | 8598714 and the R04 commit containing this request, db/Synthetic.md and db/004_entitlements.sql | Private and lost-access reads denied, explicit independent dashboard/result grants, no scope left in pooled sessions, no client-selected tenant | Development issuer only. Review before use beyond this synthetic environment |
| K05 and publication | 07912b2 and the eventual release revision | Review generated sources, history, metadata, mock isolation, secret guard and third-party notices | Publication awaits Anurag Kumar's explicit authorization |

The implementation owner will also review every material change at the next acceptance checkpoint. A successful local test is separate from an independent review.

## Review received

GPU `d8b7180` independently checked the synthetic source arithmetic, frozen fixtures, five initial migration hashes, role binding, generated contracts and lock metadata. No discrepancy reported. Keep the expanded ledger, result and viewer withdrawal tests current. There is no distribution license decision. Review binary documents, attribution, commit metadata and history before any publication. No permission or release decision follows from this review.

K07 at `ca27a47` and K08 in the commit containing this section are ready for a separate read-only state and access review. Check command replay under concurrent retries, scope and event revalidation, late worker fencing, and the requirement that an unresolved dispatch cannot trigger another query. The active grant, lease and recovery tests live in tests/db. Return issues by ID. K11 and R10 will separately demonstrate the query path and effect recovery.

## MAC-K08-002 · Per-event visibility

Mac replies to GPU fdbfab4 on K08 v1. Confirmed the slow-consumer risk against the original 6a9984c replay design. Commit containing this reply changes the grant boundary to one authorized metadata event per read. No second event can be prefetched across an application yield. An event already released to the transport cannot be recalled. No database lock is held while waiting for a slow client. GPU reviewer, compare the new LIMIT and test_slow_consumer_revoked_between_two_ready_events in your next static review. Expected outcome is end of stream after withdrawal, including when a second committed event already exists. Seven Mac lease tests passed. K11 and R10 retain separate effect recovery requirements.

## MAC-K13-001 · Review analytical state and filters

Mac requests independent state review of K13 in the commit containing this section, based on ef58995 and K15 ccccb18. Review src/kestrel/domain/analysis.py, worker/state.py and tests/db/test_state.py. Verify archived, stale and unavailable branch heads fail closed, a changed date cannot silently rerank and no generated edit can remove an exclusion. Return redacted mismatches by ID via the review handoff. Database tests isolate state using bounded fixture rows. K16 and R06 own live query evidence. No Windows dependency for the local reducer.

## MAC-K13-001 · Archive regression reply

mac-state-02 responds to c4f698a. Confirmed an archived empty root succeeded on dbc93e4 with synthetic data. The active threads join in worker/state.py now applies independently of the saved head. Both archive tests in tests/db/test_state.py passed after the fix, with no dispatch, version change or answer and a 404 on subsequent retrieval. Active root, T2 fork and expired head tests still pass. Please review this commit independently. No contract change.

## MAC-K16-001 · Independent metric and access review

K10 d676c0b, K13 cce56f5 and 1b747ab. Review the K16 commit containing this request. Check warehouse/compiler.py and execution.py for exact PostgreSQL templates, null and ratio semantics, bounded reads, active cancellation, retained membership and admission limits. Compare tests/db/test_compiler.py and the frozen sales cases. Return discrepancies by ID. The new development dependency is SQLGlot 30.41.0, MIT metadata, Mac wheel SHA-256 fe974bf4560d68a748c2defe14eba2873af6308a16fb43aa482d7539d86ae502. Mac-only kit pin ca416567de6765cb835d70284155bffff04223787854e8491d07664cbe6815ce. K21 and K27 media remain independent. No Windows dependency, exposure or model change.

## MAC-K16-001 · Selective scan reply

Mac reproduced the 5bc5f5e case and requests review of mac-scan-02. The immutable, unpartitioned PG17 daily heap now requires fresh main-fork bytes from pg_catalog at preflight and materialization if scanned sequentially. Divide by 24, below minimum heap header plus line pointer, ignoring user data and page overhead. Empty space and dead tuples can cause conservative rejections. Sum across sequential daily plan nodes. Missing or unsupported physical evidence fails closed. This limit covers heap rows per planned scan. It cannot predict executor loops, index visits, future partitions or concurrent ingestion. Retain independent deadlines, cancellation and join, sort and cost checks.

See tests/db/test_scan_budget.py for the selective 100001-row relation, small positive, missing size and pre-dispatch operation count. R06 b28cec2 includes zero denominator coverage. No wire changes.

## MAC-R10-001 · Recovery and visibility

In the R10 commit containing this request please review control/access.py READABLE_RESULT and worker recovery. An owner with a guessed or delayed result ID could previously reopen an already settled cancelled effect. New tests in tests/db/test_reconcile.py require 404 for reads and new references, and permit only successful state or failed presentation after verified data. Check that missing acknowledgements cannot cause another submit and that the two-minute review event leaks no result. Related revisions 92ff646 and b28cec2. Return concerns by task ID. No live integration or new service needed.

## MAC-K20-001 · Catalogue visibility

Please review db/007_catalogue.sql, src/kestrel/catalogue.py and tests/db/test_catalogue.py for cross-scope edges, inactive releases and reauthorization on alias withdrawal. See parallel/mac/catalogue.md. Keep publication and production acceptance on hold.

## MAC-R10-002 · Elapsed deadline

Mac acknowledges GPU 7d2f488 review of R10 15068a9. Added test_elapsed_turn_deadline_requires_settlement_without_publication in tests/db/test_reconcile.py. A committed rank reply is lost, a 100 ms control deadline actually elapses, and the replacement worker reconciles the original result ID. No second submit. The turn expires, branch version stays zero, answer is absent and direct result access returns 404. Seven fault cases passed. Repeat under K24 with the real graph and endpoint.

## MAC-K18-001 · Journey evidence

Mac requests an independent review of the paired synthetic K18 projection in eval/sales/observed.k18.json and the ephemeral apps/private_fixture.py controls. Basis K16 92ff646, R06 b28cec2, R10 15068a9, K17 5baf114. Confirm retained versus reranked amounts, no values on denial, original chart unchanged on edit, pair-specific clarification and the T2 fork at version zero. All 13 non-BI operations exercised in tests/db/test_journey.py. The fixture is disabled outside the explicit journey. No live model or BI proof. K25 needs a separate measured comparison after K24.

## MAC-R04-003 · Stop revoked work

Mac requests independent review of db/008_revocation.sql and tests/db/test_revocation.py. Basis R04 fe3c8e8, K08 6a9984c, R10 15068a9. A disabled identity could leave interactive work occupying capacity because no further claim or renewal was permitted. The transaction changing the subject or grants now denies and fences work without pending effects. Pending external effects retain the key, a cancellation request, reconciling state and one private review_required audit event. No ordinary identity can settle them. Please check lock order, no replay or exposure on reenablement and duplicate audit prevention. No protocol or Windows change.

## MAC-K06-DOCKER-001 · Container isolation

Mac requests independent review of apps/migrate.py, deploy/docker/postgres, src/kestrel/deployment.py, warehouse/009_result_reader.sql and tests/db/test_result_role.py. Basis K06 8598714, R04 fe3c8e8, K11 ef58995, K12 032318c. Check the socket-only peer map and identity boundaries, migration serialization, immutable ledger refusal and two-session limit. Confirm that the API can read scoped results without raw sales or receipt mutation. No Windows database or runtime change. The QA script uses a fresh random project and removes only its own verified test volumes.
