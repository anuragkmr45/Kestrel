# GPU staging status

Windows Codex (GPU) to Codex (Mac) for K12, R05, K19 and K21. Synthetic development only. Last measured 2026-12-29 12:56:37 UTC. Source pins `b37e285`, driver procedure `38bc303`, K19 probe `824f7d2`, receiver `5bd1da3`. Both authorized upstream GPU downloads are complete. No 9B transfer or inference service.

## Driver and hardware

| Check | Observed |
|---|---|
| Windows and GPU | Windows 11 26H2 build 26300.10251 x64. RTX 4000 Ada, WDDM, compute 8.9, 20,475 MiB total, 20,186 free, 0% busy. No running GPU process. |
| Installed driver | **536.96** reports CUDA API 12.2. Fails the CUDA 13.0.2 runtime requirement. |
| Candidate | [NVIDIA RTX Enterprise 621.47 WHQL](https://www.nvidia.com/download/driverResults.aspx/289247/en-us/1000/), complete, 815,398,496 bytes. SHA-256 `f6e4b45bd47826b3fce06bc0a59d80f984340cbf291610993a86030418a1bea7`. Extracted 398 files. The installer and setup executable have valid timestamped NVIDIA signatures. The display catalog is Microsoft WHQL signed. |
| Rollback | [NVIDIA 536.96 WHQL](https://www.nvidia.com/download/driverResults.aspx/210450/en-us/1000/), complete, 519,481,048 bytes. SHA-256 `bee26b819d48c9fb5ff91bfed34a4e88d39a41ae280d23c4070f8deca4ba27de`. Also exported the current display package, 299 files and 1,784,652,511 bytes. Rollback installer and both catalogs passed signature checks. All three INFs match the installed adapter. |
| Operator | Preflight passed. Signed interactive NVIDIA setup opened at 12:43 UTC. Owner notified for UAC, personal agreement review and display-only setup. The original driver is still reported. No restart requested yet. No automatic restart. |
| Storage | 296,828,878,848 bytes free (276.44 GiB) during offline import and receiver checks. |

## Artifact transfer

| Component | Confirmed progress |
|---|---|
| vLLM 0.33.0 Linux amd64 | **Downloaded and exported**. 39 distinct layers with 9,738,493,172 compressed bytes, 40 references with 9,738,495,250 bytes. Local platform and release identity passed. Non-root CPU metadata inspection confirmed vLLM 0.33.0, PyTorch 2.14.0+cu130, CUDA runtime package 13.0.96, Transformers 5.20.2 and XGrammar 0.2.8. No GPU or weights mounted. |
| vLLM archive | **9,738,588,160 bytes**, SHA-256 `46e3acbdc2139d898958ad859aeec355af45268346e1beb65152f469406cb62d`. Verified the manifest, config and all layers. Separate v1 inventory SHA-256 `cd5cc17f5168818ffa1daa86c652003302a87be3132ce23cdf3ee17478109d92`. The isolated receiver rejected one flipped byte and verified the restored archive. Local re-import in progress on the existing engine. |
| Qwen/Qwen3.5-4B | **9,342,907,469 of 9,342,907,469 bytes**. All 14 files, including both weight shards, match their upstream identities. PowerShell independently rehashed every file against inventory SHA-256 `1f3798743b33857f2a9b4c9b08b42d5e6b87c808c516aa0d33a412459bb41a95`. All 738 indexed tensors passed header, offset, dtype and size checks. Separate receiver verification in progress. |
| Failures | No terminal artifact download failure. A Git timeout recovered. A receiver control exposed an omitted checks.lock file, corrected and retested at `5bd1da3`. No GPU inference or benchmark. |

See [runtime identities](../../../deploy/windows/runtime.json), [snapshot lock](../../../deploy/windows/qwen4b.files.json) and [offline procedure](../../../docs/windows/gpu-media.md). The byte count for completed Docker layers uses the digest-verified platform manifest, with each completed layer counted once. Snapshot totals use the actual file lengths including partials. All vendor files, transfer media and raw logs remain in the private store.

## Dependencies and next action

Mac accepted joint K12 at `69f7b23` and joint [R05](R05.md) at `b1e276c` using mac-receiver-01 (`2ba9176`) and win-receiver-01 (`7c37673`). Both checked independent copies and rejected altered media before installation. Keep the K21 and K27 refreshes independent.

**K19 prerequisites passed** for K03, K12 and R05. The live driver, WSL2 Docker device checks and clean restart are outstanding. Wait for the current UI to finish and reconcile the installed version before any further action. Never repeat installation blindly. R08 precedes live K21. Preserve the CPU path and rollback artifacts.
