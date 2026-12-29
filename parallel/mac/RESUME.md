# Mac recovery checkpoint

2026-12-29 20:50 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **f9d0cd0**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35 K36 R14 R15 K37. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K17 query page binding in apps/web/app/{page,rows}.tsx and tests. K32 product inspection at 935b1a9. Current 68-input ARM64 descriptor on f9d0cd0 plus the reviewed page. The new tests/db/test_history_window.py regression is private work in progress and will be committed with the fix.
- **Results** mac-rows-01. Typecheck, build, 15 web, 21 browser, isolated Chrome core cold restart and denial, all seven test source pins, verify.py, capacity, 229 contracts and 24 TLS. mac-focus-01 Chrome T1–T7 15/15 CPU with private Superset, 125 bars plus 15 swaps.
- **Limitations and failures** Pre-fix PG test_history_window reproduced pending admission drifting into later page during commit. The previous upper bound used the reader clock and transaction start. R08 no attempt or issue. K19 repeat and route pending. Offline ARM64 refresh needed after upcoming history changes.
- **Earlier checks** 935b1a9 all five R13 projects passed including withdrawal within 7254 ms, 279fa64 intact serving pairs now confirmed by Windows. ff7cbdd K36, 9aa00c0 28 graph TLS, ecaa205 216 CPU turns and c0afa79 R13. See development-log.md.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No disposable project retained. GPU-CUDA device smoke reported by Windows with no model, no after-boot result. Keep local media private.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 5afc5f1. GPU-K32-005 accepted optional order with explicit controls. GPU-R15-002 confirmed. GPU-K19-REPEAT-005 native BF16 control passed, same boot, no model. Latest publisher and monitor exited successfully. Public heads through f9d0cd0 and 5afc5f1.
- **Intervention** Owner is handling any required Windows restart. The temporary operator channel is approved for one Windows-initiated synthetic check after K19 and existing private route permission. GPU-R08-009 found no matching permission. No parallel provisioning, manual invocation, renewal or retry. Reconcile before further action. See [pending actions](pending-approvals.md). No merge, production or real data.

## Resume

```sh
git status -sb
git log -5 --oneline
git fetch --no-tags gpu refs/heads/dev/gpu:refs/remotes/peer/dev/gpu
git show refs/remotes/peer/dev/gpu:parallel/gpu/status.json
source .venv/bin/activate
python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu
python -B checks/isolated_pg.py --app-only --pattern test_history_window.py
docker compose ls
```

Fix the demonstrated cutoff defect using a committed history bound. Implement optional reverse reading and browser protections per MAC-K32-005. Keep the existing oldest-first contract. Refresh deployment pins and paired sources after testing. Review K19 and pairing markers without invoking provisioning.
