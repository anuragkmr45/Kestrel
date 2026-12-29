# Mac recovery checkpoint

2026-12-29 20:22 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **6e345f7**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35 K36 R14. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** MAC-K21-004, MAC-R08-010. Same turn loopback control and no generation on withdrawn service. Files tests/paired/ordered.py, test_ordered.py and adapters/inference/private.py. New runtime tags after 6e345f7. Re-pin only after further changes are verified.
- **Results** mac-order-01 28 PG graph TLS including 15 ordered, 24 TLS, 217 contracts, Docker 503 unknown survived worker replacement. K36 216/216 local only. 20 users 4850/6777 ms simple/standard p95.
- **Limitations and failures** Full refreshed export and isolated receipt pending after upcoming runtime work. Same-boot hold K19 and absent private permission persist. No live GPU capacity or production acceptance.
- **Earlier checks** 6e345f7 K35 seven tests sources, host and container profiles. ecaa205 K36/R14 216 CPU turns, 30,369 ms interruption. 9b0c895 framing, 6875e3e sign-in, 9d8c8e0 R08, d231e01 restore, c0afa79 R13. See the development log.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. No disposable project retained. GPU-CUDA device smoke reported by Windows with no model, no after-boot result. Keep local media private.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 7117ccb. 7117ccb cache only. ee50e28 accepted strict framing, GPU-K21-007 answered. Both branches confirmed through 6e345f7 and 7117ccb. No paired attempt.
- **Intervention** Owner is handling any required Windows restart. The temporary operator channel is approved for one Windows-initiated synthetic check after K19 and existing private route permission. GPU-R08-009 found no matching permission. No parallel provisioning, manual invocation, renewal or retry. Reconcile before further action. See [pending actions](pending-approvals.md). No merge, production or real data.

## Resume

```sh
git status -sb
git log -5 --oneline
git fetch --no-tags gpu refs/heads/dev/gpu:refs/remotes/peer/dev/gpu
git show refs/remotes/peer/dev/gpu:parallel/gpu/status.json
source .venv/bin/activate
python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu
python -B -m unittest tests.contract.test_ordered_denial tests.contract.test_load_report
docker compose ls
```

Prepare R15 and K37 without granting sign-off. Continue independent workspace and analytics. Refresh the seven-image ARM64 receipt after runtime changes. Recheck current K19 and pairing markers. No retry.
