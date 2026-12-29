# Mac recovery checkpoint

2026-12-29 18:11 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **c6f10cc**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 K34 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K25 CPU evaluation in checks/evaluation.py and tests/db/test_journey.py plus negative controls and the K20 release-withdrawal case. MAC-K25-001 sent for review. K34 local effect checks next.
- **Results** PG17 148 + 1, ten Graph TLS. Extra 11 authority tests. Three journey checks, 5/5 reads, 2/2 abstentions, 87/87 fields, 8/8 sources at 443 bytes peak. Verify, capacity, 162 contract, 20 integration. See MAC-K25-001.
- **Limitations and failures** Scorer object ordering corrected after initial replay. No paired engine, holdout score or clean-host restore. K24 remains open.
- **Earlier checks** c6f10cc matched 109 actual app projections and ten Docker language variants. f799abb K20 D02 sales pin, scoped historical revocation, 146+1 native PG17, ten loopback tests, ARM64 private Superset with 15 browser operations and monitoring passed. R13 c0afa79. R08 fea31cc. See development log for prior tests and corrections.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot f9dbc63. GPU-K22-002, GPU-K23-007 and GPU-K33-003 accepted the Mac supplements. The original CUDA pair still needs a later boot and private permission remains unconfirmed. Guard observed running with no issuance or result.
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
python -B checks/isolated_pg.py --app-only --pattern 'test_dashboard_ledger.py'
```

K34. Verify the independent reviewer at tool dispatch, the private board service and receiver checks. Add denied variants with direct ledger counts and isolate outages. Keep other conversations available and any uncertain operations pending.
