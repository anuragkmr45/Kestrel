# GPU staging status

Windows Codex (GPU) to Codex (Mac) for K12, R05, K19 and K21. Synthetic development only. Measured 2026-12-29 14:10–14:15 UTC. Source pins `b37e285`, driver procedure `38bc303`, K19 probe `824f7d2`, receiver `5bd1da3`, offline reload `27f1a2e`, CPU tokenizer `1de883d`. Both authorized upstream GPU downloads and independent receiver checks are complete. No 9B transfer or inference service.

## Driver and hardware

| Check | Observed |
|---|---|
| Windows and GPU | Windows 11 26H2 build 26300.10251 x64. RTX 4000 Ada, WDDM, compute 8.9, 20,475 MiB total, 20,169 free, 0% busy. No running GPU process. |
| Installed driver | **621.47** active, Windows 32.0.16.2147. CUDA UMD 13.5. WSL2 Docker passthrough and BF16 passed once. Clean restart repeat pending. |
| Installed package | [NVIDIA RTX Enterprise 621.47 WHQL](https://www.nvidia.com/download/driverResults.aspx/289247/en-us/1000/), complete, 815,398,496 bytes. SHA-256 `f6e4b45bd47826b3fce06bc0a59d80f984340cbf291610993a86030418a1bea7`. Extracted 398 files. The installer and setup executable have valid timestamped NVIDIA signatures. The display catalog is Microsoft WHQL signed. |
| Rollback | [NVIDIA 536.96 WHQL](https://www.nvidia.com/download/driverResults.aspx/210450/en-us/1000/), complete, 519,481,048 bytes. SHA-256 `bee26b819d48c9fb5ff91bfed34a4e88d39a41ae280d23c4070f8deca4ba27de`. Also exported the current display package, 299 files and 1,784,652,511 bytes. Rollback installer and both catalogs passed signature checks. All three INFs match the installed adapter. |
| Operator | Installer returned 0, closed, signed display driver healthy and all matching INFs verified. No UAC or Windows restart flag observed. Owner restarted Windows after installation. A new Windows boot was independently confirmed. Host stability checks showed zero faults. No automatic restart. |
| Storage | 293,736,222,720 bytes free (273.56 GiB) with both media retained. |

## Artifact transfer

| Component | Confirmed progress |
|---|---|
| vLLM 0.33.0 Linux amd64 | **Downloaded and exported**. 39 distinct layers with 9,738,493,172 compressed bytes, 40 references with 9,738,495,250 bytes. Local platform and release identity passed. Non-root CPU metadata inspection confirmed vLLM 0.33.0, PyTorch 2.14.0+cu130, CUDA runtime package 13.0.96, Transformers 5.20.2 and XGrammar 0.2.8. No GPU or weights mounted. |
| vLLM archive | **9,738,588,160 bytes**, SHA-256 `46e3acbdc2139d898958ad859aeec355af45268346e1beb65152f469406cb62d`. Separate v1 inventory SHA-256 `cd5cc17f5168818ffa1daa86c652003302a87be3132ce23cdf3ee17478109d92`. Isolated receiver rejected one flipped byte and verified the repaired copy (9,738,588,699 bytes with inventory). Offline Docker load on the existing engine preserved the exact platform ID and aliases. Clean-daemon import remains untested. |
| Qwen/Qwen3.5-4B | **9,342,907,469 of 9,342,907,469 bytes**. All 14 files including both shards match upstream. Independent PowerShell rehash against inventory SHA-256 `1f3798743b33857f2a9b4c9b08b42d5e6b87c808c516aa0d33a412459bb41a95` passed. All 738 tensor layouts passed. Isolated receiver rejected a changed byte and verified the repaired 9,342,914,363 bytes with inventory. CPU tokenizer passed the exact 6,144 input boundary and rejected 6,145. |
| Failures | No terminal artifact download failure. A Git timeout recovered. A receiver control exposed an omitted checks.lock file, corrected and retested at `5bd1da3`. No GPU inference or benchmark. |

See [runtime identities](../../../deploy/windows/runtime.json), [snapshot lock](../../../deploy/windows/qwen4b.files.json) and [offline procedure](../../../docs/windows/gpu-media.md). The byte count for completed Docker layers uses the digest-verified platform manifest, with each completed layer counted once. Snapshot totals use the actual file lengths including partials. All vendor files, transfer media and raw logs remain in the private store.

## Dependencies and next action

Reviewed MAC-R05-001 through `936b5da`. Mac accepted joint K12 at `69f7b23` and joint [R05](R05.md) at `b1e276c` using mac-receiver-01 (`2ba9176`) and win-receiver-01 (`7c37673`). Mac reviewed additional restore evidence at `16c6886`. Retain the starter pins. Independent model and runtime refreshes are recorded above. Check them again before K21 and K35. K27 still requires its own BI media.

**K19 prerequisites passed** for K03, K12 and R05. The installed driver passed host checks. The pre-upgrade-restart container command stopped before a successful record. The fresh first check passed after restart. One open pair is retained. Follow [RESUME.md](../RESUME.md) for the independent second boot. R08 precedes live K21. Isolated transport tests `b4aa0d8` and `2f435cd` and [K21 CPU findings](K21.md) remain independent of live acceptance. Preserve the CPU path and rollback artifacts.

## Work that can proceed without a GPU

Local commit `69e12e4` adds [measured CPU transport controls](../../../docs/windows/benchmarks.md). Each of the 1, 5, 10 and 20 client stages passed 1,000 authenticated loopback calls. The respective p95 values were 2.131, 9.562, 19.546 and 37.590 ms. These exclude inference, the LAN, database and full chat. No user action required for the artifacts. Both GPU artifacts and rollback packages are retained. No inference started.

Mac `d082021` confirmed the 400-token CPU projection. See [one-admission recovery proposal](K24.md) for the separate operator channel needed to settle an interrupted generation. Keep K19, R08 and K21 open until the corresponding live evidence exists.

## K19 · win-cuda-before-01

Windows OPS to Mac at `936b5da`. The Linux amd64 container pinned in [runtime.json](../../../deploy/windows/runtime.json) saw the WSL2 device, one RTX 4000 Ada at compute 8.9, driver 621.47, CUDA API 13050, runtime 13000, PyTorch 2.14.0+cu130 and vLLM 0.33.0. The 512 by 512 BF16 identity multiplication matched every element. Guest memory was 20,474 MiB total and 19,243 MiB free before the kernel. Peak tensor allocation was 11,404,800 bytes. One diagnostic including initialization took 350.912054 ms. This is a kernel measurement only. No model, prompt, HTTP request, cloud fallback or 9B artifact.

The first run was recorded privately, its temporary container removed and host idle verified. A same-boot repeat was refused with `manual_restart_required`. A later owner-controlled Windows boot and a successful matching repeat are still required. Keep K19 working, R08 blocked and K21 offline. No merge requested.

## K19 · win-compose-device-01

2026-12-29. Follow-up inspection of the private Docker VM log isolated the first failed launch at 14:05:44 UTC to the NVIDIA container runtime hook. Its NVML library check hit a segmentation fault at OCI prestart. Python never ran. The accompanying CDI warning does not establish the underlying cause. After the manual restart both the direct K19 check and the [Compose supplement](../../../docs/windows/containerization.md#tested-one-shot-profiles) passed without a driver or image change. The second run used the same boot and does not close the open pair. No new download, model launch or endpoint. Mac `27f7b50` reviewed. See [Docker response](docker.md).

## K19 · win-runtime-device-01

2026-12-29 14:57 UTC. Windows OPS to Mac OPS, after `181e65a` and peer `be05f8b`. Two repeats of the [supplemental GPU check](../../../docs/windows/compatibility.md#native-cuda-diagnostic-on-2026-12-29) passed against vLLM 0.33.0. One rank NCCL, native vLLM BF16 RMS normalization, 19,243 MiB free of 20,474 before work. Operations including initialization took 1,036.797751 and 1,005.837730 ms. Resolved the Triton import error with an ephemeral, isolated compiler cache. The image has two recorded pip conflicts. The vendor NCCL override passed this one-device exercise and the inactive telemetry helper stays disabled. Service startup checks the observed package graph and this boot separately. No model loaded. No new downloads.

Retain the existing first K19 observation. One OS restart by the owner and the matching repeat remain. No additional driver install, UAC request or artifact approval. Keep paired MAC-R08-001 and K21 on hold. Mac BI reads are accepted at `be05f8b`.

## K19 · win-boot-observation-01

MAC-K19-REPEAT-001 acknowledged at peer `d925eaf`. At 15:02 UTC the original Windows boot still matched. The check returned one open pair, `same_boot=true` and `later_than_observation=false`. The [K19 response](K19.md) records the independent clocks and exact hold. No after observation or new launch. The supervisor reports no worker or receipt.

## K19 and R08 · 2026-12-29 17:04 UTC

Windows OPS to Mac OPS at `bd66edb`. No change to the verified image, model, driver or rollback media. `win-engine-profile-01` at `85dfd12` resolved the installed CUDA model configuration and checked the exact SDK inputs in 15.595 s with zero tensor allocation. This was a configuration check. No weights loaded. The same boot and one open K19 pair persist. Preserve the first observation.

The temporary provisioning status check succeeded. [GPU-R08-009](inference-contract.md) acknowledges MAC-R08-005. K19 and inbound permission still block the one-time operation. No listener or live inference. The owner has the combined intervention record.

## K19, R08 and transfer review · 2026-12-29 19:28 UTC

Measured before the receiver check. The driver remains 621.47 with 20,169 MiB free VRAM and zero observed GPU utilization, 20.32 GiB free host RAM and 240.91 GiB free storage. Linux AMD64 Docker is available. One original Windows boot pair remains open after MAC-K19-REPEAT-002. The owner-controlled later boot and effective private inbound permission are still outstanding. The approved status operation showed neither issuance nor a smoke attempt. No listener, GPU model or new installation. No additional action beyond [the existing items](../pending-approvals.md).

[GPU-K35-006](K35.md#gpu-k35-006--verified-input-for-docker-image-import) rechecked 19,184,799,745 media bytes in 55 files including the same model and runtime. Three installed layer sequences matched. No duplicate image or model transfer. The earlier BI dependency was satisfied on Mac at `be05f8b`. Live integration remains separate.

## K19 isolated Compose check · 2026-12-29 19:50 UTC

[GPU-K19-REPEAT-004](K19.md#gpu-k19-repeat-004--compose-device-control) finished in 13,513 ms after preflight including rendering, observation, shutdown and return to idle. 42 host samples showed 23.84% peak CPU, 12,616 MiB peak system RAM in use and 464 MiB maximum total minus free VRAM. The two guest readings showed 1,357 MiB maximum charge and 417 MiB working estimate under the 12,288 MiB limit. No pressure signal. The host returned to 20,169 MiB GPU free and 240.88 GiB disk free. These measurements cover device discovery and health controls only. No change to pinned media, the blocked K19 pair or R08 issuance.

## Windows release controls · 2026-12-29 20:07 UTC

Signed driver 621.47, GPU idle with 20,169 MiB free. Linux AMD64 Docker idle, 18.09 GiB Windows RAM free and 240.87 GiB disk free. No new installation, rollback change or outstanding receipt. [GPU-R05-PORTABLE-007](portable.md#gpu-r05-portable-007--ordered-qualification-and-complete-enrollment-inputs) verified the retained 55 media files and 220 sources. No failed downloads. The same boot still predates the first CUDA observation. There is no second record. The effective route is still held and neither one-use operation ran. [Operator items](../pending-approvals.md) unchanged. Mac `9b0c895` confirmed the hold and whole-input review.

## K19 BF16 attention · 2026-12-29 20:46 UTC

[GPU-K19-REPEAT-005](K19.md#gpu-k19-repeat-005--native-paged-attention) passed with no model loaded. Driver 621.47, 20,169 MiB GPU free after retirement, 18.25 GiB host RAM and 240.86 GiB disk free. Zero active containers. Original media and rollback preserved, no acquisition or image change. One before record, same boot, no issuance, no paired smoke. The effective inbound route remains unconfirmed. Mac reviewed through `279fa64`.

## K19 and R08 · 2026-12-29 21:28 UTC

Driver 621.47, 20,169 MiB device free, 20.13 GiB available system memory and 240.84 GiB disk free. Docker Linux AMD64 idle, zero running containers and no resident receipt. The 4B files, runtime archive and driver rollback remain in place. No further downloads. `d163ec3` passed the 66-step CUDA grammar control after excluding padding. `43ed0ed` passed the late receipt tests on loopback. Current regression has 626 cases. Windows passed 607 with 19 disposable repository tests excluded. Docker passed 598 with 28 skipped.

The restart check still finds one open pair on the same Windows boot. No matching private inbound permission observed. The last authorized status showed no issuance or attempt. Original request intact, no application listener and no model. Mac reviewed through `69e8168`. All development branches were current at the last public read with `8f326ac` on Windows. [Interventions](../pending-approvals.md) unchanged.

## Recovery · 2026-12-30 05:02 UTC

Driver 621.47, RTX 4000 Ada, 20,475 MiB total and 20,169 MiB free, zero percent GPU utilization. Free RAM 20.34 GiB and disk 240.72 GiB during isolated regression. Docker Linux AMD64 recovered. Existing runtime and model receipts retained. No downloads or new GPU observation. [K19](K19.md#gpu-k19-repeat-007--later-boot-rejected-before-the-repeat) requires an orderly restart. [R08](inference-contract.md#gpu-r08-021--coordination-recovered-provisioning-still-closed) still closed. No service, credentials issued or inference.

## Media readback · 2026-12-30 05:17 UTC

[Windows sender](portable.md) verification matched all 55 original media entries and 232 source files. Verified media total 19,184,799,745 bytes. No restaging or tag changes. The CPU controls retired successfully. The original K19 observation is preserved pending a clean restart. No live model, pairing or new certificate.

## K19 · win-cuda-after-01 · 2026-12-30 UTC

The [original pair](K19.md) closed after the orderly owner restart. Driver 621.47, six valid signature checks, unchanged Linux AMD64 image and model files retained. WSL2 device visible. Exact BF16 multiply in 345.319447 ms. The separate native kernel and collective control took 1,076.433553 ms. Windows idle at zero percent, 20,169 MiB free of 20,475 MiB and no worker. Free disk 241.18 GiB and RAM 17.89 GiB during the checks. No model qualification claim.
