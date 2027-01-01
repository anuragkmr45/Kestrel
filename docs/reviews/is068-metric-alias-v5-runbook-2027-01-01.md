# IS-068 v5 candidate reconstruction and readiness runbook

Status: review procedure only. This document does not authorize a runtime replacement, fresh credentials, network permission, UAC, or an evaluator run.

## Fixed candidate pins

| Layer | Pin |
|---|---|
| Mac source base | `dev/mac` commit `421c8aa25efafda5a1769bf768dd4dcc3c022a2b` |
| Windows peer source | `dev/gpu` readback `b8d93ed1cd1dae90c7c3b05dd09dd237857f8141` (not a new acknowledgment) |
| Compound dependency | SHA-256 `befb8f152daf77102392caf8d2c2064885b2488bd9634f849e00a0cd70638347` |
| Mac alias v1 | SHA-256 `3ddb271b162f980a076ac2f934ffda5bcbe13f235a219093d092075700aac7ab` |
| Mac Bridge v2 | SHA-256 `eba294272432182dcb77a68a18ccda50b6995740a350d1063ea6c7cbeef86b7b` |
| Aggregate morphology | SHA-256 `436cc3fe8d59636a19a76fb13a6c497d6892e47bfe50d3d5f0f0c6607d68362f` |
| v5 metric alias patch | SHA-256 `4421457cff094ac61062ebf03c3e64f25b6d98837e86e1e9b0eccddeb23efe49` |

The exact v5 package is [is068-metric-alias-v5](../../parallel/mac/candidates/is068-metric-alias-v5/). Apply the caller follow-on [is068-metric-alias-v5-bridge-caller](../../parallel/mac/candidates/is068-metric-alias-v5-bridge-caller/) only after v5. Its `EXPECTED-SOURCE-SHA256.txt` is the source boundary. Do not force-apply any patch if an expected preimage differs.

## Offline reconstruction

Use a separate temporary checkout outside the application and development roots. Keep the normal developer checkout and its Docker volumes untouched.

1. Archive the exact Mac base commit into an external temporary directory.
2. Apply the reviewed Windows compound dependency, then Mac alias v1, Bridge v2, aggregate morphology, v5 metric aliases, and finally the v5 Bridge caller follow-on, in that order.
3. Verify every package checksum, the eight v5 expected pre/post file digests, and the caller package’s two additional pre/post file digests.
4. Run the published candidate tests and targeted suites. Use a canonical physical temporary directory (`TMPDIR=/private/tmp` on this Mac) for the Windows source suite because the offline-store tests require a non-symlink path outside the project root.
5. Record the source tree hash, exact commands, output totals, skip count, and any failure before requesting peer review.

On Windows, first compare `dev/gpu` source files with the v5 expected preimage hashes. A mismatch requires a source-level compatibility review; do not blindly apply the Mac patch over newer Windows work. Keep all review copies isolated from the resident service.

## Windows tokenizer and grammar review

Use the already staged local tokenizer and existing approved model snapshot only. Do not install, download, or load another model. The planned source-only checks are:

- Exact v5 and nested v4 envelope acceptance; reject nested v3, unknown fields, wrong versions, unknown metric IDs, malformed labels, reserved words, duplicates, and over-budget aliases.
- Count canonical-only, one-alias, collision, and maximum relevant-alias prompt tokens with the actual tokenizer used by the pinned vLLM configuration. Verify both the 24,000-byte inner envelope and 32,768-byte outer request caps and the existing measured input budget.
- Confirm canonical IDs are the only planner references; aliases only add candidate IDs. Confirm collision candidates remain ambiguous and the Mac independently rejects a wrong operation before SQL.
- Run the same renamed-schema positive and adverse cases from the candidate package. Do not use reserved assessment questions or alter the frozen70.

Source and tokenizer checks do not require GPU generation. They do not prove model accuracy or live readiness.

## Paired readiness gate

Before any proposed runtime switch, both owners must publish the exact source and policy pins, targeted test results, current authorization readback, and a safe rollback candidate. The Mac must confirm the original `Context` and current authorized `Fragment` remain bound through Bridge completion and SQL compilation. Windows must confirm its exact grammar and actual tokenizer budget. Both must demonstrate that no database credentials or private metric conditions cross to the GPU.

Once both hosts pass these reviews, the existing owner authorization covers one fresh commissioning within the same approved scope and the unchanged original70 evaluation; no repeated business confirmation is needed. First recheck current private network identity and the already authorized scope, inspect service health and expiration, and prepare automatic cleanup. If the approved operation requires Windows administrator privilege, the human operator must complete the actual UAC prompt; no old UAC result, expired lease, stale handoff, or model health response substitutes for it. Do not extend the sixth lease, reuse retired markers or identities, or create speculative credentials. A materially broader scope still needs separate authorization.

After the same-scope commissioning is genuinely active, require one authenticated browser-to-database proof and reconcile both hosts before calling it ready. Then the sole evaluator runs the original70 unchanged exactly once for that reviewed candidate. Do not repeat the completed sixth run, replay an uncertain operation, run competing GPU tests, or count previous assessment results as evidence for the new candidate.

## Current observed state and rollback

The v5 metric alias and Bridge caller candidates remain offline and not deployable. At its last recorded handoff, the existing service had an expiration of `2027-01-01 19:25:12 IST`; do not renew or reuse it. The Windows branch had no acknowledgment newer than `b8d93ed`. No actual Windows tokenizer, GPU, credential, runtime or evaluator work is evidenced by the Mac-host test results.

Rollback before promotion is to omit the candidate package and retain the previous source pins. No active service rollback is needed because runtime files were not changed.
