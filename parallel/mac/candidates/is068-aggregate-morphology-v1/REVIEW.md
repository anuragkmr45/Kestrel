# Offline Windows aggregate morphology review

Status: isolated development candidate; not deployed or runtime-authorized.

## Exact base and scope

This patch applies only to the Windows planner source reconstructed from the reviewed K24/I06 base `080d988` plus the reviewed compound and v4 alias layers already used in the v2 candidate. The pre-patch and post-patch hashes for all five touched or added files are recorded in `MANIFEST.txt`.

The candidate changes `deploy/windows/plan_labels.py`, the isolated Mac and Windows v4 alias projection reserved-word sets, and their isolated tests. This keeps the new operation word `averaged` from being registered as a catalogue alias. The Mac runtime, Windows active runtime, v3 wire, bridge, inference service, model, and live deployment are unchanged.

## Change

- Recognize `averaged` as the approved `avg` operation.
- Treat `summed up` as one exact adjacent operation phrase. The malformed-particle guard is scoped to the current operation clause so a valid earlier `summed up` or an approved value named `Up` does not hide a later measure.
- Reserve `averaged` consistently in the isolated Mac v4 emitter and Windows v4 receiver.
- Keep the finite operation vocabulary and the existing independent subject/aggregate permission checks.

## Evidence

Environment: existing Mac `.venv`, Python 3.12; isolated source reconstructed from the pinned candidate layers. No model or GPU was used.

- New renamed-schema aggregate tests: 5 passed.
- Existing v4 alias candidate tests after the planner change: 33 passed.
- Existing count-target tests: 7 passed; presence tests: 12 passed.
- Targeted Ruff: passed with `ISC004` ignored because the unchanged candidate source has an unrelated implicit-string-concatenation finding at `plan_labels.py:425`, and `SIM117` ignored for a pre-existing nested context-manager style finding in the v4 candidate test.
- No Windows tokenizer, actual GPU inference, live service, cross-host integration, or reserved evaluator run was performed.

The tests cover both operation-before-subject and subject-before-operation wording on `telemetry.meter_cycles` / `telemetry.stations`, two measures in one question, an approved category value named `Up`, an unapproved operation, an unknown measure subject, multiple operations, and malformed/nonadjacent `up` forms. The v4 alias test covers `averaged` rejection at the emitter and receiver.

Independent composition review generated 432 two-measure prefix/postfix/conjunction combinations: 308 were supported and 124 canonical counterparts were also unsupported, with zero new failures relative to supported equivalent forms. These counts describe existing parser coverage; they are not acceptance criteria or 124 newly identified defects.

## Remaining review gates

Independent Windows source review; application by the Windows owner to its isolated candidate; Windows CPU/tokenizer regression; paired Mac semantic validation; actual cross-host integration; and any release/activation review. The patch is not evidence for the fixed assessment panel or live human readiness.
