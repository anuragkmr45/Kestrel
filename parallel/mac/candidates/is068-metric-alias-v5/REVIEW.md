# IS-068 metric alias v5 offline prototype

Status: isolated review candidate; not deployable.

## Reconstruction pins

Start from Mac `dev/mac` HEAD `fd32249e1dc9ca26a4c2f32a86972f733cf4e888`, then apply the reviewed prerequisite layers in this order:

1. Windows compound dependency, SHA-256 `befb8f152daf77102392caf8d2c2064885b2488bd9634f849e00a0cd70638347`.
2. Frozen Mac alias v1: `parallel/mac/candidates/is068-alias-v4/alias-v4.diff`, SHA-256 `3ddb271b162f980a076ac2f934ffda5bcbe13f235a219093d092075700aac7ab`.
3. Bridge payload v2: `parallel/mac/candidates/is068-alias-v4-bridge-v2/bridge-adapter-v2.diff`, SHA-256 `eba294272432182dcb77a68a18ccda50b6995740a350d1063ea6c7cbeef86b7b`.
4. Aggregate morphology: `parallel/mac/candidates/is068-aggregate-morphology-v1/aggregate-morphology.diff`, SHA-256 `436cc3fe8d59636a19a76fb13a6c497d6892e47bfe50d3d5f0f0c6607d68362f`.
5. This v5 delta, `v5-metric-alias.diff`; patch hash is in `MANIFEST.txt`.

The expected pre/post digest for all eight v5 paths is in `EXPECTED-SOURCE-SHA256.txt`.

## Change

The candidate adds a separately versioned v5 envelope that nests the exact v4 envelope and its typed column aliases, then adds a bounded, relevant-only sidecar from approved `Fragment.metrics[mID].aliases`. Windows resolves those labels only to canonical metric IDs. The original question and Mac `Context`/`Fragment` remain available for independent validation and SQL compilation. Canonical-only questions retain the v4 envelope.

The Mac builder was checked through the actual `context.project()` function using the existing `logistics.accepted_units` fixture definition from `apps/interactive/fixtures/domains.sql`; database reads were stubbed at the catalogue boundary. This verified the projected metric shape, its accepted-receipts alias, the fact-side predicate metadata, and a qualified dimension on a second table. The fixture was not read from a live PostgreSQL instance.

No alias creates a metric, formula, condition, SQL identifier, or permission. Collisions are preserved for clarification. The wrong-operation control confirms an attempted mean of a certified sum is rejected by Mac validation before SQL compilation. The GPU receives no database credentials or private Fragment conditions. The v5 parser requires an exact nested v4 envelope and leaves the legacy v4 parser unchanged.

## Validation evidence

- Candidate-specific contract tests: 12 passed.
- Focused Windows planning, budget, proposal, positive, and edit suites: 194 passed.
- Full Mac contract suite on an external reconstruction of current HEAD plus reviewed layers and v5: 502 passed.
- Full Windows suite on the same external reconstruction with `TMPDIR=/private/tmp`: 1,011 passed, 10 skipped.
- Ruff on the two new modules and the new contract file: passed.

The test tokenizer is synthetic. No actual Windows vLLM tokenizer, model, GPU, service, credential, live request, or browser-to-database flow was exercised. There is no live or production readiness claim.

## Remaining review gates

- Independent Mac source, state, and SQL review of this exact diff.
- Windows owner review and actual tokenizer/context-budget check.
- Paired synthetic integration on both hosts with current authorization checks.
- Full browser-to-PostgreSQL validation before any human-testing readiness claim.

This artifact does not authorize deployment, permission creation, credential issuance, UAC, or a live service change.
