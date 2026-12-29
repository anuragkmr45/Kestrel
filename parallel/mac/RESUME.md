# Mac recovery checkpoint

2026-12-29 21:11 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **e501a07**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35 K36 R14 R15 K37. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K09 and K32 initial latest window in page.tsx and lib/turn-window.ts with Chrome controls. The ARM64 release descriptor uses 75 pinned sources and 24 migrations. K36 and R14 whole-host sampling in progress in apps/web/scripts/host-cpu.mjs, scripts/validation/host_cpu.py and load modules. Check git status first.
- **Results** mac-window-01 typecheck, build, 16 web, 34 Chrome. 100 private turns, forward-only reader, 101 after returning. Core restart, 15/15 R02 routes on CPU Chrome with private BI, 125 bars and 15 swaps. Verify, capacity, 229 contract and 24 integration plus four Mac host reporting tests in development.
- **Limitations and failures** Fixed a stale test fixture and framework alert selector. e501a07 isolated digest hold reproduced and resolved with exact local finding only. No issuance or attempt. Peer reports original boot and private permission open. Reissue an offline kit only after image changes stop.
- **Earlier checks** K09 e501a07 and K17 b60d98b. 935b1a9 all five R13 projects passed including withdrawal within 7254 ms, 279fa64 intact serving pairs now confirmed by Windows. ff7cbdd K36, 9aa00c0 28 graph TLS, ecaa205 216 CPU turns and c0afa79 R13. See development-log.md.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No disposable project retained. GPU-CUDA device smoke reported by Windows with no model, no after-boot result. Keep local media private.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 73937ba. GPU-K32-006 119 incorrect permutations rejected. GPU-K36-006 800 loopback CPU analyses requires in-stage sampling. GPU-R08-019 late withdrawal can yield four confirmations despite a complete Mac response. Hold any mismatch. Publisher verified e501a07 and 73937ba, monitor exit 0.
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

Finish K36/R14 counter coverage and test all stages with refreshed web and API images. Verify the 29 private evidence records before using any summary. Review peer, retirement markers and publication. No live qualification.
