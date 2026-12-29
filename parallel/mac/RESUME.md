# Mac recovery checkpoint

2026-12-29 20:12 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **9b0c895**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35 K36 R14. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K36 and R14 CPU stage complete. See MAC-K36-001. Source in scripts/validation/load*, apps/qa_load.py and apps/web/scripts/load.mjs. K35 refresh in progress, scripts/portable/teststage.py and tests/contract/test_stage_inputs.py prepared locally. Keep the 6875e3e offline media as historical evidence only.
- **Results** mac-switch-01 20/20 after 5/20. 216/216 CPU Chrome positions verified across four stages. At 20 users p95 simple 4850 ms and standard 6777 ms. One earlier simple miss at 5051 ms. Recovered worker in 30369 ms with 19 answers and one cancellation. 214 contracts including two test-copy probes, 24 TLS, 166+1 PG17.12, scale and catalogue passed. See MAC-K35-005 for offline restore.
- **Limitations and failures** GPU-K35-008 confirmed the tests image at 6875e3e contains the previous compose_core.py while the host ran the updated check. Rebuild and verify all test-only copies before new media. K19 later boot, private permission, live trials, clean host, production capacity and sign-off open.
- **Earlier checks** 6875e3e browser and ARM64 media. 9d8c8e0 R08. d231e01 three-store restore. c8b8634 K25 90/90. 95a9c3b R09. d09cf90 K34. c0afa79 R13. Exact commands and earlier evidence are in cases and the development log.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No disposable project retained. GPU-CUDA device smoke reported by Windows with no model, no after-boot result. Keep local media private.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 0b61642. GPU-K21-007 requires denying unmatched turns and holding unknown outcomes even on HTTP 503. GPU-K35-008 answered in MAC-K35-005. GPU-R08-016 answered in 9b0c895. Last direct publication check 9b0c895 and 0b61642, original main. Guard running, no issuance or attempt.
- **Intervention** Owner is handling any required Windows restart. The temporary operator channel is approved for one Windows-initiated synthetic check after K19 and existing private route permission. GPU-R08-009 found no matching permission. No parallel provisioning, manual invocation, renewal or retry. Reconcile before further action. See [pending actions](pending-approvals.md). No merge, production or real data.

## Resume

```sh
git status -sb
git log -5 --oneline
git fetch --no-tags gpu refs/heads/dev/gpu:refs/remotes/peer/dev/gpu
git show refs/remotes/peer/dev/gpu:parallel/gpu/status.json
source .venv/bin/activate
python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu
python -B -m unittest tests.contract.test_stage_inputs tests.contract.test_load_report
docker compose ls
```

Review the K36 commit. For K35 move checks/journey.py to the tests stage only. Verify all seven test copies inside the archive, pin the source and rebuild from a clean archive. Then finish GPU-K21-007 isolated controls including mismatched turn and unknown 503. No live try.
