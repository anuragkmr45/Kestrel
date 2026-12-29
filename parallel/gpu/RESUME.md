# Windows GPU restart checkpoint

Paused on 2026-12-29 at the owner's request for a manual Windows restart. Continue the Windows GPU and shared pilot work on `dev/gpu` in the existing checkout. No merge, rebase, force update, publication, new repository, automatic restart or change to SSH, firewall or application control. Keep the Mac branch, contracts and master workbook intact. Never execute unreviewed peer code.

## State to recover

- Jointly verified K03, R03, K12, R05 and K22. The starter and both GPU refreshes have separate retained pins. K22 used lexical retrieval without an extra embedding model.
- **K19 in progress.** NVIDIA setup returned 0. Windows sees signed 621.47, CUDA UMD 13.5 and RTX 4000 Ada WDDM, 20,475 MiB total and 20,169 MiB free at idle. The ten-minute check had no display or hardware errors. No setup process or Windows restart flag remained. Preserve rollback 536.96 and the exported original package. Do not reinstall.
- The first 621.47 inventory missed fractional temperatures and the UMD label. Fixed and verified against the live host. Host and media checks passed. The isolated CUDA container command ended in `CalledProcessError`. Cause unresolved. Zero successful pre-restart records, zero open pairs, no remaining probe container or resident model. **This restart cannot count as a successful before/after pair.** A fresh first probe and later owner-managed restart are necessary.
- [Staging report](handoffs/gpu-staging-status.md) retains the full identities and checksums. vLLM 0.33.0, 9,738,493,172 distinct compressed bytes, 9,738,588,160-byte archive. Qwen3.5-4B BF16 revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`, 14 verified files, 9,342,907,469 bytes. Retain all files under `%LOCALAPPDATA%\Kestrel\development` outside Git. No 9B acquisition.
- CPU checks use the approved offline Docker Python 3.12.16 environment. Use native Python for standard-library orchestration. The old native rpds denial stays enforced. Last isolated run passed verification, capacity and 212 tests with 21 host-specific skips. 33 targeted native tests passed. Windows mock TLS, lifecycle, limits and supervision are implemented through `a690f5f`. [4000 CPU calls](../../docs/windows/benchmarks.md) passed. No GPU model or full-chat result.

## Resume in PowerShell at the repository root

Wait for the owner to confirm the restart and Docker Desktop's Linux engine to be ready. Inspect any remaining edits before working. Preserve simultaneous Windows coordination edits. Stop on unexpected results.

```powershell
git status --short --branch
git log -5 --oneline
if ((git branch --show-current) -ne 'dev/gpu' -or (git remote get-url --push origin) -ne 'DISABLED') { throw 'Review branch or publication setting' }
git ls-remote mac refs/heads/dev/mac
git fetch mac refs/heads/dev/mac:refs/remotes/peer/dev/mac
if ($LASTEXITCODE) { throw 'Review peer connectivity' }
git log --oneline a03cdfb..refs/remotes/peer/dev/mac
git show refs/remotes/peer/dev/mac:parallel/mac/status.json
python -B checks/queue.py gpu --peer refs/remotes/peer/dev/mac
nvidia-smi
wsl --status
wsl -l -v
docker version
docker info --format '{{.OSType}} {{.Architecture}}'
python -B -m deploy.windows.resident status
python -B -m deploy.windows.qualify_cuda --pending
& .\deploy\windows\Get-KestrelHost.ps1 | python -B deploy/windows/readiness.py
python -B -m deploy.windows.driver_media after
if ($LASTEXITCODE) { throw 'Review driver, display and media' }
python -B deploy/windows/checks_image.py test
if ($LASTEXITCODE) { throw 'Review CPU checks' }
python -B -m deploy.windows.pilot_gates K19
if ($LASTEXITCODE) { throw 'Review K19 prerequisites' }
```

Review changes since Mac `a03cdfb` as data, including [K24](handoffs/K24.md). Check WSL2, idle GPU, display stability and the verified local image. With no open pair, run `python -B -m deploy.windows.qualify_cuda`. On failure preserve private diagnostics and identify whether Docker GPU attachment, guest device visibility, permissions or the BF16 check failed. Do not loosen isolation. On success confirm exactly one pending pair, checkpoint and ask for a separate manual restart. After that boot use `python -B -m deploy.windows.qualify_cuda --resume`. See [K19](../../docs/windows/driver.md#k19-device-check). Never rerun installation or clean downloaded media.

## Remaining dependencies and handoffs

1. K19 precedes R08. Verify MAC-R08-001 with a provisioned private identity and route. Return denial, rotation, interruption, timeout, idle and trace counts. MAC-K24-003 needs an independently authenticated operator channel and review of the retirement receipt. Never transmit credentials or raw evidence through Git.
2. K21 needs K19 and paired R08 plus R05. Keep the endpoint disabled. Then use [local checks](../../docs/windows/model-service.md) with MAC-K21-002. CPU controls matched 400 and 6144 tokens and rejected 6145. One active generation and one model only. R11, K23, R09, K25 and K26 need the live baseline and their backlog prerequisites. Preserve the frozen holdout. K26 lacks challenger download authorization.
3. K27 is held for placement, approved BI media, grant review and private two-viewer tests. K28, R12, K30, R13 and K32 depend on BI and Mac integration. K33, K34, K35, K36 and R14 await their upstream milestones. Recheck the queue before each task. Keep pending work open until live evidence and shared acceptance exist.
4. Update `status.json`, `development-log.md` and handoffs with redacted observations. Commit only reviewed Windows-owned files locally. The Mac owns consolidated tracking.
