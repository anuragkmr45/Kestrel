# Mac recovery checkpoint

2026-12-29 17:12 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **bd66edb**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K25 K26 K32 K33 K34 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** MAC-R13-002. Original implementation c64c798 with GPU-R13-004 at 863f145. Mac K32 browser work in apps/web, scripts/validation/compose_viewer.py and tests/contract/test_browser_pair.py is in preparation.
- **Results** Joint R13 matched 72 observations. R08 client bd66edb. Mac verify, capacity, 144 contract and 17 integration checks passed. K32 CPU-only restored the results, 15 observed successful browser operations after correcting thread switching.
- **Limitations and failures** Browser first interacted with the old composer during thread creation. Fixed and reran the entire journey. Live model route unavailable. Cache disabled.
- **Earlier checks** K31 at 29e731b. Full native K18 Chrome T1–T7, private dashboard 350 and 180, fresh 270, conflict and prior branch restore. PostgreSQL isolated suite 132 plus one separate interruption case. See the development log and cases.csv for exact commits and commands.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 863f145. Windows verified R13. GPU-R08-009 reported seven preflight checks with no issuance. Same boot and absent inbound permission. Keep the private guard untouched.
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
```

Complete the K32 CPU evidence and a controlled interactive workspace. Repeat changed browser paths in isolation. Monitor the peer and private aggregate markers without initiating pairing.
