# Mac recovery checkpoint

2026-12-29 18:37 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **95a9c3b**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K25 validation in eval/period/v1, checks/positive.py, tests/db/test_positive_period.py and scripts/validation/compose_positive.py. MAC-K25-002 requests an independent Windows projection review.
- **Results** PG17 exact K21 digest, ten seven-fact sets, 90/90 fields. Docker 10/10 each deterministic and simulated, 22 receipts including both setups, one simulated runtime and zero dashboard effects. Verify, capacity, 171 contract and 20 integration.
- **Limitations and failures** No real model time or live comparison. K24 remains gated. K35 Mac backup and restore pilot drill next. Holdout untouched.
- **Earlier checks** 95a9c3b R09 idle worker, PG17 160 plus one interruption and 13 loopback tests, Docker recovery and 23 migrations. d09cf90 K34 controls. d6a80f7 deterministic journey. f799abb scoped catalogue. c0afa79 R13. fea31cc R08. See development log for all prior checks.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot c6086df. GPU-K25-003 and GPU-K34-003 at c6086df agreed with eligibility and the private counts. Guard still running without issue or result. K19 awaits later boot evidence. Mac d09cf90 and peer c6086df publication checked.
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
python -B checks/isolated_pg.py --app-only --pattern 'test_positive_period.py'
```

K35. Inspect existing backup, role and BI boot procedures. Exercise logical export, digest checks, fresh volumes, reconciliation, explicit viewer isolation, rollback and resumption within disposable synthetic Compose only. Never restore over earlier state.
