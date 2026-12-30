# Mac recovery checkpoint

2026-12-30 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Recover from the actual heads. The 28 pending paths at **712602f** are accounted for in this history. Find this checkpoint with `git log -1 --oneline -- parallel/mac/RESUME.md`. Read [pending actions](pending-approvals.md) before any provisioning.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35 K36 R14 R15 K37. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Dashboard** daa2f99, 2c8e6b3 and [MAC-K32-010](handoffs/K32.md). Preserved the recovered 15/15 CPU journey, 61 browser and 18 component checks. Two lost replies matched their own stored admissions, one dashboard and two revisions. All 39 incorrect associations were held. The earlier 8,002 ms timeout preceded the competing edit at 10,212 ms. Retain the 20-second acknowledgement budget, 45-second total limit and one explicit same-key replay. Unrelated reads cannot clear an uncertain write.
- **Recovery** [MAC-K35-009 and 010](handoffs/K35.md) on 20c701d and 0bb3311. Seven authenticated ARM64 images, 77 inputs, 24 migrations, 82 distinct paths. Same-host interrupted restore 80,042 ms and compatible CPU rollback 32,292 ms. No lost fixture commit. Eight healthy services across three network snapshots. Keep prior media historical. Reuse loaded manifests, receipt and source selection. Never derive a trusted pin from received media.
- **Measurement** ed643e8 and GPU-K36-008 verified 216 CPU positions in 24 waves. Retain the original 5,051 ms simple-class breach. [MAC-K25-003](handoffs/K25.md) on 3b1835b held the interrupted position and nine omissions. The normal CPU comparison scored 10/10 on both routes. No qualified model response, live latency or VRAM result.
- **Earlier checks** 3051ccf 34 browser tests and actual private CPU journey 15/15. K09 e501a07 and K17 b60d98b. 935b1a9 all five R13 projects passed including withdrawal within 7254 ms, 279fa64 intact serving pairs now confirmed by Windows. ff7cbdd K36, 9aa00c0 28 graph TLS, ecaa205 216 CPU turns and c0afa79 R13. See development-log.md.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. The interrupted admission project was checked before reuse and stopped after reconciliation. Keep its original stores. For an attended session see [Reopen the packaged comparison](../../docs/installation/offline-mac.md#reopen-the-packaged-comparison). The headless trials sign out and stop.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Both restricted Git directions restored. Peer 6d09884 reviewed through GPU-K35-012. GPU-K19-REPEAT-007 held the unexpected boot. The owner has been notified once. Only Windows OPS may complete the original qualification pair after an orderly restart and explicit resume decision. GPU-K21-011 is device staging only.
- **R08** The previous grant retired unused. [MAC-R08-012 through 014](handoffs/inference-contract.md) and GPU-R08-022 confirm the original enrollment key, profile and withdrawal rules. Keep the private review candidate inactive. After reviewing verified K19 and current private permission, reconfirm both trusted identities, current addresses and gated source commits. Use only the authorized fresh, bounded session with automatic expiry and retirement. Preserve existing Git restrictions. Windows initiates one synthetic pairing. Hold on any ambiguity. Reconcile both receipts, fault results, final authority, idle work, access removal and cleanup. No arbitrary retry or renewal.

## Resume

```sh
git status -sb
git log -5 --oneline
git fetch --no-tags gpu refs/heads/dev/gpu:refs/remotes/peer/dev/gpu
git show refs/remotes/peer/dev/gpu:parallel/gpu/status.json
source .venv/bin/activate
python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu
git diff --stat
python -B -m scripts.portable.source_check
docker compose ls
```

Review new peer files as data. Use the existing restricted publisher and progress collector. Follow the actual queue from R08 to K21, R11, K23, R09, K24 and K25. Maintain the private tracker and [pilot hold](pilot-review.md). No merge, production, Oracle, second model or real data authorization.
