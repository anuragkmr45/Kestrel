# IS-068 v5 Bridge caller offline candidate

This is a text-only source review artifact. It does not change the application checkout or a resident service.

## Exact reconstruction boundary

Start with Mac `dev/mac` commit `421c8aa25efafda5a1769bf768dd4dcc3c022a2b` and apply the reviewed layers in this order:

1. Windows compound dependency, SHA-256 `befb8f152daf77102392caf8d2c2064885b2488bd9634f849e00a0cd70638347`.
2. Frozen Mac alias v1, SHA-256 `3ddb271b162f980a076ac2f934ffda5bcbe13f235a219093d092075700aac7ab`.
3. Mac Bridge payload v2, SHA-256 `eba294272432182dcb77a68a18ccda50b6995740a350d1063ea6c7cbeef86b7b`.
4. Aggregate morphology, SHA-256 `436cc3fe8d59636a19a76fb13a6c497d6892e47bfe50d3d5f0f0c6607d68362f`.
5. v5 certified metric alias patch, SHA-256 `4421457cff094ac61062ebf03c3e64f25b6d98837e86e1e9b0eccddeb23efe49`.
6. `bridge-caller.diff` from this directory.

The Windows source readback is `b8d93ed1cd1dae90c7c3b05dd09dd237857f8141`; this is not a new agent acknowledgment. Verify every prerequisite and both changed-file preimages before applying. Exact caller pre/post hashes are in `EXPECTED-SOURCE-SHA256.txt`.

## Caller behavior

The production Bridge serializes only the bounded v5 model view. It keeps the original Mac `Context` and authorized `Fragment` in its pending state, stores the expected catalogue snapshot separately, checks the binding before dispatch, and rechecks current context and release after inference before calling the existing `answer()` path. `Completion.read`, original-question validation, SQL validation/compilation, authorization, read-only execution, and result handling remain on Mac. Canonical-only questions stay on v4. Malformed or stale completion state is held before answer/warehouse execution.

No DB credentials or private metric conditions go to the GPU. The candidate does not alter the existing wire outside the bounded v5 wrapper or change benchmark fixtures.

## Evidence

Root independently reviewed the exact source diff and completion tests, then reran the focused suites in an isolated reconstruction: 33 tests passed across `tests.contract.test_metric_alias_context_v5_candidate`, `tests.contract.test_interactive`, and `tests.contract.test_interrupted`. Ruff passed on both changed files. `checks/verify.py` passed (15 operations, 31 schemas, 10 exchanges; six SSE frames, SQL transitions, token profiles; agent shapes and semantic negatives; 60 tasks, 8 phases, 18 requirements and plan checks). `git diff --check` passed.

These are Mac-host source checks. They do not establish actual Windows tokenizer budget or native grammar behavior, live model inference, a running GPU, browser-to-PostgreSQL acceptance, or original70 results.

## Remaining gates and rollback

Windows must review the exact pins, acknowledge its actual source revision, run native grammar and actual-tokenizer budget checks using the already staged tokenizer/snapshot, and return sanitized evidence. Then both hosts must pass the paired fresh authorization and synthetic end-to-end gates. No model download or reinstall is requested. No runtime switch or UAC has occurred. Same-scope commissioning remains covered by existing owner authorization only after joint readiness; any actual Windows UAC remains a human action.

Rollback is to omit this candidate patch and retain the previous source pins. No runtime rollback is needed because the candidate is not deployed.
