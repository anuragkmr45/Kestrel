# Mac recovery checkpoint

Updated 2026-12-29 16:42 UTC. Continue the Docker-first Kestrel synthetic pilot on **dev/mac**. Mac owns application, SQL, web, shared interfaces, CPU BI, tracker and integration. Windows owns its hardware, inference runtime, Windows implementation and evidence. Keep the Windows branch as reviewed data only.

- Last verified implementation **29e731b** K31. **34 verified** K01 K02 R01 K03 K04 K05 R02 R03 K06 R04 K07 K08 K09 K10 K11 K12 R05 K13 K14 K15 K16 K17 R06 R07 R10 K18 K20 K22 K27 K28 R12 K29 K30 K31. See status.json, cases.csv and development-log.md. Private working tracker updated through K31. Tracked master unchanged.
- Partial R08 R11 K23 R09 K24 have deterministic coverage, waiting for live dependencies. **R13 active**. Pending K19 K21 K25 K26 K32 K33 K34 K35 K36 R14 R15 K37. Production K38 K39 K40 R16 K41 K42 R17 K43 gated. Check the queue and [interventions](pending-approvals.md).
- K31 passed Chrome creation, editing, conflict and reload, history, denial, 350 and 180. 133 contracts, 15 integration, 132 PostgreSQL plus one separate interruption, 12 web contracts, seven workspace. K18 journey preserved 400, 350, 180, fresh 270 and T6/T7.
- Uncommitted R13 in apps/bi/lab.py, apps/board_acl.py, apps/board_service.py, deploy/docker/superset, tests/contract, scripts/validation/{native_access,compose_isolation}.py and apps/web/scripts/viewer.mjs. The first run found extra discovery fields. Bounded disclosure fixed. Restoring a removed role needed its original assignment ID. Now preserved in temporary metadata. Native owner, excluded, repeat, revoked and new grant passed with separate policy checks. Chrome open-session withdrawal and delayed second result passed before the final warehouse check. Five focused unit tests passed. Rerun changed boundaries only. No verified R13 closure yet.
- ARM64, Python 3.12 isolated environment and PostgreSQL 17, Docker Desktop 29.5.3 Compose v5.1.4, 35 GiB free at check. Local 0.3.0 API, PostgreSQL, web, development web, test and Superset 6.1.0 images available. No retained running project services at checkpoint. QA runs use fresh namespaces and auto-remove only owned test resources. Preserve installed tools, existing databases, native BI fallback, caches and verified images. Do not re-download the staged Windows 4B or vLLM 0.33.0 image.
- Windows fcd68ce through SSH. K30 accepted. GPU-K31-002 accepts headers. GPU-R13-003 requests a held final response with hide, navigation and revoke. K19 still needs subsequent boot proof, R08 needs paired identity. See [K19](handoffs/K19.md) and [K23](handoffs/K23.md). The separate publisher operator cleared both exact historical holds. Verified Mac 29e731b and Windows fcd68ce on GitHub. No repeat fix. MAC-R08-003 records the owner-approved encrypted transfer procedure, actual exchange deferred. No manual push, automation, merge or scanner disablement.

## Resume in the existing checkout

```sh
git status -sb
git log -5 --oneline
git fetch --no-tags gpu refs/heads/dev/gpu:refs/remotes/peer/dev/gpu
git show refs/remotes/peer/dev/gpu:parallel/gpu/status.json
source .venv/bin/activate
python -B checks/queue.py mac --peer refs/remotes/peer/dev/gpu
python -B -m unittest discover -s tests/contract -p test_viewer_gate.py
```

Next fix pending chat preview invalidation on visibility and history transitions, add the interrupted Chrome test, then rebuild the changed images and run `python -B -m scripts.validation.compose_isolation`. Check warehouse revocation and expiry, return R13 observations to Windows and advance CPU demonstration, operations and offline packaging. Use the existing progress log. Do not repeat successful installation, baseline, device or expensive benchmark runs without a changed condition.
