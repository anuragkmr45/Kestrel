# Mac recovery checkpoint

2026-12-29 19:27 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **6659a11**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K35 MAC-K35-003 now checks six late receiver inputs and installed layers before project creation. The independent K36 profile, browser observer, load ledger, resource probes and tests are in development under apps, scripts/validation and tests/contract.
- **Results** K35 changed receiver passed 192 contract and 20 integration tests, full interrupted offline recovery 72,559 ms, rollback 25,691 ms, R13 denial and regrant and isolated live K28 drafts. K36 initial five identities and single Chrome journey passed. Joined ledger validation in progress.
- **Limitations and failures** No continuous active-write RPO, separate site, full packet audit, signed release, redistribution clearance or actual GPU recovery. No eligible full-task closure while the queue waits on K19. Use the existing local release media and previous application. Do not restage or load again without a reason.
- **Earlier checks** 6659a11 ARM64 source and seven-image rehearsal, d231e01 PG restore. c8b8634 K25 ten paired CPU positions and 90/90 fields. 95a9c3b R09, PG17 160 plus one and 13 Graph TLS, Docker recovery. d09cf90 K34. d6a80f7 baseline. c0afa79 R13. fea31cc R08. See development log.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. Transient K36 CPU load project only. No retained test services. Preserve existing private release media and environments.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 953cef7. 953cef7 CPU receiver review addressed. 2e1ded6 credential change handling to cross-check locally. Original CUDA pair still awaits later boot. Guard running without issuance or attempt. Exact reviewed publisher checksums, see log.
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

Finish the synthetic load ledger and resource gates, verify failed and omitted requests and run the staged Chrome profile. Cross-check R08 credential replacement locally without touching the provisioning service.
