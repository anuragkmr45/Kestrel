# Mac recovery checkpoint

2026-12-29 17:18 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **fa4e473**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K25 K26 K33 K34 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K32 CPU journey fa4e473 and scripts/bootstrap/workspace.py. Joint R13 c0afa79. Next K33 local telemetry and incident validation. See mac-journey-01 and mac-workspace-01.
- **Results** 144 contract, 17 local integration, verify, capacity. Production Next and static builds, 12 web contract/recovery and nine workspace checks, K18 Chrome and Docker T1–T7 with 15/15 application routes. Two fresh R13 browser scenarios and headless workspace check passed.
- **Limitations and failures** Old composer pending during creation fixed at fa4e473. No interactive desktop timeout run or live model results. K25 still gates K32. Cache is disabled.
- **Earlier checks** K31 at 29e731b. Full native K18 Chrome T1–T7, private dashboard 350 and 180, fresh 270, conflict and prior branch restore. PostgreSQL isolated suite 132 plus one separate interruption case. See the development log and cases.csv for exact commits and commands.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 51b1113. GPU-R08-010 at 51b1113 is isolated evidence only. MAC-R13-002 acknowledged. No issuance. Relay last observed at a85a8c9. Confirm relay convergence before pairing.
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

Review the pending GPU handoffs and non-sensitive pairing markers. Continue K33 bounded local operator observations and failure tests. No new model route until the gates pass.
