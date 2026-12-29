# Mac recovery checkpoint

2026-12-29 17:02 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **c64c798**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **34 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 R13. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K25 K26 K32 K33 K34 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** R13 Mac evidence at c64c798. R08 MAC-R08-005, adapter, smoke client and offline counter comparison. Work through K32 synthetic Chrome and Docker coverage.
- **Results** 17 isolated integration and 141 contract tests, verify, capacity self-test and the rebuilt Compose test project passed. See mac-mtls-03. Mac R13 succeeded on the isolated CPU receiver across native access, expiry, regrant and held browser replies.
- **Limitations and failures** Mixed issuers and route reuse after retirement reproduced on loopback then fixed. No paired test or real model evidence.
- **Earlier checks** K31 at 29e731b. Full native K18 Chrome T1–T7, private dashboard 350 and 180, fresh 270, conflict and prior branch restore. PostgreSQL isolated suite 132 plus one separate interruption case. See the development log and cases.csv for exact commits and commands.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 85dfd12. GPU-R08-008 confirmed the original profile. K19 still requires the original repeat. Latest selector and vLLM configuration supplements are independent of the required boot. GPU-R13-003 findings addressed on Mac. Await review.
- **Intervention** Owner is handling any required Windows restart. The temporary operator channel is approved for one Windows-initiated synthetic check after K19. No parallel provisioning, manual invocation, renewal or retry. Reconcile before further action. See [pending actions](pending-approvals.md). No merge, production or real data.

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

Inspect aggregate state only and review the peer reports. Do not initiate pairing on Mac. Next extend scripts/validation/compose_viewer.py to start T1–T4 in the browser before a disposable private dashboard, and keep K32 live acceptance pending K25 and R13.
