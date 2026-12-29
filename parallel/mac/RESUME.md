# Mac recovery checkpoint

2026-12-29 19:12 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **d231e01**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K35 disconnected source build, installed image comparison, restored policy withdrawal and workspace check completed locally. See scripts/portable/images.py, scripts/validation/compose_received.py, docs/installation/offline-mac.md and MAC-K35-002.
- **Results** R05 native d231e01 rebuild with outbound IP denied passed 177 contracts, 161 PG plus one, 4 browser contracts and Next build. Seven archived Linux ARM64 manifests, 152 ordered layer positions, five Compose trials, Chrome and role withdrawal after rollback. K35 received interruption recovered in 73,260 ms and reverted in 25,853 ms. Current code 190 contract and 20 integration tests passed.
- **Limitations and failures** No continuous active-write RPO, separate site, full packet audit, signed release, redistribution clearance or actual GPU recovery. No eligible full-task closure while the queue waits on K19. Use the existing local release media and previous application. Do not restage or load again without a reason.
- **Earlier checks** c8b8634 K25 ten paired CPU positions and 90/90 fields. 95a9c3b R09, PG17 160 plus one and 13 Graph TLS, Docker recovery. d09cf90 K34. d6a80f7 baseline. c0afa79 R13. fea31cc R08. See development log.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 64cd185. 06c37d5 reconciled mac-restore-01. 3a1b598 verified 50 ordered AMD64 positions, 64cd185 checked two unprivileged CPU worker guests. ee0cdf7 held four mixed load stages and counted all omitted positions. Same Windows boot, no R08 issue or attempt. Confirmed GitHub publication through d231e01.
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
python -B -m unittest tests.contract.test_portable tests.contract.test_layers
docker compose ls
```

K36 and R14. Inspect lease selection, admission and the existing K33 local observer. Stage separate synthetic users in fresh disposable projects. Measure complete chat requests and preserve unsent and failed calls. Keep live worker saturation and largest-domain testing separate.
