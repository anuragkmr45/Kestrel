# Mac recovery checkpoint

2026-12-29 17:37 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **fea31cc**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K25 K26 K34 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K32 visual comparison d22a44a, R08 client fea31cc, K33 operator telemetry in apps/monitor.py and scripts/validation/compose_monitor.py. See MAC-K33-001.
- **Results** Local user journey with six observed BI renders, 125 bars and 15 rejected swaps. Queue alert, unknown-generation retention and worker replacement passed. Verify, capacity, 152 contracts, 20 isolated transport tests, PostgreSQL 134 plus one and nine graph loopback checks passed.
- **Limitations and failures** Fixed two client failures on rotation and expiry. No real model, live joint trace or paired service acceptance. The next Docker build needs fea31cc. The initial browser and K33 trials predate that client change.
- **Earlier checks** K31 at 29e731b. Full native K18 Chrome T1–T7, private dashboard 350 and 180, fresh 270, conflict and prior branch restore. PostgreSQL isolated suite 132 plus one separate interruption case. See the development log and cases.csv for exact commits and commands.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot d96eff4. K19 still requires the later boot. GPU-R08-011 and 1c09cb1 confirm the isolated cutoff. GPU-K36-001 and d96eff4 require fresh stage coverage. At last inspection only the guard was active and the relay was behind. Check convergence before pairing.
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
python -B checks/capacity.py --self-test
```

Check the latest case rows before running anything. Rebuild local service images with the changed client and run `python -B -m scripts.validation.compose_mock` if the new client has no Docker evidence yet. Continue K25, K34, K35 and K36 CPU validation. Follow MAC-R08-005 without invoking or extending the pairing service.
