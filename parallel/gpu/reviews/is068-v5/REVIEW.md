# GPU-075: native IS-068 v5 review

Review input is Mac `7cbc412defb5c983d3ac653443eaad67ab29a10c`; source base is `421c8aa25efafda5a1769bf768dd4dcc3c022a2b`. Reconstruct the exact dependency order from its runbook, then apply only the native delta in this directory to an external copy. This package is not a deployed service or an accuracy evaluation.

## Verified boundaries

The six original layers passed their exact checks: Windows compound patch, frozen column-alias v1, Bridge v2, aggregate morphology, metric-alias v5 and production Bridge caller. Nineteen package file checksums and 25 declared source postimages matched. All eight compared current Windows runtime files match the Mac source base after accounting for checkout CRLF. No Windows implementation was overwritten.

The pristine 1007-file source inventory hash is `24617346a41787ba7d023692ab8ecb2f4a173108719d7c898ef55252afeb3fad`. After the three native corrections it is `a5dd3ea1008bd1d61aa4c917a724ce7dd93d744a444d47030a27ef614467476e`. This includes all public exported files, not private credentials or runtime evidence. `EXPECTED-SOURCE.json` records every native pre/post hash and all eight final policy files. Final policy is `2094dd5ccfc46af8c79fedda052d89e6466676b0e31812e99cd7764a9b983083`. Native patch SHA256 is `50c2d9c96a77e2d510b5a4a3a2160aaa0ac9e8a00df6f2d9feea126a39a1068e`.

## Reproduced findings and corrections

1. The upstream runtime sampler recomputed its schema with column aliases but omitted metric aliases. A valid prepared metric-alias job held with `invalid_fields`. Pass both maps to the same schema-integrity check; retain the equality check and deep copy. A changed binding still holds.
2. The dynamic worker and CPU grammar probe omitted both alias parser modules from their explicit staging lists. Add the two modules to each existing list. No broader mount or runtime permission is added.
3. A valid 23,412-byte inner envelope serialized to a 33,159-byte outer envelope and was accepted after alias unwrapping. Check the original envelope before unwrapping: v4/v5 use the documented 32,768-byte cap; legacy v3 retains its existing general 65,536-byte cap. The 24,000-byte inner cap remains independent. No threshold was relaxed.

The first reconstruction held because Windows Git emitted CRLF and failed an exact postimage hash. The failed copy is retained. The successful reconstruction uses command-local `core.autocrlf=false` and `core.eol=lf`, not global configuration changes or normalized-hash substitution. Git documents [command-local configuration overrides](https://git-scm.com/docs/git#Documentation/git.txt--cltnamegtltvaluegt) and [line-ending conversion](https://git-scm.com/docs/gitattributes#_end_of_line_conversion).

## Actual Windows-host checks

Existing approved Docker Linux AMD64 images were reused. Host driver is 621.47; native orchestration uses existing Python 3.14, source checks use offline Python 3.12 and tokenizer/SDK checks use the existing vLLM 0.33.0 image. No installation, download, GPU allocation, weight mount, inference, credential or network permission occurred.

- Repository verification passed. The four requested affected Windows suites plus ten native boundary methods passed: **72 tests, zero skips**.
- Actual tokenizer and SDK/XGrammar: **22 admitted cases passed**, **41 altered executable outputs rejected**. These include canonical v3/v4, column and metric aliases, three renamed schemas, Unicode aliases and unresolved collisions. Questions and canonical identifiers remain unchanged.
- Canonical prompt counts: **990-995**; one-alias counts: **1005-1010**; metric/column collisions: **1047/1044**. The compact maximum profile contains **96 column bindings and 48 metric bindings**, fits at **2508 input tokens**, and yields bounded clarification, not arbitrary resolution.
- Two denser maximum profiles were correctly held by the unchanged **2048-token schema component cap**: schema counts **2055/2919**. Independently rendered full-prompt diagnostics were **2808/3708**, but neither job was admitted. Diagnostic rendering was checked token-for-token against successful production preparation and never disables an admission guard.
- A valid small request measured **1005** prompt tokens and was rejected with an explicitly insufficient **512**-token input allowance. A separate pure-tokenization helper rendered **8022** tokens and was rejected by the default **6144**-token total cap without admitting a job. Default limits remain **6144 input, 2048 output, 8192 sequence**. UTF-8 envelope sizes are recorded separately in `TOKENIZER-RESULTS.json`.

Initial harness findings remain recorded: a frozen job requires constructing a changed test instance rather than assigning a field; diagnostic JSON key order must match production rendering; maximum cases rejected before chat rendering must not inherit a previous token count. Final measurements above come from the corrected, passing harness. None are model-answer accuracy results.

## Reproduce and review

On the Windows checkout, these reviewed commands create or inspect only external source copies and reuse approved offline images:

```powershell
python -B parallel/gpu/reviews/is068-v5/reconstruct.py
python -B parallel/gpu/reviews/is068-v5/apply_native.py
python -B parallel/gpu/reviews/is068-v5/run_review.py tests
python -B parallel/gpu/reviews/is068-v5/run_review.py tokens
```

For a Mac review, reconstruct its pinned base/layers using its existing procedure, verify all native preimages, apply `windows-native.diff` with command-local LF settings and `--unidiff-zero`, then verify all postimages. The Windows pointer helpers are not Mac deployment commands. Preserve every completed or failed reconstruction and do not reapply over a mismatched source.

## Remaining gates and rollback

Mac must independently review these three corrections, run its original-context/Fragment, completion and SQL-boundary checks, and confirm the exact coupled application/operator/policy pins. Maximum alias count does not guarantee a request fits its section budget; production must narrow retrieval or report the controlled budget hold without silent truncation. Both hosts then check current authorization, private route, original service retirement and resources before fresh, separate credentials and a new scoped UAC. The prior sixth grant stays retired.

Rollback means retaining the previous inactive application/runtime source pins and omitting the entire candidate stack. Do not deploy the unfixed upstream v5 stack as a rollback. Never reactivate retired credentials or replay a request. The sole evaluator runs the original70 unchanged only after fresh joint commissioning and browser-to-database proof. No live or human-acceptance readiness is claimed here.

## Supplemental operation and count targets

Four additional independent synthetic cases passed the actual SDK/compiled grammar: an averaged alias, adjacent summed-up alias with `standard` inside the label, row count filtered by a missing aliased column, and count of non-null aliased column values. Inputs were 1009, 1010, 1010 and 1009 tokens; outputs were 85, 85, 96 and 85 tokens. The row-count test initially exposed a harness assertion that allowed only metric/column identifiers; it now independently checks every identifier against the supplied authorized catalogue and permits a table measure only with count. Expected answers and runtime policy were unchanged. Seventy-two source tests passed after this targeted harness correction. This remains CPU grammar evidence, not measured model accuracy.

Package checksum note: helper-generated JSON and Markdown are now physically LF before SHA256SUMS is generated, matching repository attributes and checked-out peer bytes. Prior Windows CRLF worktree checksums for those text artifacts were not portable. Native source pre/post hashes, the unchanged native diff and policy above are unaffected.
