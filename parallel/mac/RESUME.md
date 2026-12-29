# Mac recovery checkpoint

2026-12-29 19:52 UTC. Continue the Docker-first synthetic Kestrel pilot on **dev/mac**. Mac owns application, database, web, CPU BI, contracts, integration, documentation and the private working tracker. Windows owns its hardware, inference and operational evidence. No branch merge, direct publication, automatic restart or transfer of secrets outside the approved channel.

- Last verified commit before this checkpoint **9d8c8e0**. Find the checkpoint commit with `git log -1 --oneline -- parallel/mac/RESUME.md`.
- **35 verified** K01 K03 K02 R01 K04 K05 R02 R03 K06 R04 K09 K10 K07 K08 K11 K12 K13 K15 R05 K14 K17 K16 K27 R06 R07 R10 K18 K20 K22 K28 R12 K29 K30 K31 R13.
- **Partially implemented or awaiting evidence** R08 R11 K23 R09 K24 K32 K33 K25 K34 K35. See [status](status.json) for dependencies and both [cases](cases.csv) and [development log](development-log.md) for each acceptance boundary.
- **Remaining pilot** K19 K21 K26 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 remain gated.
- **Active work and files** K32 static sign-in locked until hydration, static gateway sockets released after delivery. K35 MAC-K35-004 updates the ARM64 kit. Preserve the earlier archive solely as evidence. K36 profile and probes in apps and scripts/validation, with uncommitted stream wake changes under test.
- **Results** mac-entry-01, 20 Chrome contexts instead of 19, 13 versus 96 sampled gateway connections. 11 workspace, 12 frontend contract and recovery, 193 Python contract and 24 loopback. Seven ARM64 images. Received core and test passed. K36 isolated SIGKILL with 20 admitted, one 429 and one cancellation, 19 correct results, original receipt recovered in 29,917 ms.
- **Limitations and failures** K36 baseline held after T4 at 20. First thread switch control confirmed 5 of 20 with 429s on 7 list and 13 branch reads. No active sessions reused. T1 p95 6,221 ms in the incomplete stage. K19 restart and permitted private route open. No proof of production capacity, failover, clean host, active-write recovery or release sign-off.
- **Earlier checks** 9d8c8e0 R08, 24 TLS, 13 PG graph, CPU faults. f6b6312 six receiver inputs passed, restoration 72,559 ms. 6659a11 ARM64 source and seven-image rehearsal, d231e01 PG restore. c8b8634 K25 ten paired CPU positions and 90/90 fields. 95a9c3b R09, PG17 160 plus one and 13 Graph TLS, Docker recovery. d09cf90 K34. d6a80f7 baseline. c0afa79 R13. fea31cc R08. See development log.
- **Environment** Apple Silicon, Python 3.12 virtual environment, Node 24, PostgreSQL 17, Docker Desktop 29.5.3 and Compose v5.1.4. Temporary received interrupted restore project. No permanent service changes. Updated ARM64 core and test media verified.
- **Already available** Local 0.3.0 app, tests, web, dev web and PostgreSQL images, CPU Superset 6.1.0 ARM64, native fallbacks and private R05 material. Windows reports verified vLLM 0.33.0 and Qwen3.5-4B BF16. Preserve the 621.47 installation and the original CUDA pair. Do not repeat downloads, installs or completed runs without a changed condition. Keep the tracked workbook pristine.
- **Windows** Last reviewed Git snapshot 5433ffc. 5433ffc independently reviewed Mac R08 non-issue and settlement. GPU-K21-006 requires unattributed rejection, authenticated health then one frozen generation. ae13f87 shows only an earlier orderly restart. Publisher through 9d8c8e0 and 5433ffc, no issuance or attempt.
- **Intervention** Owner is handling any required Windows restart. The temporary operator channel is approved for one Windows-initiated synthetic check after K19 and existing private route permission. GPU-R08-009 found no matching permission. No parallel provisioning, manual invocation, renewal or retry. Reconcile before further action. See [pending actions](pending-approvals.md). No merge, production or real data.

## Resume

```sh
git status -sb
git log -5 --oneline
git fetch --no-tags gpu refs/heads/dev/gpu:refs/remotes/peer/dev/gpu
git show refs/remotes/peer/dev/gpu:parallel/gpu/status.json
source .venv/bin/activate
python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu
python -B -m unittest tests.contract.test_load_score tests.contract.test_stream_pressure
docker compose ls
```

Review the interrupted restore. Serialize the sidebar refresh before opening the new branch. Run scripts.validation.load_browser at 20 before repeating synchronized browser trials and measuring stream wake changes. Finish K36 and R14 reports. Then prepare isolated GPU-K21-006 controls.
