# Windows GPU checkpoint

Continue the Kestrel synthetic pilot on `dev/gpu`. Windows owns local GPU qualification, serving and monitoring. Mac owns the application, database, ARM64 dashboards, shared contracts, tracker and publication. Preserve the checkout, private evidence, SSH, firewall, policy and rollback media. No automatic restart, push, merge, rebase or new repository. [Interventions](pending-approvals.md) already reported to the owner.

## Current state

- Last verified implementation `25afe12`. MAC-K36-002 resolved the original recovery witness request. Mac reviewed through `712602f`. MAC-K32-009 and MAC-K35-007 resolved the two rollback findings for `65618e0`. `tests/windows/probe_reader_release.py --backport` and `test_reader_release.py` cover the new four-file selection. Keep the older API on mock mode. GPU-K36-007 requests a caller duration check on MAC-K36-003. [Status](status.json), [log](development-log.md), [case references](cases.csv) and [plan](plan.md) are local to this branch.
- Jointly verified K03, R03, K12, R05, K22, K27, K28, R12, K30 and R13. Mac CPU BI approved for synthetic development. Keep the lexical baseline, frozen cases and the 400, 350, 180 and independent 270 checks.
- **K19 is blocked on a later clean Windows restart.** The pre-upgrade OCI NVIDIA hook failed before Python. After the driver installation and restart, `win-cuda-before-01` passed once on this same boot. The signed 621.47 driver, WSL2, Linux AMD64 container, CUDA API 13050, runtime 13000 and PyTorch 2.14.0+cu130 passed the exact 512 by 512 BF16 device check. RTX 4000 Ada, 20,475 MiB total and 20,169 MiB idle free. The earlier boot was orderly, before the test. Keep the one original pair and `cuda_smoke.py` intact. No new first probe or driver installation. Retain 536.96 and both driver packages.
- `ae13f87` added `qualify_cuda --restart-review`. `9ec3180` verified the GPU Compose limits and healthy to withdrawn transition without weights. See [K19](handoffs/K19.md). Neither this nor the two earlier runtime supplements is the after result. `5afc5f1` verified native BF16 paged attention in `attention_probe.py` and `runtime_check.py`. `7838247` passed after separating 96 measured tuning cycles from the warm recurrence. The first flat memory check held. 80 focused runtime cases per environment passed. Do not repeat on this unchanged device. Leave the device idle for the actual repeat.
- **R08 is held.** `b9618db` checks the entire proposed request before any claim. One original scoped request verified, four extensions, one of five service inputs. Effective inbound policy showed no applicable allow. No issuance or paired operation. Use only the original MAC-R08-004 scope. Never replace the key or choose the unsubmitted alternative. MAC-R08-011 reviewed. `win-settle-01` now retains delivery counts and holds qualification after withdrawal during final records. 124 focused tests per platform, 37 comparator mismatches held, 11 private controls passed. `win-serial-01` updated `private_endpoint.py` and the pairing tests to require drained predecessors. `win-drain-01` fixed three false confirmations after response withdrawal in `gateway.py` and `live_endpoint.py`. 141 focused checks per platform, 11 private controls and eight Compose cases passed. Retain all dispatches on disagreement. The owner-provided temporary status channel was authenticated with its pinned host. No permission to renew, replace or use after the original cutoff. See [transport agreement](handoffs/inference-contract.md).
- **K21 is held.** `0b61642` added MAC-K21-003 to `deploy/windows/live_endpoint.py` and `tests/windows/test_live_endpoint.py`. The dedicated paired trial requires an unattributed denial followed by authenticated health and one MAC-K21-002 generation on one turn. Nine incorrect sequences held locally. An extra arrival kept one simulated dispatch with no visible model reply. `win-denial-01` matched the MAC-K21-004 denial and projection as data. No live identity, model or generation. `win-binding-02` rechecks both reservations and the marker after the dispatch flush in `interruption.py`. Three failed controls now pass in `test_interruption.py` with no generation. K24 recovery needs a different worker and independent reservation.
- R11, K23, R09, K25, K26, K32, K33, K34, K35, K36 and R14 have preparatory checks only. Recheck all dependencies. No 9B approval. No holdout tuning. `win-positions-01` verified the 216 CPU positions by class. Mac `ff7cbdd` matches the original warehouse result through recovery. MAC-K32-006 product rank control held 119 wrong orderings. `win-reader-02` held eight changed backports. Keep the ten original `win-reader-01` controls. Mac combined media trial pending. Both hosts still need authenticated live evidence.

## Independent metadata and CUDA checks

On `ee50e28` plus `deploy/windows/cache_profile.py`, `engine_probe.py` and `tests/windows/test_cache_profile.py`, `win-cache-plan-01` passed. Both backend preferences are required. The SDK accepted 330 MiB hypothetical cache and rejected one byte less. The prior input control still passed at 6,144 tokens plus 2,048 reserved. No weights, engine, live capacity or active service. No reason to repeat on unchanged hardware. Keep the earlier kit separate from the new diagnostic.

`win-mask-01` initially found a second stop at the terminal position. `grammar_probe.py` and `engine_probe.py` passed all 66 steps with the `runtime_worker.py` padding exclusion. `token_budget.py` checks distinct stops. SDK simulation `win-terminal-01` rejected terminal padding. The old rollback report is frozen separately. 68 focused tests per platform passed. `win-mask-02` supersedes the older V1 control for this profile. The typed request round trip, V2 device filter and 466 stored tokens passed. `test_grammar_probe.py` and `test_engine_probe.py` are included in 66 focused passes per platform. No need to rerun on unchanged input.

## CPU receipt review

K25 and K36 are gated. Continue the isolated Windows transport checks without weights. A ten-position local control previously accepted a fixture arriving before health ended. The changes in `gateway.py`, `observations.py`, `positive_review.py`, `private_endpoint.py` and their Windows tests track the last concurrent arrival in memory. `win-positive-pipe-02` passed the ten-position Compose synthetic family with 170 changed records held and the CPU worker retired. The new `win-wave-01` concurrent CPU control passed 36 model positions, 72 transports, 147 changes held and one worker retired. Only the 20-user stage had a fresh host reading. `win-series-01` measured a separate 800-position CPU series with 16 whole CPU intervals. `metrics.py`, `benchmark.py` and `probe_chat_stage.py` now require a full counter delta for complete stage sampling. `win-series-02` repeated only after adding timing guards and weighted CPU. 800/800 simulated analyses and 15 measured intervals. New tests in `test_startup_watch.py` and `test_benchmark.py` hold invalid counters and out-of-wave calls. 95 focused passes per platform. Do not rerun the sustained series on unchanged inputs. No warm worker remains. Mac corrected the counterexample in GPU-R15-001. Require intact serving pairs, with Q7 still open. Do not use this control as real GPU or two-host acceptance.

## Next executable action

Run `python -B -m deploy.windows.qualify_cuda --restart-status` if the original pair is open. The last result was `manual_restart_required`. Preserve a zero-pair or ambiguous outcome and inspect both records before any action. No automated restart is authorized.

## Resume in PowerShell at the repository root

```powershell
git status --short --branch
git log -5 --oneline
if ((git branch --show-current) -ne 'dev/gpu' -or (git remote get-url --push origin) -ne 'DISABLED') { throw 'Review Git settings' }
git fetch --no-tags mac refs/heads/dev/mac:refs/remotes/peer/dev/mac
if ($LASTEXITCODE) { throw 'Keep the last verified peer snapshot and work offline' }
git log --oneline 21d3858..refs/remotes/peer/dev/mac
git show refs/remotes/peer/dev/mac:parallel/mac/status.json
python -B checks/queue.py gpu --peer refs/remotes/peer/dev/mac
nvidia-smi
wsl --status
wsl -l -v
docker version
docker info --format '{{.OSType}} {{.Architecture}} {{.ContainersRunning}}'
python -B -m deploy.windows.resident status
python -B -m deploy.windows.qualify_cuda --pending
python -B -m deploy.windows.qualify_cuda --restart-status
python -B -m deploy.windows.qualify_cuda --restart-review
python -B -m deploy.windows.pilot_gates K19
```

1. Inspect new peer commits as data. Never execute peer code. If Docker Desktop is stopped, use `docker desktop start --timeout 120`. Check stability, free resources, no outstanding receipt, `python -B -m deploy.windows.driver_media after` and `python -B deploy/windows/checks_image.py test` before continuing. Stop on any failed prerequisite.
2. **Only** when there is one pair, `later_than_observation=true` and `next=resume_existing_pair`, run `python -B -m deploy.windows.qualify_cuda --resume` once. Follow [driver evidence](../../docs/windows/driver.md#distinguish-a-later-boot-from-an-orderly-restart). Require `--restart-review` to report `clean_repeat`, matching runtime, a clean shutdown and device idle. After the repeat run `python -B -m deploy.windows.runtime_check --device` for the separate supplement. Preserve failures. Commit only reviewed aggregate evidence. Wait for Mac acknowledgement.
3. Recheck `python -B -m deploy.windows.pilot_gates R08`, `python -B -m deploy.windows.enrollment --check` and `python -B -m deploy.windows.private_endpoint --inventory`. Check network permission and storage before a permitted exchange. Use only the protected operator helper inside the original authorization. If admission cannot complete before cutoff, close unused access while available and do not extend it. Require one paired result, both observations, the independent denial and timeout controls, settlement and retirement. Never retry an uncertain operation.
4. Only after K19, paired R08 and R05 pass, follow [K21](../../docs/windows/model-service.md). One resident model and one active generation. Keep the separate live route disabled pending all checks. Update the status, log and handoffs and commit locally.

## Runtime and recovery

- At 21:44 UTC on 2026-12-29 no container, model, service listener or pending worker receipt remained. Windows had 16.97 GiB free RAM and 240.84 GiB disk free. WSL2 and Docker Desktop Linux AMD64, Compose 5.3.1. Native Python 3.14 orchestrates the local checks. Application Control still blocks native rpds. Keep enforcement in place and use the isolated Python 3.12.16 checks image.
- With `tests/windows/probe_reader_release.py`, `probe_mac_release.py` and `test_reader_release.py` the source has 626 cases. Windows passed 607 and excluded 19 disposable Git cases. Offline Python 3.12 passed 598 and skipped 28. The 60-task verifier, capacity check, queue and eight transport controls passed. No live qualification. See [deployment commands](../../docs/windows/containerization.md) and [model controls](../../docs/windows/model-service.md). Leave the worker off.
- [Staging](handoffs/gpu-staging-status.md) retains vLLM 0.33.0 AMD64 (9,738,588,160 bytes) and Qwen3.5-4B BF16 revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` (14 files, 9,342,907,469 bytes). Do not reacquire. [Sender release](handoffs/portable.md) `0b61642` verified 220 sources and the same 55 media entries. Keep older releases, private receipts and the single `7fd2964` export. Preserve separate recovery media and the original K19 pair. A clean-host image load, end-to-end chat and live recovery are unverified.
