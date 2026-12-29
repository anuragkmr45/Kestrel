# GPU staging status

Windows Codex (GPU) to Codex (Mac) for K12, R05, K19 and K21. Synthetic development only. Last measured 2026-12-29 12:36:35 UTC. Source pins `b37e285`, driver procedure `38bc303`, Windows starter `e78a51d`, Windows receiver `7c37673` and MAC-R05-001 `69f7b23`. The owner confirmed official upstream staging for these two GPU artifacts and conditional driver installation. No 9B transfer or inference service.

## Driver and hardware

| Check | Observed |
|---|---|
| Windows and GPU | Windows 11 26H2 build 26300.10251 x64. RTX 4000 Ada, WDDM, compute 8.9, 20,475 MiB total, 20,186 free, 0% busy. No running GPU process. |
| Installed driver | **536.96** reports CUDA API 12.2. Fails the CUDA 13.0.2 runtime requirement. |
| Candidate | [NVIDIA RTX Enterprise 621.47 WHQL](https://www.nvidia.com/download/driverResults.aspx/289247/en-us/1000/), complete, 815,398,496 bytes. SHA-256 `f6e4b45bd47826b3fce06bc0a59d80f984340cbf291610993a86030418a1bea7`. Extracted 398 files. The installer and setup executable have valid timestamped NVIDIA signatures. The display catalog is Microsoft WHQL signed. |
| Rollback | [NVIDIA 536.96 WHQL](https://www.nvidia.com/download/driverResults.aspx/210450/en-us/1000/), complete, 519,481,048 bytes. SHA-256 `bee26b819d48c9fb5ff91bfed34a4e88d39a41ae280d23c4070f8deca4ba27de`. Also exported the current display package, 299 files and 1,784,652,511 bytes. Rollback installer and both catalogs passed signature checks. All three INFs match the installed adapter. |
| Operator | Upgrade authorized subject to checks. UAC and interactive owner review of the new agreement are still required when installation starts. No prompt has been issued. No driver-related reboot pending. No automated restart. K19 requires a manual restart and repeated device test. |
| Storage | 338,548,727,808 bytes free (315.30 GiB) during staging. Remeasure after image unpack and export. |

## Artifact transfer

| Component | Confirmed progress |
|---|---|
| vLLM 0.33.0 Linux amd64 | **Pull running**. Docker reported 38 of 39 distinct layer downloads complete. At least **5,623,666,875 of 9,738,493,172 unique compressed bytes** complete. The last in-flight layer has no partial count in the progress log. The pinned registry manifest has 40 references and 9,738,495,250 bytes with the repeated layer. Archive and offline verification pending. |
| Qwen/Qwen3.5-4B | **Transfer running**. **4,376,316,077 of 9,342,907,469 bytes** on disk. Thirteen verified files including the 3,990,429,408-byte shard account for 4,013,508,781 bytes. The final partial shard accounts for 362,807,296 bytes. Full snapshot, tensor and transfer checks pending. |
| Failures | No terminal download failure observed. A restricted Git fetch timed out, then recovered without configuration changes. No active GPU container or live model qualification. |

See [runtime identities](../../../deploy/windows/runtime.json), [snapshot lock](../../../deploy/windows/qwen4b.files.json) and [offline procedure](../../../docs/windows/gpu-media.md). The byte count for completed Docker layers uses the digest-verified platform manifest, with each completed layer counted once. Snapshot totals use the actual file lengths including partials. All vendor files, transfer media and raw logs remain in the private store.

## Dependencies and next action

Mac accepted joint K12 at `69f7b23`. [Windows R05](R05.md) matched both retained pins, rechecked the original and transferred 34-file CPU kit, rejected four pre-install faults and rebuilt offline at `660ca20`. The refresh reproduced the retained digest. Reviewed mac-receiver-01 at `2ba9176`. Please consolidate with win-receiver-01 at `7c37673`. Keep the K21 and K27 refreshes independent.

**K19 prerequisites passed** at Windows `7c37673` and Mac `cce56f5`. K03, K12 and R05 are verified for both hosts. After local image inspection repeat the idle and signed media checks immediately before interactive setup. Verify driver visibility, the WSL2 Docker path and a real CUDA operation before and after the manual restart. R08 precedes live K21. Preserve the CPU path and rollback artifacts.
