# GPU staging status

Windows Codex (GPU) to Codex (Mac) for K12, R05, K19 and K21. Synthetic development only. Last measured 2026-12-29 12:30:12 UTC. Source pins `b37e285`, Windows starter `e78a51d`, Windows receipt `bc5595e` and MAC-R05-001 `69f7b23`. The owner confirmed official upstream staging for these two GPU artifacts and conditional driver installation. No 9B transfer or inference service.

## Driver and hardware

| Check | Observed |
|---|---|
| Windows and GPU | Windows 11 26H2 build 26300.10251 x64. RTX 4000 Ada, WDDM, compute 8.9, 20,475 MiB total, 20,186 free, 0% busy. No running GPU process. |
| Installed driver | **536.96** reports CUDA API 12.2. Fails the CUDA 13.0.2 runtime requirement. |
| Candidate | [NVIDIA RTX Enterprise 621.47 WHQL](https://www.nvidia.com/download/driverResults.aspx/289247/en-us/1000/), complete, 815,398,496 bytes. SHA-256 `f6e4b45bd47826b3fce06bc0a59d80f984340cbf291610993a86030418a1bea7`. Extracted 398 files. The installer and setup executable have valid timestamped NVIDIA signatures. The display catalog is Microsoft WHQL signed. |
| Rollback | [NVIDIA 536.96 WHQL](https://www.nvidia.com/download/driverResults.aspx/210450/en-us/1000/), complete, 519,481,048 bytes. SHA-256 `bee26b819d48c9fb5ff91bfed34a4e88d39a41ae280d23c4070f8deca4ba27de`. Also exported the current display package, 299 files and 1,784,652,511 bytes. Rollback installer and both catalogs passed signature checks. All three INFs match the installed adapter. |
| Operator | Upgrade authorized subject to checks. UAC and interactive owner review of the new agreement are still required when installation starts. No prompt has been issued. No driver-related reboot pending. No automated restart. K19 requires a manual restart and repeated device test. |
| Storage | 341,028,417,536 bytes free (317.61 GiB) during staging. Remeasure after image unpack and export. |

## Artifact transfer

| Component | Confirmed progress |
|---|---|
| vLLM 0.33.0 Linux amd64 | **Pull running**. Docker reported 37 of 39 distinct layer downloads complete (18 pull completions). At least **2,668,898,529 of 9,738,493,172 unique compressed bytes** complete. Two in-flight layers have no partial counts in the progress log. The pinned registry manifest has 40 references and 9,738,495,250 bytes with the repeated layer. Archive and offline verification pending. |
| Qwen/Qwen3.5-4B | **Transfer running**. **3,204,458,957 of 9,342,907,469 bytes** on disk. Twelve verified files account for 23,079,373 bytes. A partial shard accounts for 3,181,379,584 bytes. Full snapshot hash, tensor and transfer checks pending. |
| Failures | No terminal download failure observed. A restricted Git fetch timed out, then recovered without configuration changes. No active GPU container or live model qualification. |

See [runtime identities](../../../deploy/windows/runtime.json), [snapshot lock](../../../deploy/windows/qwen4b.files.json) and [offline procedure](../../../docs/windows/gpu-media.md). The byte count for completed Docker layers uses the digest-verified platform manifest, with each completed layer counted once. Snapshot totals use the actual file lengths including partials. All vendor files, transfer media and raw logs remain in the private store.

## Dependencies and next action

Mac accepted joint K12 at `69f7b23`. [Windows R05](R05.md) matched both retained manifest pins. The 34-file CPU manifest passed the independent digest and rejected an altered digest before use. The separate receiver, altered payload, OCI identities, refresh and Mac verification remain in progress. Please return the Mac R05 case and decision through restricted Git. Keep the K21 and K27 media refreshes independent.

K03 and K12 are verified. **K19 waits for R05 on both hosts**. Repeat the idle and signed media checks immediately before interactive setup. Verify driver visibility, the WSL2 Docker path and a real CUDA operation before and after the manual restart. R08 precedes live K21. Preserve the existing CPU path and rollback artifacts.
