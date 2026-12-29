# Windows development compatibility

## K19 update · 2026-12-29

The [initial GPU device run](../../parallel/gpu/handoffs/gpu-staging-status.md#k19--win-cuda-before-01) supersedes the pre-installation compatibility observations below. Keep the first measurements for rollback.

| Component | Installed | Required | Result and evidence | Next action | Rollback |
|---|---|---|---|---|---|
| Driver | Windows 621.47 WHQL, CUDA UMD 13.5 | Branch 580 or newer and working CUDA 13.0 | Six signatures, adapter, display and driver API passed | Repeat after a clean restart | [Retained 536.96 and OEM package](driver.md) with the CPU-only route |
| WSL2 and Docker | WSL 2.7.10, kernel 6.18.33.2, Docker 29.6.2 | Linux amd64 device access | Pinned non-root guest saw the WSL device, 19,243 MiB free and compute 8.9 | Repeat with the unchanged probe | Stop only the owned test container |
| Runtime | vLLM 0.33.0, PyTorch 2.14.0+cu130, CUDA 13.0.2 image | Native BF16 on the single adapter | CUDA runtime API 13000 and exact 512 by 512 result | Complete K19 and R08 before K21 | Keep the archives and deterministic path |
| Model | Verified 4B files outside Git, no 9B | 4B BF16 at 8192, 6144 input and 2048 output | CPU tokenizer and template verified. Model fit untested | K21 measurement after gates | Keep the route disabled |
| Host checks | Python 3.14.6, Restricted PowerShell | Read-only diagnostics and locked Python 3.12 checks | Native inventory and approved offline container verified | Keep policy in place | Keep the earlier inventory for comparison |

## K03 initial inventory

K03 sampled the development workstation on 2026-12-29 at 11:52 UTC. This report identifies preconditions. Only K19 can qualify passthrough, and K21 needs model evidence. The private inventory remains on Windows. See [operator steps](README.md) and the [joint inventory](../../parallel/gpu/handoffs/K03.md).

| Component | Observed | Required for this pilot | Compatibility | Action | Evidence | Rollback |
|---|---|---|---|---|---|---|
| Windows | 11 Home x64 build 26300.10251 | WSL2 and Linux Docker | Running. Verify site support for this build before changing the driver | Preserve current configuration | CIM and WSL version | No changes |
| CPU and RAM | Ryzen 7 9700X, 8 cores, 16 threads, 6% load, 31.11 GiB usable, 15.86 GiB available | One generator. Add CPU BI only after measuring the combined peak | Snapshot only | Measure startup and swap under load. Prefer separate approved BI if constrained | CIM | Stop test load first |
| Fixed storage | 325.37 GiB free of 464.79 GiB | Provisional 180 GiB envelope including rollback | 145.37 GiB above envelope at sample | Recheck expanded layers and staging copies before import | DriveInfo, image read/write probe | Retain previous immutable store |
| GPU | RTX 4000 Ada, compute 8.9, 20,475 MiB total, 20,186 free, 0% busy, 30 °C | BF16 first, FP8 optional, 0.80 memory fraction, one sequence | Visible. 16,380 MiB planned allocation, no proof of fit | Check BF16 and actual free memory in the pinned runtime | nvidia-smi and readiness.py | Drain experimental route |
| Host driver | 536.96 reports CUDA API 12.2 | CUDA 13 ordinary path needs branch 580+ and matching runtime capabilities | **Blocked** | Windows administrator to review [RTX Enterprise 621.47 WHQL](https://www.nvidia.com/download/driverResults.aspx/289247/en-us/1000/) for this GPU and OS or approve a compatible replacement | Driver query and [NVIDIA table](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html) | Administrator retains prior approved installer and maintenance recovery point. Restore and repeat host checks if regression occurs |
| CUDA toolkit | No nvcc on PATH or standard toolkit installation found | CUDA supplied by Linux runtime, host supplies the WSL driver | Guest runtime untested | Do not install a WSL display driver | [NVIDIA WSL guide](https://docs.nvidia.com/cuda/wsl-user-guide/) | No change |
| WSL | 2.7.10.0, kernel 6.18.33.2-2, only Docker-managed distro running at version 2 | WSL2 Linux backend | Running | Leave managed distribution intact | wsl status, version and list, engine kernel | No WSL settings changed |
| Docker | Desktop 4.83.0.234302, client/server 29.6.2, Linux amd64, 16 CPUs, 16,298,704,896 bytes (15.18 GiB) | Local Linux engine, actual NVIDIA device access for K19 | CPU Linux verified. GPU untested | Measure guest pressure before considering a memory change | docker version and info, [Docker GPU prerequisites](https://docs.docker.com/desktop/features/gpu/) | Stop individual pilot containers only |
| Host Python | 3.14.6, isolated prior 3.14 environment, App Control enforced | CPython 3.12 for repository checks | Global install lacks jsonschema. Code Integrity events 3033 and 3077 denied the earlier Windows rpds binary | Keep Windows enforcement and original environment intact | Launcher, installed metadata and event log, 2026-12-29 | None |
| Linux Python | Official 3.12.16 slim Bookworm, 32 hashed wheels | checks/requirements.txt plus transitive dependencies | Passed in read-only non-root container with network disabled | Use [locked wheels](../../deploy/windows/checks.lock) | Native imports, pip check and checks/verify.py | Run prior verified image from the retained archive |
| vLLM | No staged runtime. [0.33.0 amd64](https://hub.docker.com/v2/repositories/vllm/vllm-openai/tags/v0.33.0) metadata inspected | CUDA 13.0.2, image default entrypoint `vllm serve` | Blocked on driver, approved artifact and K12/R05 | Verify the [pinned digest](../../deploy/windows/runtime.json), runtime licenses, device allocation, restart and kernels | Registry platform manifest, image configuration and [vLLM GPU docs](https://docs.vllm.ai/en/stable/getting_started/installation/gpu/) | No GPU image imported. Keep deterministic route |
| Models | Zero local weights in project/store, no running vLLM or Ollama found | [4B BF16](https://huggingface.co/Qwen/Qwen3.5-4B/tree/851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a), optional [9B FP8](https://huggingface.co/RedHatAI/Qwen3.5-9B-FP8-dynamic/tree/b7b02b9b0e128b5961be3226ce85d71cd52a94a7) | Both upstream cards declare Apache-2.0 and list tokenizer and chat template. Local evidence pending | Verify complete approved snapshots and license notices. No weight acquisition authorized yet | Upstream metadata only, 9,342,907,469 and 14,029,792,302 bytes respectively at review | Stop candidate before restoring qualified primary |
| Network | One physical adapter up, restricted Git fetch passed, no local model route | Offline artifacts, private authenticated inference | Source transfer works. Model connectivity untested | Separate service identity and TLS from Git. No public listener | git fetch and ancestry, no LAN scan | No firewall, SSH or account changes |

The table is the initial inventory. The owner subsequently authorized a conditional driver upgrade and [official upstream staging](gpu-media.md) for vLLM 0.33.0 and the 4B model. No 9B download. Retain the initial measurements for rollback comparison.

## Why this image

The pinned x86-64 manifest came from the versioned multi-platform tag. Registry metadata reported 9,738,495,250 compressed bytes. Its version condition is CUDA 13.0 or newer, with specific alternative driver ranges. Neither the reported CUDA API nor branch 536 satisfies it. The [0.32.0 CUDA 12.9 image](https://hub.docker.com/v2/repositories/vllm/vllm-openai/tags/v0.32.0-cu129) was also checked, amd64 `sha256:be7326dd2f0731b3c49bd7c09975b46323733dcac74757aa5d5ada60acdee217`. Its 12.9.1 runtime asks for CUDA 12.9 or an enumerated exception, which also excludes 536.96. Downgrading to that image leaves the same blocker. Do not suppress the runtime requirement check. A matching driver still needs an actual WSL device and PTX/kernel test.

Keep the image digest, archive SHA-256, Windows driver version and guest runtime version distinct. A signed Windows package and site rollback procedure are administrator responsibilities. The upstream model metadata and image pins here are candidates for internal staging. They confer no software distribution or live service approval.

## D03 staging update on 2026-12-29

The [current staging record](../../parallel/gpu/handoffs/gpu-staging-status.md) supersedes the acquisition and approval entries in the initial inventory. K03, K12 and R05 passed for both hosts.

| Component | Installed or staged | Required | Compatibility | Action | Evidence | Rollback |
|---|---|---|---|---|---|---|
| Windows display | 621.47 WHQL active, 536.96 retained | CUDA 13.0.2 and WSL2 device | One device pass after upgrade restart | Owner manages second boot for K19 | Matched adapter INF, catalogs, package signatures and [device procedure](driver.md) | Signed 536.96 and original exported driver retained |
| Linux amd64 | vLLM 0.33.0, CUDA runtime package 13.0.96, PyTorch 2.14.0+cu130 | Pinned digest and real device test | Offline reload passed on existing engine. BF16 passed on one boot | Resume existing K19 pair after next owner restart | [Image and model checks](gpu-media.md) | Keep immutable archive and CPU path |
| Qwen3.5-4B | 14 files, 738 tensor layouts, Transformers 5.20.2 | BF16, 8192 context, 6144 rendered input, 2048 output | Offline integrity and CPU tokenizer boundary passed. No model loaded | Check engine parity and measured fit after R08 | [K22 CPU results](../../parallel/gpu/handoffs/K22.md) | Preserve sealed files, keep service unavailable |

## Dependency checks inside the pinned Linux AMD64 image

Use `python -B -m deploy.windows.runtime_check` for the CPU control. Use `python -B -m deploy.windows.runtime_check --device` for the model-free K19 supplement after checking idle state. Both use the pinned local content ID, 2 CPUs, 5 GiB without extra swap, no pull, network, model mount, privileged access, listening service or package change. Only the diagnostic script is mounted, read-only. The worker starts through [the supervisor](model-service.md) after its separate prerequisites. It checks the latest successful diagnostic for this boot and reruns a missing or outdated check. This cannot substitute for the approved [restart pair](driver.md).

The unmodified runtime's `pip check` **exits 1**. The diagnostic accepts only the exact two findings below for this exact synthetic, one-device configuration. It verifies 277 effective distributions and follows requirements, markers and selected extras from seven roots through 199 packages. Any other result stops the run for review. The base and check images both returned zero from `pip check`.

| Component | Installed | Declared | Compatibility and evidence | Action and rollback |
|---|---|---|---|---|
| PyTorch 2.14.0+cu130 | NCCL 2.31.2 | nvidia-nccl-cu13 2.30.7 | The [upstream build](https://github.com/vllm-project/vllm/blob/4ba787ec9959e566d3b587a796dff07673324da5/docker/Dockerfile#L787-L799) overrides the pin. PyTorch headers report 23007. The single mapped library matched its installed file and returned 23102. | Keep the original image intact. Require a single-rank collective. No distributed qualification. Hold the worker on drift. |
| opentelemetry-exporter-otlp-common 0.66b2 | SDK 1.40.0 | ~=1.45.2 | Outside the active dependency closure. The separate OTLP proto path imported with 1.40.0. The disabled SDK emitted zero in-memory spans. | Keep OTLP and automatic SDK export disabled. Reject extra OTEL settings, endpoint configuration and unexpected imports. Use the bounded local counters. Keep the service off if the incompatible helper becomes necessary. |

Reviewed version-specific public [PyPI release metadata](https://docs.pypi.org/api/json/) on 2026-12-29 for vLLM, torch, xgrammar, Transformers, tokenizers, JSON Schema, safetensors, NCCL, the two OpenTelemetry packages, packaging, FastAPI, Pydantic, Starlette, protobuf, requests and pip. [GHSA-p9cj-vqc4-6qf6](https://github.com/advisories/GHSA-p9cj-vqc4-6qf6) covers the Transformers 5.20.2 standalone serving path. The reported fix is in 5.25.0. Do not enable that command. Keep a fixed local snapshot, no remote code, process pipes and no guest network. Do not upgrade a transitive package in place. Requalify the entire image and refresh the receipt for any change. Review remaining OS, binary, Python and license inventory separately before distribution. No full vulnerability clearance or external inventory upload.

### Native CUDA diagnostic on 2026-12-29

The CPU control passed. On the GPU, importing the CUDA backend required Triton to map its freshly compiled `cuda_utils` library. The first import and an isolated cache with default mount options failed. Read-only `statvfs` and mount inspection showed `noexec` on both temporary filesystems. A separate worker overlap was refused while a CPU lifecycle control owned the label. No change to Windows or daemon policy. Keep `noexec` on `/tmp`, the health mount and the 384 MiB data cache. Only the private 128 MiB compiler tmpfs has `exec` with `nosuid,nodev,mode=0700` and uid 65534. The filesystem is discarded at stop. The live worker verifies the effective flags before loading.

With those limits, two independent one-rank NCCL sums and native [vLLM RMS normalization](https://github.com/vllm-project/vllm/blob/4ba787ec9959e566d3b587a796dff07673324da5/vllm/_custom_ops.py) operations returned exact alternating signs on 4 by 512 synthetic BF16 inputs. Guest free memory before the operation was 19,243 of 20,474 MiB. PyTorch peak tensor allocation was 15,872 bytes. Initialization, collective, kernel, synchronization and teardown took 1,036.797751 and 1,005.837730 ms. No model mount, prompt, endpoint, multi-rank test or capacity conclusion. Keep the original K19 repeat open. On failure stop the isolated diagnostic, retain the evidence, keep the worker offline and use the CPU controls. No automatic retry or package replacement.
