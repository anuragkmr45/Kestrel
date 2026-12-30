# Windows GPU checkpoint

Continue the Kestrel synthetic pilot on `dev/gpu`. Windows owns local GPU qualification, serving and monitoring. Mac owns the application, database, ARM64 dashboards, shared contracts, tracker and publication. Preserve the checkout, private evidence, SSH, firewall, policy and rollback media. No automatic restart, push, merge, rebase or new repository. [Interventions](pending-approvals.md) already reported to the owner.

## Current state

- Last local model implementation `09f5b92`. Supervised K24 test implementation `3254820`. Use `git log -1 --oneline -- parallel/gpu/RESUME.md` for the latest checkpoint. K21 retired. Host idle after R09.
- Jointly verified K03, R03, K12, R05, K22, K27, K28, R12, K30 and R13. Mac CPU BI approved for synthetic development. Keep the lexical baseline, frozen cases and the 400, 350, 180 and independent 270 checks.
- **K19 verified.** The owner completed an orderly restart. `win-cuda-before-01` and `win-cuda-after-01` are one completed pair. Both BF16 controls passed on the unchanged pinned runtime. `--restart-review` confirmed a clean repeat with no unexpected events. Zero open pairs. Preserve both records, `cuda_smoke.py`, 621.47 and rollback media. Never start another pair or repeat this check on this evidence.
- `ae13f87` added `qualify_cuda --restart-review`. `9ec3180` verified the GPU Compose limits and healthy to withdrawn transition without weights. See [K19](handoffs/K19.md). Neither this nor the two earlier runtime supplements is the after result. `5afc5f1` verified native BF16 paged attention in `attention_probe.py` and `runtime_check.py`. `7838247` passed after separating 96 measured tuning cycles from the warm recurrence. The first flat memory check held. 80 focused runtime cases per environment passed. Do not repeat on this unchanged device. Leave the device idle for the actual repeat.
- **R08 verified on Windows against both receipts.** GPU-R08-025 and MAC-R08-017 matched. Both sides retired credentials and temporary access. Do not reuse, extend or call the closed channel. GPU-R08-026 records the joint review. Check the committed Mac status before K21.
- **K21 verified.** GPU-K21-021 reconciles `e0e64ce` and Mac `44c7d33`. Two valid cold starts, one authenticated Mac generation, 400 to 64 tokens, 6,144 plus 2,048 boundary, 17,031 MiB peak. Mac PG17 preserved the exclusion and computed 350 then 180. Keep all prior receipts. Both grants closed, permission removed, no active worker or service. Never repeat this operation.
- R11 jointly verified on GPU `6a91573` and Mac `cfbbcc4`. K23 jointly verified at `a6712b3` with Mac `bb754d9`. R09 jointly verified at `51fda73` and Mac `5ec38ff`. K25, K26, K32, K33, K34, K35, K36 and R14 pending. No 9B authorization or holdout tuning. GPU-K24-009 and GPU-K25-010 have separate conditional owner approval. Both require fresh authority, their own temporary UAC permission and retirement. Neither is active.

## Independent metadata and CUDA checks

On `ee50e28` plus `deploy/windows/cache_profile.py`, `engine_probe.py` and `tests/windows/test_cache_profile.py`, `win-cache-plan-01` passed. Both backend preferences are required. The SDK accepted 330 MiB hypothetical cache and rejected one byte less. The prior input control still passed at 6,144 tokens plus 2,048 reserved. No weights, engine, live capacity or active service. No reason to repeat on unchanged hardware. Keep the earlier kit separate from the new diagnostic.

`win-mask-01` initially found a second stop at the terminal position. `grammar_probe.py` and `engine_probe.py` passed all 66 steps with the `runtime_worker.py` padding exclusion. `token_budget.py` checks distinct stops. SDK simulation `win-terminal-01` rejected terminal padding. The old rollback report is frozen separately. 68 focused tests per platform passed. `win-mask-02` supersedes the older V1 control for this profile. The typed request round trip, V2 device filter and 466 stored tokens passed. `test_grammar_probe.py` and `test_engine_probe.py` are included in 66 focused passes per platform. No need to rerun on unchanged input.

## CPU receipt review

K25 and K36 are gated. Continue the isolated Windows transport checks without weights. A ten-position local control previously accepted a fixture arriving before health ended. The changes in `gateway.py`, `observations.py`, `positive_review.py`, `private_endpoint.py` and their Windows tests track the last concurrent arrival in memory. `win-positive-pipe-02` passed the ten-position Compose synthetic family with 170 changed records held and the CPU worker retired. The new `win-wave-01` concurrent CPU control passed 36 model positions, 72 transports, 147 changes held and one worker retired. Only the 20-user stage had a fresh host reading. `win-series-01` measured a separate 800-position CPU series with 16 whole CPU intervals. `metrics.py`, `benchmark.py` and `probe_chat_stage.py` now require a full counter delta for complete stage sampling. `win-series-02` repeated only after adding timing guards and weighted CPU. 800/800 simulated analyses and 15 measured intervals. New tests in `test_startup_watch.py` and `test_benchmark.py` hold invalid counters and out-of-wave calls. 95 focused passes per platform. Do not rerun the sustained series on unchanged inputs. No warm worker remains. Mac corrected the counterexample in GPU-R15-001. Require intact serving pairs, with Q7 still open. Do not use this control as real GPU or two-host acceptance.

## Next executable action

Preserve `win-live-period-02` and `win-live-delay-01`. Joint R09 accepted. GPU-K24-012 checked the isolated operator, fresh local signing request and private route preview. Review the latest Mac handoff and operator markers first. Use `python -B -m deploy.windows.pilot_gates K24`, then `python -B -m deploy.windows.enrollment --model --trial K24 --check` only if no issue was claimed. Never recreate the request. Use the protected local supervisor to confirm the effective temporary permission and request explicit activation. On a claim, check closure and retirement before any other action. Never retry on uncertainty. K24 is Mac-owned. Keep K25 inactive until joint K24.

## Resume in PowerShell at the repository root

```powershell
git status --short --branch
git log -5 --oneline
if ((git branch --show-current) -ne 'dev/gpu' -or (git remote get-url --push origin) -ne 'DISABLED') { throw 'Review Git settings' }
git fetch --no-tags mac refs/heads/dev/mac:refs/remotes/peer/dev/mac
if ($LASTEXITCODE) { throw 'Keep the last verified peer snapshot and work offline' }
git log --oneline 0f416df..refs/remotes/peer/dev/mac
git show refs/remotes/peer/dev/mac:parallel/mac/status.json
python -B checks/queue.py gpu --peer refs/remotes/peer/dev/mac
nvidia-smi
wsl --status
wsl -l -v
docker version
docker info --format '{{.OSType}} {{.Architecture}} {{.ContainersRunning}}'
python -B -m deploy.windows.resident status
python -B -m deploy.windows.qualify_cuda --pending
python -B -m deploy.windows.qualify_cuda --restart-review
python -B -m deploy.windows.pilot_gates K24
```

1. Inspect new peer commits as data. If necessary start the existing Docker Desktop with `docker desktop start --timeout 120`. Driver signatures and the offline Python 3.12 regression passed after the restart. No installation or downloads required.
2. Preserve the [closed CUDA pair](handoffs/K19.md). K19 used the one permitted repeat. Do not rerun `--resume`. If hardware, boot or runtime later changes, review stability and runtime evidence before new work.
3. Keep the synthetic R08 route closed. The gated loopback fault run and all 105 focused Windows tests passed. Preserve both records. Provision separate identities for any later cross-host model exercise only through an approved channel.
4. Keep both previously authorized private routes disabled. Reuse the successful [K21](../../docs/windows/model-service.md) evidence. Use the joint R11 evidence. Keep each later test within the current verified gates. Keep one resident worker and one active generation.

## Runtime and recovery

- On 2026-12-30 Docker Desktop Linux AMD64 recovered. No model, service listener or pending worker receipt. 20.34 GiB free RAM and 240.72 GiB disk free during isolated testing. Compose 5.3.1. Native Python 3.14 orchestrates. Keep Application Control in place and use the verified offline Python 3.12.16 image for rpds.
- The offline `python -B deploy/windows/checks_image.py test` passed the verifier, capacity, queue and 679 tests with 28 skipped after the interruption lifecycle changes. See GPU-K24-011. No live interruption attempted. `win-portable-08` remains CPU only on historical `1cb3003`.
- [Staging](handoffs/gpu-staging-status.md) retains vLLM 0.33.0 AMD64 (9,738,588,160 bytes) and Qwen3.5-4B BF16 revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` (14 files, 9,342,907,469 bytes). Do not reacquire. [Sender release](handoffs/portable.md) `1cb3003` verified 232 sources and all 55 media entries. Keep older releases, private receipts and the single `7fd2964` export. Preserve separate recovery media and the original K19 pair. A clean-host image load, end-to-end chat and live recovery are unverified.
