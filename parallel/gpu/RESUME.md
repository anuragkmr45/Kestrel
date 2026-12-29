# Windows GPU restart checkpoint

Resumed on 2026-12-29 from `ea7a455` after the driver restart. This checkpoint now needs one further owner-controlled clean Windows boot for the K19 repeat. Continue the Windows GPU and shared pilot work on `dev/gpu` in the existing checkout. No merge, rebase, force update, publication, new repository, automatic restart or change to SSH, firewall or application control. Keep the Mac branch, contracts and master workbook intact. Never execute unreviewed peer code.

## State to recover

- Jointly verified K03, R03, K12, R05, K22, K27, K28, R12, K30 and R13. The starter and both GPU refreshes have separate retained pins. K22 used lexical retrieval without an extra embedding model.
- **K19 in progress.** NVIDIA setup returned 0. Windows sees signed 621.47, CUDA UMD 13.5 and RTX 4000 Ada WDDM, 20,475 MiB total and 20,169 MiB free at idle. The ten-minute check had no display or hardware errors. No setup process or Windows restart flag remained. Preserve rollback 536.96 and the exported original package. Do not reinstall.
- **One private K19 pair is open.** The pre-restart NVIDIA OCI hook crashed in NVML detection before Python started. After the upgrade restart, `win-cuda-before-01` passed once. WSL2, the local container, PyTorch 2.14.0+cu130, CUDA API 13050, runtime 13000 and exact 512 by 512 BF16 all passed. The same-boot guard rejected a repeat. No worker, outstanding model receipt or test container remained. Do not create a new first record or edit the approved smoke script.
- [Staging report](handoffs/gpu-staging-status.md) retains the full identities and checksums. vLLM 0.33.0, 9,738,493,172 distinct compressed bytes, 9,738,588,160-byte archive. Qwen3.5-4B BF16 revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`, 14 verified files, 9,342,907,469 bytes. Retain all files under `%LOCALAPPDATA%\Kestrel\development` outside Git. No 9B acquisition.
- CPU checks use the approved offline Docker Python 3.12.16 environment. Use native Python for standard-library orchestration. The old native rpds denial stays enforced. At `4630b77` the suite found 484 checks. Host passed 465 after excluding 19 disposable Git cases. Offline Docker passed 458 and skipped 26. The earlier single-release export passed 423 of 449. The [Compose controls](../../docs/windows/containerization.md#tested-one-shot-profiles) passed, including a device supplement on this same boot. No GPU model or full-chat result.

## Current checkpoint

Last verified implementation `4630b77`. [K25](handoffs/K25.md#gpu-k25-004--positive-membership-at-mac-k25-002) preflight in `positive_cases.py` matched ten ordered renders via `python -B -m deploy.windows.schema_probe --positive`. [R09](handoffs/R09.md#gpu-r09-003--delayed-summaries-at-mac-r09-003) checked `deploy/windows/history_budget.py` and `schema_probe.py --schedule` in the checkout and a Git-free stage. Sixty-six focused tests passed per platform. No live history replay. [K36 Compose interruption](handoffs/docker.md#gpu-k36-002--docker-worker-loss-and-authenticated-replacement) passed on five sequential CPU-only workers. All retired. Keep the live worker closed. No retry or unresolved Docker test. The native driver and original open K19 pair are unchanged.

Last verified export `7fd2964`, receipt record `eb1df00`. The new startup environment check in `compose.py` passed two isolated CPU container lifecycles after that export. [win-portable-04](handoffs/portable.md) exported a single revision and passed disconnected checks. Includes transport `657cee8` and K33 observation `7214f05`. Sampler `d96eff4` excludes readings across transitions. SDK `c3b8621` covers real detokenization of synthetic events. Endpoints `1c09cb1` enforce earliest trust expiry. Ten disposable provisioning cases passed. Mac reviewed through `c8b8634`, including MAC-R08-007, MAC-R09-003, MAC-K22-003, MAC-K23-006, MAC-K25-002, MAC-K33-002 and MAC-K34-001. Windows `21581a3` protects the created environment. Review handoffs committed at `f9dbc63`. The isolated pipe test at `f4d98a4` for `win-sdk-pipe-01` passed cancellation, deadline and Git-free checks with simulated SDK events. `fc7f3ad` passed 441 native tests and 434 Docker tests. Seven K34 boundary checks passed with faulty adapters, including six failed reviews held without a retry. K25 review `2717842` rejected 121 mutations of the K18 evidence under `tests.windows.probe_evaluation`. Serial replay `064ee2d` now measures failed work and requires reconciliation for lost replies. [K34 synthetic control](handoffs/K34.md) `43c882f` passed in Docker and in a separate Git-free stage with six dispatched calls, one hold and five visible replies. Windows reconciled the three Mac K34 effect-count snapshots. All current K04 cases are deterministic controls. K25 validation has one distinct family with ten dependent positions. No live worker. No paired run, credential issuance or active service. K24 and live evidence remain outstanding.

- `engine_probe.py` used the CUDA SDK and six tokenizer files with zero media cache and no weights. `runtime_worker.py` checks effective config before allocating the model. This does not settle K19. The owner was notified of the [pending interventions](pending-approvals.md). K19 still reports the first OS boot after MAC-K19-REPEAT-002. One open pair. No after test attempted. Check this first after any restart.
- Windows handles the driver, controlled Docker worker and authenticated transport. Mac owns the application and CPU BI. No model worker, listener or external service running. Windows `enrollment.py` prepared and verified the R08 key and signing request under the protected service store. MAC-R08-004 at `4e3f163` supersedes MAC-R08-003. Use only the original scoped `f7338c6` request. Never send the unsubmitted alternative. The owner-provided temporary status channel passed strict authentication. One-use operations unused. The private helper passed ten isolated tests including failure cleanup and retaining an unknown replacement. Use read-only checks before admission. Never reissue after a claim. Existing inbound permission could not be verified. R08 has one of five required files and K21 zero. Do not regenerate. Keep exchange on hold. No key or request regeneration. Docker Desktop Linux AMD64, Compose 5.3.1 and WSL2 are available. About 241 GiB free after offline export.
- Partial K19 and R08. R13 jointly verified against the Mac target. K21, R11, K23, R09, K25, K26, K32, K33, K34, K35, K36 and R14 have preparatory work only. Updated R08 checks in `deploy/windows/private_endpoint.py` and `tests/windows/test_endpoint.py` require one trust root, one server IP and a server-only role. Client scope, expiry and rotation passed locally in `test_worker_scope.py`. Eight Compose faults passed. No pairing. See the [pipe checks](../../docs/windows/containerization.md#check-a-stalled-worker-across-the-real-docker-pipe), [log](development-log.md) and [status](status.json).

## Resume in PowerShell at the repository root

Check the actual boot before attempting the after probe. Continue independent work if still on the first boot. If the local Docker Desktop Linux engine has stopped, use `docker desktop start --timeout 120`. Inspect any remaining edits before working. Preserve simultaneous Windows coordination edits. Stop on unexpected results.

```powershell
git status --short --branch
git log -5 --oneline
if ((git branch --show-current) -ne 'dev/gpu' -or (git remote get-url --push origin) -ne 'DISABLED') { throw 'Review branch or publication setting' }
git ls-remote mac refs/heads/dev/mac
git fetch --no-tags mac refs/heads/dev/mac:refs/remotes/peer/dev/mac
if ($LASTEXITCODE) { throw 'Review peer connectivity' }
git log --oneline c8b8634..refs/remotes/peer/dev/mac
git show refs/remotes/peer/dev/mac:parallel/mac/status.json
python -B checks/queue.py gpu --peer refs/remotes/peer/dev/mac
nvidia-smi
wsl --status
wsl -l -v
docker version
docker info --format '{{.OSType}} {{.Architecture}}'
python -B -m deploy.windows.resident status
python -B -m deploy.windows.qualify_cuda --pending
python -B -m deploy.windows.qualify_cuda --restart-status
python -B -m deploy.windows.windows_probe | python -B deploy/windows/readiness.py
python -B -m deploy.windows.driver_media after
if ($LASTEXITCODE) { throw 'Review driver, display and media' }
python -B deploy/windows/checks_image.py test
if ($LASTEXITCODE) { throw 'Review CPU checks' }
python -B -m deploy.windows.pilot_gates K19
if ($LASTEXITCODE) { throw 'Review K19 prerequisites' }
```

Review changes since the last reviewed Mac revision above as data. Check WSL2, idle GPU, display stability and verified local image. If there is exactly one open pair, run `python -B -m deploy.windows.qualify_cuda --restart-status`. Only when `later_than_observation` is true and the next action is `resume_existing_pair`, run `python -B -m deploy.windows.qualify_cuda --resume`. If it reports `manual_restart_required`, the owner still needs to restart. If zero pairs are open inspect the private before and after records first. Never issue a new first probe blindly. After a successful repeat verify both records, clean shutdown and device idle before committing the K19 verdict and returning evidence to Mac. After the pair run `python -B -m deploy.windows.runtime_check --device` for a new private supplement. [Dependency notes](../../docs/windows/compatibility.md) cover the two pip findings and the compiler cache. Keep it separate from the original pair. See [K19](../../docs/windows/driver.md#k19-device-check). The default PowerShell policy restricts script files. Use native Python instrumentation and keep policy enforcement in place.

## Remaining dependencies and handoffs

1. Require K19 here and on Mac. Run `python -B -m deploy.windows.pilot_gates R08`, `python -B -m deploy.windows.enrollment --check` and `python -B -m deploy.windows.private_endpoint --inventory`. Only during the original authorized window use the private operator helper as directed, starting with status and the read-only route check. Require effective inbound permission and clean local state before any exchange. One scoped issue and one bounded smoke only. On uncertainty close admission, reconcile both sides and never repeat. After cutoff leave it disabled. Return only reviewed aggregates, negative controls, idle and retirement results. Separate identities and approvals apply to live work.
2. K21 needs K19 and paired R08 plus R05. Keep the endpoint disabled. Then use [local checks](../../docs/windows/model-service.md) with MAC-K21-002. CPU controls matched 400 and 6144 tokens and rejected 6145. Use [the gated model window](../../docs/windows/model-service.md#one-paired-k21-request) from `cce2cb0` only for the agreed paired control. No K24 exercise on the same worker. One active generation and one model only. R11, K23, R09, K25 and K26 need the live baseline and their backlog prerequisites. Preserve the frozen holdout. K26 lacks challenger download authorization.
3. Mac-local CPU Superset is approved. K27, K28, R12 and K30 closed jointly. K29 and K31 passed on Mac. See GPU-R13-004. `python -B -m deploy.windows.viewer_review --mac-viewer` checked 72 observations against `c64c798`. `python -B -m deploy.windows.browser_review` compared 15 distinct operations against the Mac deterministic report. Live K32 still needs K25. K33, K34, K35, K36 and R14 await their upstream milestones. Recheck the queue before each task. Keep pending work open until live evidence and shared acceptance exist.
4. Update `status.json`, `development-log.md` and handoffs with redacted observations. Commit only reviewed Windows-owned files locally. The Mac owns consolidated tracking.

## Offline package checkpoint

Retain the sender cache and rollback releases `c92b54f`, `9c6426d`, `8b807df` and `7fd2964`. The [tested exported copy](handoffs/portable.md) is the private single-revision sibling named `windows-snapshot-7fd2964fe4e0`. Its 55 media and 191 source files include the two pinned synthetic MAC-K21-002 inputs. Follow the [receiver](../../docs/windows/portable.md) and keep versions separate. The matching images need no import, new downloads or rebuild. Preserve the original K19 pair and rollback package.
