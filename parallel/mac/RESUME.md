# Mac recovery checkpoint

2026-12-29 18:26 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **d6a80f7**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K34 guard decisions in worker/review.py, the BI adapter, db/013_draft_release.sql and scripts/validation/compose_guards.py. Review via MAC-K34-001. Next R09 automatic scheduling and a distinct K25 validation family.
- **Results** PG17 155 + 1 interruption, 13 synthetic graph TLS, 166 contract and 20 integration, verify and capacity. ARM64 migrations, drift, private lost-response BI, stopped adapter and release withdrawal passed. No additional effects on denial. R13 rerun passed native and Chrome revalidation sections so far.
- **Limitations and failures** Initial failures for substituted exclusions, retirement after BI reservation and missing migration registration fixed. K23 K32 and paired qualified inference unavailable. Existing summaries work when invoked explicitly but idle scheduling is missing.
- **Earlier checks** d6a80f7 K25 deterministic 10/10 cases 87/87 fields and 8/8 source checks. c6f10cc K23 matched 109 projections. f799abb K20 scoped source guards and D02 v2 pin. R13 c0afa79. R08 fea31cc. See the development log for prior checks.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. One disposable R13 Compose harness running serially during this checkpoint. Let it finish. No persistent application started.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 064ee2d. GPU-K25-001/002 reviewed deterministic scoring, 121 held mutations and proper accounting of missing service. GPU-K34-001 reviewed CPU cases. K19 still needs a later boot. Guard active, no issuance or result. Publisher and monitor last runs succeeded.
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
python -B checks/isolated_pg.py --app-only --pattern 'test_tool_guards.py'
```

Finish R13 regression and schedule branch-local summaries only between interactive jobs. Keep verified state authoritative over optional context. Exercise actual worker restarts, foreground contention and revocation.
