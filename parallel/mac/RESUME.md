# Mac recovery checkpoint

2026-12-29 18:33 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **d09cf90**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** R09 idle summary scheduling in worker/idle.py, pilot.py, effects.py, flow.py, revisions.py, db/014_summary_work.sql and scripts/validation/compose_memory.py. New eval/period/v1 synthetic cases in preparation for K25, outside this checkpoint.
- **Results** PG17 160 plus one separate interruption, 13 loopback workflow, verify, capacity, contract 166, integration 20. Five idle scheduling tests. Docker two installers and 23 migrations, worker replacement, withdrawn receipt and ten protected reads with nine simulated proposals. Five-project R13 supplemental rerun on d09cf90 passed.
- **Limitations and failures** First 014 migration failed with an unqualified CREATE under the restricted search path. Fixed with explicit schema. Production tokenizer and delayed model tests outstanding. No clean-machine restore yet.
- **Earlier checks** d09cf90 K34 independent private BI and query review. d6a80f7 K25 one validation journey. c6f10cc K23 109 projections. f799abb K20 catalogue. c0afa79 R13. fea31cc R08. See development log for earlier checks.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot c6086df. GPU-K34-003 accepted d09cf90 effect counts and GPU-K25-003 agreed on the distinct positive inclusion family. K19 still needs a later boot. Guard active with no issuance or result. Mac d09cf90 published.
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
python -B checks/isolated_pg.py --app-only --pattern 'test_idle_history.py'
```

K25 verify the separate frozen inclusion family via actual authorized PG17 inputs and isolated Docker simulation. Then K35 scoped three-database backup and recovery. Keep the holdout sealed.
