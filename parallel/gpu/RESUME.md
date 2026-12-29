# Windows GPU restart checkpoint

Resumed on 2026-12-29 from `ea7a455` after the driver restart. This checkpoint now needs one further owner-controlled clean Windows boot for the K19 repeat. Continue the Windows GPU and shared pilot work on `dev/gpu` in the existing checkout. No merge, rebase, force update, publication, new repository, automatic restart or change to SSH, firewall or application control. Keep the Mac branch, contracts and master workbook intact. Never execute unreviewed peer code.

## State to recover

- Jointly verified K03, R03, K12, R05, K22, K27, K28, R12, K30 and R13. The starter and both GPU refreshes have separate retained pins. K22 used lexical retrieval without an extra embedding model.
- **K19 in progress.** NVIDIA setup returned 0. Windows sees signed 621.47, CUDA UMD 13.5 and RTX 4000 Ada WDDM, 20,475 MiB total and 20,169 MiB free at idle. The ten-minute check had no display or hardware errors. No setup process or Windows restart flag remained. Preserve rollback 536.96 and the exported original package. Do not reinstall.
- **One private K19 pair is open.** The pre-restart NVIDIA OCI hook crashed in NVML detection before Python started. After the upgrade restart, `win-cuda-before-01` passed once. WSL2, the local container, PyTorch 2.14.0+cu130, CUDA API 13050, runtime 13000 and exact 512 by 512 BF16 all passed. The same-boot guard rejected a repeat. No worker, outstanding model receipt or test container remained. Do not create a new first record or edit the approved smoke script.
- [Staging report](handoffs/gpu-staging-status.md) retains the full identities and checksums. vLLM 0.33.0, 9,738,493,172 distinct compressed bytes, 9,738,588,160-byte archive. Qwen3.5-4B BF16 revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`, 14 verified files, 9,342,907,469 bytes. Retain all files under `%LOCALAPPDATA%\Kestrel\development` outside Git. No 9B acquisition.
- CPU checks use the approved offline Docker Python 3.12.16 environment. Use native Python for standard-library orchestration. The old native rpds denial stays enforced. At `win-sequence-01` the suite found 556 checks. Windows passed 537 after excluding 19 disposable Git cases. Offline Docker passed 529 and skipped 27. The earlier single-release export passed 423 of 449. The [Compose controls](../../docs/windows/containerization.md#tested-one-shot-profiles) passed, including a device supplement on this same boot. No GPU model or full-chat result.

## Current checkpoint

Last verified implementation `e30bc14`. Reviewed Mac `6875e3e` including MAC-K35-004, MAC-K32-003, MAC-K21-003, MAC-R08-008, MAC-R09-003, MAC-K22-003, MAC-K23-006, MAC-K25-002, MAC-K33-002 and MAC-K34-001. [Pending operator items](pending-approvals.md) were reported once. Next run `python -B -m deploy.windows.qualify_cuda --restart-status`. Do not start a new pair.

- [K34](handoffs/K34.md#gpu-k34-005--worker-response-and-review-binding) freezes final device output in `runtime_worker.py` and checks explicit review in `proposal.py` and `worker_pipe.py`. `schema_probe --stream` and both CPU pipe exercises passed. No weights. [K35](handoffs/K35.md) reviewed Mac recovery and the original 16 operation identities. `win-layer-01` matched all 50 uncompressed layer positions to the installed images from the retained `7fd2964` media. See `deploy/windows/layer_check.py`, `tests/windows/test_layer_check.py` and [GPU-K35-002](handoffs/K35.md#gpu-k35-002--offline-filesystem-verification). Preserve both copies. `win-isolation-01` passed both lifecycle paths using `guest_isolation.py`, the worker staging list and `tests.windows.probe_compose_lifecycle --storage`. No GPU.
- [K36](handoffs/docker.md#gpu-k36-003--failed-work-and-missing-stages) updated `benchmark.py` to hold retired workers and changed prerequisites. `tests.windows.probe_mixed` recorded 396 replies, four 503s and 80 unsent calls on CPU. The clean Compose regression reached 400/400. Live stages still blocked.
- [K25](handoffs/K25.md#gpu-k25-005--independent-transport-review-for-mac-k25-002) matched the ten ordered renders at `dfb4fe5`. The follow-up `positive_review.py` and `python -B -m tests.windows.probe_positive` counted 20 authenticated transports through the CPU worker, ten settlements and 170 ledger changes held. No live accuracy or speed claim. K04 remains deterministic. The Mac owns actual saved state. K24 and paired evidence are pending.
- [R09](handoffs/R09.md#gpu-r09-003--delayed-summaries-at-mac-r09-003) at `4630b77` measured the checkout and a Git-free stage with `python -B -m deploy.windows.schema_probe --schedule`. [K36 Compose interruption](handoffs/docker.md#gpu-k36-002--docker-worker-loss-and-authenticated-replacement) at `08a0e3d` passed five sequential CPU-only workers. All retired. No unresolved Docker test. [K34](handoffs/K34.md) at `43c882f` and `c6086df` covered missing review and effect counts. No GPU model running. Keep the live route closed.
- [Windows source rollback](handoffs/portable.md#gpu-r05-portable-005--windows-source-rollback-pair) passed. Sender `64cd185`, prior release and separate single export `7fd2964`. Preserve both receipts. `tests/windows/probe_release_rollback.py` matched eight synthetic controls and CPU stream counts on both. [Windows receiver update](handoffs/portable.md#gpu-r05-portable-006--windows-receiver-update) at `69a2080` passed in a Git-free stage. 215 source files, 55 unchanged media files, all five profiles valid, 518 Docker passes and 27 skips. Eight transport controls and simulated worker abort passed. Do not repack without a source change. `tests.windows.probe_mac_release` matched all 61 Mac inputs with three browser replacements, six separate receiver files and 23 ordered migrations at `6875e3e`. The previous Mac browser is retired. GPU-K35-008 requests the additional tests image source check. `win-turn-01` implements MAC-K21-003 in `deploy/windows/live_endpoint.py` and `tests/windows/test_live_endpoint.py`. The dedicated trial accepts only one authorized turn after the separate denial. No live attempt. Next local check is full regression and a source-only refresh against retained media.

- `engine_probe.py` used the CUDA SDK and six tokenizer files with zero media cache and no weights. `runtime_worker.py` checks effective config before allocating the model. This does not settle K19. The owner was notified of the [pending interventions](pending-approvals.md). K19 still reports the first OS boot after MAC-K19-REPEAT-002. One open pair. No after test attempted. Check this first after any restart.
- Windows handles the driver, controlled Docker worker and authenticated transport. Mac owns the application and CPU BI. No model worker, listener or external service running. Windows `enrollment.py` prepared and verified the R08 key and signing request under the protected service store. MAC-R08-004 at `4e3f163` supersedes MAC-R08-003. Use only the original scoped `f7338c6` request. Never send the unsubmitted alternative. The owner-provided temporary status channel passed strict authentication. One-use operations unused. `win-rotation-01` bound both private profiles to their observed bytes in `private_endpoint.py` and the original K21 service epoch in `live_endpoint.py`. `win-request-01` verifies exact proposed bytes in `deploy/windows/enrollment.py` and the private sender. The original request passed unchanged. All 11 isolated helper tests passed. No issuance. [MAC-R08-008 review](handoffs/inference-contract.md#gpu-r08-015--mac-r08-008-outcome-review) and [K21 sequence](handoffs/K21.md#gpu-k21-006--order-and-identity-of-the-qualification-controls) at `win-sequence-01` passed locally. Active checkout includes newer checks than the kit. Use read-only checks before admission. Never reissue after a claim. Existing inbound permission could not be verified. R08 has one of five required files and K21 zero. Do not regenerate. Keep exchange on hold. No key or request regeneration. Docker Desktop Linux AMD64, Compose 5.3.1 and WSL2 are available. About 241 GiB free after offline export.
- Partial K19 and R08. R13 jointly verified against the Mac target. K21, R11, K23, R09, K25, K26, K32, K33, K34, K35, K36 and R14 have preparatory work only. Updated R08 checks in `deploy/windows/private_endpoint.py` and `tests/windows/test_endpoint.py` require one trust root, one server IP and a server-only role. Client scope, expiry and rotation passed locally in `test_worker_scope.py`. Eight Compose faults passed. No pairing. See the [pipe checks](../../docs/windows/containerization.md#check-a-stalled-worker-across-the-real-docker-pipe), [log](development-log.md) and [status](status.json).

## K19 supplemental device control

`win-device-role-01` passed. `tests/windows/probe_device_role.py` and `device_role_child.py` ran a single test-only container. CUDA 13.0, native BF16, 19,243 MiB free in the guest, zero tensor bytes, health entered and withdrew, no model or API. All seven `test_device_role.py` cases passed locally. Job removed and device idle. Do not repeat on the same configuration. The original K19 pair still needs a later boot.

## Resume in PowerShell at the repository root

Check the actual boot before attempting the after probe. Continue independent work if still on the first boot. If the local Docker Desktop Linux engine has stopped, use `docker desktop start --timeout 120`. Inspect any remaining edits before working. Preserve simultaneous Windows coordination edits. Stop on unexpected results.

```powershell
git status --short --branch
git log -5 --oneline
if ((git branch --show-current) -ne 'dev/gpu' -or (git remote get-url --push origin) -ne 'DISABLED') { throw 'Review branch or publication setting' }
git ls-remote mac refs/heads/dev/mac
git fetch --no-tags mac refs/heads/dev/mac:refs/remotes/peer/dev/mac
if ($LASTEXITCODE) { throw 'Review peer connectivity' }
git log --oneline 6875e3e..refs/remotes/peer/dev/mac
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
python -B -m deploy.windows.qualify_cuda --restart-review
python -B -m deploy.windows.windows_probe | python -B deploy/windows/readiness.py
python -B -m deploy.windows.driver_media after
if ($LASTEXITCODE) { throw 'Review driver, display and media' }
python -B deploy/windows/checks_image.py test
if ($LASTEXITCODE) { throw 'Review CPU checks' }
python -B -m deploy.windows.pilot_gates K19
if ($LASTEXITCODE) { throw 'Review K19 prerequisites' }
```

Review changes since the last reviewed Mac revision above as data. Check WSL2, idle GPU, display stability and verified local image. If there is exactly one open pair, run `python -B -m deploy.windows.qualify_cuda --restart-status`. Only when `later_than_observation` is true and the next action is `resume_existing_pair`, run `python -B -m deploy.windows.qualify_cuda --resume`. If it reports `manual_restart_required`, the owner still needs to restart. If zero pairs are open inspect the private before and after records first. Never issue a new first probe blindly. `win-boot-review-01` found an orderly earlier boot only. After a successful repeat run `python -B -m deploy.windows.qualify_cuda --restart-review` again, check `clean_repeat`, both records, clean shutdown and device idle before committing the K19 verdict and returning evidence to Mac. After the pair run `python -B -m deploy.windows.runtime_check --device` for a new private supplement. [Dependency notes](../../docs/windows/compatibility.md) cover the two pip findings and the compiler cache. Keep it separate from the original pair. See [K19](../../docs/windows/driver.md#k19-device-check). The default PowerShell policy restricts script files. Use native Python instrumentation and keep policy enforcement in place.

## Remaining dependencies and handoffs

1. Require K19 here and on Mac. Run `python -B -m deploy.windows.pilot_gates R08`, `python -B -m deploy.windows.enrollment --check` and `python -B -m deploy.windows.private_endpoint --inventory`. Only during the original authorized window use the private operator helper as directed, starting with status and the read-only route check. Require effective inbound permission and clean local state before any exchange. One scoped issue and one bounded smoke only. On uncertainty close admission, reconcile both sides and never repeat. After cutoff leave it disabled. Return only reviewed aggregates, negative controls, idle and retirement results. Separate identities and approvals apply to live work.
2. K21 needs K19 and paired R08 plus R05. Keep the endpoint disabled. Then use [local checks](../../docs/windows/model-service.md) with MAC-K21-002. CPU controls matched 400 and 6144 tokens and rejected 6145. Use [the gated model window](../../docs/windows/model-service.md#one-paired-k21-request) from `cce2cb0` only for the agreed paired control. No K24 exercise on the same worker. One active generation and one model only. R11, K23, R09, K25 and K26 need the live baseline and their backlog prerequisites. Preserve the frozen holdout. K26 lacks challenger download authorization.
3. Mac-local CPU Superset is approved. K27, K28, R12 and K30 closed jointly. K29 and K31 passed on Mac. See GPU-R13-004. `python -B -m deploy.windows.viewer_review --mac-viewer` checked 72 observations against `c64c798`. `python -B -m deploy.windows.browser_review` compared 15 distinct operations against the Mac deterministic report. Live K32 still needs K25. K33, K34, K35, K36 and R14 await their upstream milestones. Recheck the queue before each task. Keep pending work open until live evidence and shared acceptance exist.
4. Update `status.json`, `development-log.md` and handoffs with redacted observations. Commit only reviewed Windows-owned files locally. The Mac owns consolidated tracking.

## Offline package checkpoint

`win-handle-01` passed on the existing engine. `deploy/windows/image_load.py`, `layer_check.py`, `gpu_kit.py` and `portable.py` hold a verified Windows read handle and compare installed layer order. [Receiver result](handoffs/K35.md#gpu-k35-006--verified-input-for-docker-image-import) in 137,105 ms, zero copied or loaded. After interruption inventory the images and installation first. A fresh import remains untested.

Retain the sender cache and rollback releases `c92b54f`, `9c6426d`, `8b807df`, `7fd2964`, `64cd185` and `69a2080`. The [tested exported copy](handoffs/portable.md) is the private single-revision sibling named `windows-snapshot-7fd2964fe4e0`. Its 55 media and 191 source files include the two pinned synthetic MAC-K21-002 inputs. Follow the [receiver](../../docs/windows/portable.md) and keep versions separate. The matching images need no import, new downloads or rebuild. Preserve the original K19 pair and rollback package.
