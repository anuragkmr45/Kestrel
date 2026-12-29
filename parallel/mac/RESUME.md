# Mac recovery checkpoint

2026-12-29 18:05 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **f799abb**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K25 K26 K34 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K23 period-only language forms in domain/plan.py, worker/deterministic.py and apps/mock_runtime.py. checks/period.py, tests/db/test_memory.py and Docker replay match the existing Windows projection. K25 scoring under development in checks/evaluation.py and tests/contract/test_evaluation.py.
- **Results** All 109 real Mac request projections matched GPU-K23-004, with 900 protected fields and 12 compactions. PG17 memory 8 and edit 5. Docker ten language controls and eight additional fallback or fault settings passed. Verify, capacity, 155 contract and 20 local integration tests. Separate six preliminary K25 scoring controls.
- **Limitations and failures** The initial 18 unsupported follow-up variants now map to period-only changes. Ordered history and language controls belong to one development family. Keep model and holdout gates open.
- **Earlier checks** f799abb K20 D02 sales pin, scoped historical revocation, 146+1 native PG17, ten loopback tests, ARM64 private Superset with 15 browser operations and monitoring passed. R13 c0afa79. R08 fea31cc. See development log for prior tests and corrections.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 21581a3. GPU-R05-PORTABLE-004 exported one AMD64 revision with no clean-host restore or merge. K21 environment check on CPU only. K19 still requires a later boot. Existing guard observed running, no issuance or result. Git relay published f799abb.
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

Finish K25 bound validation evidence in the PG17 journey and run negative scoring tests. Keep the earlier K18 projection identical. Do not score holdout until gated.
