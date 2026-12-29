# Windows GPU restart checkpoint

Resumed on 2026-12-29 from `ea7a455` after the driver restart. This checkpoint now needs one further owner-controlled clean Windows boot for the K19 repeat. Continue the Windows GPU and shared pilot work on `dev/gpu` in the existing checkout. No merge, rebase, force update, publication, new repository, automatic restart or change to SSH, firewall or application control. Keep the Mac branch, contracts and master workbook intact. Never execute unreviewed peer code.

## State to recover

- Jointly verified K03, R03, K12, R05, K22, K27, K28 and R12. The starter and both GPU refreshes have separate retained pins. K22 used lexical retrieval without an extra embedding model.
- **K19 in progress.** NVIDIA setup returned 0. Windows sees signed 621.47, CUDA UMD 13.5 and RTX 4000 Ada WDDM, 20,475 MiB total and 20,169 MiB free at idle. The ten-minute check had no display or hardware errors. No setup process or Windows restart flag remained. Preserve rollback 536.96 and the exported original package. Do not reinstall.
- **One private K19 pair is open.** The pre-restart NVIDIA OCI hook crashed in NVML detection before Python started. After the upgrade restart, `win-cuda-before-01` passed once. WSL2, the local container, PyTorch 2.14.0+cu130, CUDA API 13050, runtime 13000 and exact 512 by 512 BF16 all passed. The same-boot guard rejected a repeat. No worker, outstanding model receipt or test container remained. Do not create a new first record or edit the approved smoke script.
- [Staging report](handoffs/gpu-staging-status.md) retains the full identities and checksums. vLLM 0.33.0, 9,738,493,172 distinct compressed bytes, 9,738,588,160-byte archive. Qwen3.5-4B BF16 revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`, 14 verified files, 9,342,907,469 bytes. Retain all files under `%LOCALAPPDATA%\Kestrel\development` outside Git. No 9B acquisition.
- CPU checks use the approved offline Docker Python 3.12.16 environment. Use native Python for standard-library orchestration. The old native rpds denial stays enforced. The post-upgrade checks passed verification, capacity and 212 tests with 21 host-specific skips before adding native diagnostics. 41 focused native tests then passed. Windows mock TLS, lifecycle, limits and supervision are implemented through `a690f5f`. [4000 CPU calls](../../docs/windows/benchmarks.md) passed. [Compose controls](../../docs/windows/containerization.md#tested-one-shot-profiles) passed, including a device supplement on this same boot. No GPU model or full-chat result.

## Current checkpoint

K27 and K28 are jointly verified at Mac `be05f8b` and `661e032`. Mac Docker comparison `5c81d5c` accepted at Windows `581c993`. [R12](handoffs/R12.md) passed jointly at Mac `5e2e417` and Windows `60165b3`. The [K30](handoffs/K30.md) offline comparison awaits the K29 ledger and native edit evidence. [MAC-K19-REPEAT-001](handoffs/K19.md) was reviewed through `d925eaf`. The owner message reached Windows but local clock, uptime and boot events still match the first observation. No later OS boot was measured. No after run attempted. After a Windows restart recheck the actual evidence before any container qualification. Keep using the approved runtime and original rollback media.

## Resume in PowerShell at the repository root

Wait for the owner to confirm the second restart. If the local Docker Desktop Linux engine has stopped, use `docker desktop start --timeout 120`. Inspect any remaining edits before working. Preserve simultaneous Windows coordination edits. Stop on unexpected results.

```powershell
git status --short --branch
git log -5 --oneline
if ((git branch --show-current) -ne 'dev/gpu' -or (git remote get-url --push origin) -ne 'DISABLED') { throw 'Review branch or publication setting' }
git ls-remote mac refs/heads/dev/mac
git fetch mac refs/heads/dev/mac:refs/remotes/peer/dev/mac
if ($LASTEXITCODE) { throw 'Review peer connectivity' }
git log --oneline 5e2e417..refs/remotes/peer/dev/mac
git show refs/remotes/peer/dev/mac:parallel/mac/status.json
python -B checks/queue.py gpu --peer refs/remotes/peer/dev/mac
nvidia-smi
wsl --status
wsl -l -v
docker version
docker info --format '{{.OSType}} {{.Architecture}}'
python -B -m deploy.windows.resident status
python -B -m deploy.windows.qualify_cuda --pending
python -B -m deploy.windows.windows_probe | python -B deploy/windows/readiness.py
python -B -m deploy.windows.driver_media after
if ($LASTEXITCODE) { throw 'Review driver, display and media' }
python -B deploy/windows/checks_image.py test
if ($LASTEXITCODE) { throw 'Review CPU checks' }
python -B -m deploy.windows.pilot_gates K19
if ($LASTEXITCODE) { throw 'Review K19 prerequisites' }
```

Review changes since Mac `5e2e417` as data. Check WSL2, idle GPU, display stability and verified local image. If there is exactly one open pair, run `python -B -m deploy.windows.qualify_cuda --restart-status`. Only when `later_than_observation` is true and the next action is `resume_existing_pair`, run `python -B -m deploy.windows.qualify_cuda --resume`. If it reports `manual_restart_required`, the owner still needs to restart. If zero pairs are open inspect the private before and after records first. Never issue a new first probe blindly. After a successful repeat verify both records, clean shutdown and device idle before committing the K19 verdict and returning evidence to Mac. After the pair run `python -B -m deploy.windows.runtime_check --device` for a new private supplement. [Dependency notes](../../docs/windows/compatibility.md) cover the two pip findings and the compiler cache. Keep it separate from the original pair. See [K19](../../docs/windows/driver.md#k19-device-check). The default PowerShell policy restricts script files. Use native Python instrumentation and keep policy enforcement in place.

## Remaining dependencies and handoffs

1. K19 precedes R08. Verify MAC-R08-001 with a provisioned private identity and route. Return denial, rotation, interruption, timeout, idle and trace counts. MAC-K24-003 and MAC-K24-004 need an independently authenticated operator channel and real retirement evidence. The synthetic receipt shape passed at `f09f2e1`. Never transmit credentials or raw evidence through Git.
2. K21 needs K19 and paired R08 plus R05. Keep the endpoint disabled. Then use [local checks](../../docs/windows/model-service.md) with MAC-K21-002. CPU controls matched 400 and 6144 tokens and rejected 6145. Use [the gated model window](../../docs/windows/model-service.md#one-paired-k21-request) from `cce2cb0` only for the agreed paired control. No K24 exercise on the same worker. One active generation and one model only. R11, K23, R09, K25 and K26 need the live baseline and their backlog prerequisites. Preserve the frozen holdout. K26 lacks challenger download authorization.
3. Mac-local CPU Superset is approved. K27, K28 and R12 closed jointly. Check the K29 ledger and K30 handoff. K30, R13 and K32 depend on BI and Mac integration. K33, K34, K35, K36 and R14 await their upstream milestones. Recheck the queue before each task. Keep pending work open until live evidence and shared acceptance exist.
4. Update `status.json`, `development-log.md` and handoffs with redacted observations. Commit only reviewed Windows-owned files locally. The Mac owns consolidated tracking.

## Offline package checkpoint

Keep the [tested development snapshot](handoffs/portable.md) under `%LOCALAPPDATA%\Kestrel\development\handoffs\windows-portable`. Its detached SHA-256 and source revision `c92b54f` are separate from newer development commits. Use [the receiver](../../docs/windows/portable.md) before trusting a transferred file. Current matching files and images need no import, new downloads or rebuild. The 4B snapshot and image are verified. No inference launch. Restore K19 only from the original machine-local record. Preserve the 536.96 rollback media.
