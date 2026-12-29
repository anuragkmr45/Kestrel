# Mac recovery checkpoint

2026-12-29 18:56 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **c8b8634**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K35 local cold recovery and application rollback. See apps/migrate.py, scripts/backup/logical.py, scripts/restore/logical.py, scripts/validation/compose_restore.py, docs/operations/recovery.md and MAC-K35-001.
- **Results** Bounded three-store exports and restores passed on normal and interrupted CPU journeys. Four queries, eight private witnesses and exactly sixteen operations survived. Latest recovery 70,175 ms normal and 73,298 ms interrupted. Rollback 25,722 and 26,226 ms. Owner, viewer and two revisions checked including 350/180 and original keys. 177 contracts and 20 integrations passed.
- **Limitations and failures** Local same-host rehearsal and quiescent cut only. K32, K33, two isolated refreshed release inventories, target egress and paired live GPU evidence remain open. No same-site test can establish Q7.
- **Earlier checks** c8b8634 K25 ten paired CPU positions and 90/90 fields. 95a9c3b R09, PG17 160 plus one and 13 Graph TLS, Docker recovery. d09cf90 K34. d6a80f7 baseline. c0afa79 R13. fea31cc R08. See development log.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No project services retained at checkpoint. Other Docker projects and native installations preserved.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot f2bf8b2. Windows 4630b77 confirmed R09 intervals. dfb4fe5 confirmed K25 input bytes. f2bf8b2 loopback TLS confirmed 20 arrivals, ten dispatches and 170 rejected variants without production inference. K19 unchanged, no R08 issue or attempt. Last confirmed Mac publication c8b8634.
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
docker compose ls
```

Check for an existing disconnected rebuild before starting one. Verify the R05 kit under outbound IP denial, then package the reviewed ARM64 images by immutable digest and validate by fresh isolated Compose import. Retain the compatible earlier app and the original private media. Keep the left and right host evidence separate.
