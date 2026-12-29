# Mac recovery checkpoint

2026-12-29 18:00 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **497c0de**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K25 K26 K34 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K20 sales pin, historical revocation and D02 lineage through control migration 012, worker catalogue, control access and tests/db/test_sales_authority.py. See MAC-K22-002 for the review request, MAC-K33-002 for peer acknowledgment. No tracked workbook edits.
- **Results** PostgreSQL 17 passed 146 + 1 and ten separate Graph TLS cases. At 100 turns all 900 fields matched, with 12 summaries and a maximum six rows per examined scan in the recent window. Verify, capacity, 152 contract, 20 integration. Docker bootstrap, restart, migration drift refusal, separate synthetic identities, monitored private BI and interruption passed.
- **Limitations and failures** The missing sales pin, a retained answer after revocation, fixture carryover, a notification startup race and a slow origin join were corrected. A compatible retirement may attest an old receipt. New work must have the same active evidence. K24 and live K25 unavailable.
- **Earlier checks** R13 c0afa79 matched 72 CPU Superset checks with 863f145. K32 fa4e473 through d22a44a passed all fifteen Docker Chrome operations with 125 chart bars. K33 497c0de passed private queue and dashboard incident checks. R08 fea31cc passed nine Docker simulation variants including timeout and replacement. No two-host result.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. Isolated Compose monitoring run being retired. No persistent environment changes. Native fallbacks remain available.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 7fd2964. GPU-K33-002 and GPU-R08-013 reviewed. Windows reports successful isolated shutdown and accounting. K19 still requires a later boot. Guard observed running with no issue, attempt or result. Publisher and monitor last exits zero. The Windows one-release export check passed on two small fixtures. Full offline rollback remains open.
- **Intervention** Owner is handling any required Windows restart. The temporary operator channel is approved for one Windows-initiated synthetic check after K19 and existing private route permission. GPU-R08-009 found no matching permission. No parallel provisioning, manual invocation, renewal or retry. Reconcile before further action. See [pending actions](pending-approvals.md). No merge, production or real data.

## Resume

```sh
git status -sb
git log -5 --oneline
git fetch --no-tags gpu refs/heads/dev/gpu:refs/remotes/peer/dev/gpu
git show refs/remotes/peer/dev/gpu:parallel/gpu/status.json
source .venv/bin/activate
python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu
python -B checks/verify.py
python -B checks/isolated_pg.py --app-only --pattern 'test_journey.py'
```

Prepare a K25 deterministic validation run from K04. Report family, results, retained fields, source coverage, refusals, effects and timing. Preserve the frozen holdout and existing R08 limits. Keep the approved Git relay and single enrollment service untouched.
