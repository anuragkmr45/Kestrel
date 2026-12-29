# Mac recovery checkpoint

2026-12-29 21:29 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **69e8168**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35 K36 R14 R15 K37. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** MAC-K36-003 host CPU, sealed reports, immutable load and overload. Review K32 GPU-K32-007 and 008. Both older PG reader checks failed and two passed after compatible overlays. Browser reproduced the missing final single-page head check. See working tree.
- **Results** Mac isolated 26 TLS, 29 PG graph, 18 Docker mock, 236 contract, three Node sampling. CPU 216/216, 224 complete intervals, 20-user 4810/6534 ms p95. 20-user SIGKILL recovery 31427 ms through readback. See mac-host-01 and mac-overload-03.
- **Limitations and failures** Fixed the stale variable and load build. Keep the incomplete attempts, prior 5051 ms simple class breach and T1 maximum 5061 ms. Do not use the older rollback reader under concurrent admission. Live paired GPU and K19 pending.
- **Earlier checks** 3051ccf 34 browser tests and actual private CPU journey 15/15. K09 e501a07 and K17 b60d98b. 935b1a9 all five R13 projects passed including withdrawal within 7254 ms, 279fa64 intact serving pairs now confirmed by Windows. ff7cbdd K36, 9aa00c0 28 graph TLS, ecaa205 216 CPU turns and c0afa79 R13. See development-log.md.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No disposable project retained. GPU-CUDA device smoke reported by Windows with no model, no after-boot result. Keep local media private.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 8f326ac. GPU-K32-008 requests single page legacy head controls, GPU-R08-020 confirms the receipt checks. Publisher current through 69e8168 and 8f326ac. No paired attempt observed.
- **Intervention** Owner is handling any required Windows restart. The temporary operator channel is approved for one Windows-initiated synthetic check after K19 and existing private route permission. GPU-R08-009 found no matching permission. No parallel provisioning, manual invocation, renewal or retry. Reconcile before further action. See [pending actions](pending-approvals.md). No merge, production or real data.

## Resume

```sh
git status -sb
git log -5 --oneline
git fetch --no-tags gpu refs/heads/dev/gpu:refs/remotes/peer/dev/gpu
git show refs/remotes/peer/dev/gpu:parallel/gpu/status.json
source .venv/bin/activate
python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu
python -B -m unittest tests.contract.test_host_cpu tests.contract.test_load_report
docker compose ls
```

Finish K32 safe rollback build and legacy browser controls for 0, 1, 24, 25 and 50. Recheck admission replay and release receiver, peer, retirement markers and publication.
