# K12 GPU artifacts on Windows

Use the external store created by `deploy/windows/Initialize-KestrelStore.ps1`. Retain the approved master copy and the verified digest record separately. Keep downloads, wheels, manifests of local files, certificates, environment settings and logs outside Git. The checks use only the Python standard library on the host.

## Scope and provenance

The project owner confirmed official upstream acquisition for exactly the following development inputs on 2026-12-29. No third-party redistribution, 9B download, cloud inference or service activation follows from this decision.

- [vLLM 0.33.0](https://hub.docker.com/v2/repositories/vllm/vllm-openai/tags/v0.33.0) from the official namespace. Resolve the platform **linux/amd64** manifest in [runtime.json](../../deploy/windows/runtime.json), never the floating tag. Compare the digest of the raw manifest to the platform pin, then its config, CUDA 13.0.2, architecture list, entrypoint and [release source](https://github.com/vllm-project/vllm/releases/tag/v0.33.0). [vLLM license](https://github.com/vllm-project/vllm/blob/v0.33.0/LICENSE) is Apache-2.0. Retain the NVIDIA, framework, base system and library terms in the image. Platform registry data has 40 layer descriptors, 39 distinct, totaling 9,738,495,250 bytes with repeats. Allow for the engine content store, extracted root filesystem, archive and transfer copy.
- [Official Qwen3.5-4B revision](https://huggingface.co/Qwen/Qwen3.5-4B/tree/851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a), [Apache-2.0](https://huggingface.co/Qwen/Qwen3.5-4B/blob/851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a/LICENSE). Compare all 14 files (9,342,907,469 bytes) to the [revision inventory](https://huggingface.co/api/models/Qwen/Qwen3.5-4B/revision/851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a?blobs=true). The [lock](../../deploy/windows/qwen4b.files.json) uses the upstream LFS SHA-256 values and Git blob identities. A second local SHA-256 covers every file. Keep the original tokenizer, license, Jinja template and index. Parse the two safetensors headers without executing code. Check the exact tensor names, type widths, shapes and non-overlapping contiguous ranges against the index. [Architecture support](https://docs.vllm.ai/en/v0.33.0/models/supported_models/) still needs a live test with this profile.

## Connected staging

Run only on the approved staging host with the Docker Desktop Linux context and no daemon or builder overrides. Check the K03 storage envelope first. Budget 180 GiB free to start, including expansion, a second verified copy, rollback drivers and breathing room. The image guard also requires 120 GiB free at mirror time. The snapshot guard adds 40 GiB to outstanding files. Recheck both Windows and virtual disk headroom before copying. Never remove another image to make space.

```powershell
& deploy/windows/Initialize-KestrelStore.ps1
python -B -m deploy.windows.gpu_kit mirror vllm
python -B deploy/windows/stage_model.py --download
```

The mirror command preserves existing archives and partials. If the image pull was interrupted, Docker can reuse its verified layers. For an interrupted export, inspect the existing partial first, preserve it separately, then re-export. Re-running the snapshot command verifies finished files and resumes partials only after an exact HTTPS byte-range match. Quarantine damaged files separately before retrying. Do not overwrite known-good copies. No automatic cleanup.

## Offline verification and refresh

```powershell
python -B -m deploy.windows.gpu_kit inspect vllm
python -B -m deploy.windows.gpu_kit inventory vllm
python -B -m deploy.windows.gpu_kit inventory 4b
```

`inventory` performs no network calls. It streams OCI entries without extracting anything and requires the exact manifest, config and every referenced layer. Extra objects, aliases and mutable tags fail. Each component produces a candidate `kestrel-<component>-<prefix>.json` in the store. Check the reviewed product revision, license, relative paths, byte counts and SHA-256 entries. Pin the **full** resulting digest through the reviewed private handoff independently of the transferred bytes. Never trust a replacement digest supplied with suspect media.

Transfer the candidate manifest, `images/<archive>.tar` and `models/<revision>/` in their original layout to a fresh local directory external to the checkout. On the recipient verify against the two reviewed digests. These commands use no registry, package index, model hub or model runtime.

```powershell
python -B -m deploy.windows.gpu_kit verify vllm --store $transfer --trusted-sha256 $imageManifest
if ($LASTEXITCODE) { throw 'Reject image transfer' }
python -B -m deploy.windows.gpu_kit verify 4b --store $transfer --trusted-sha256 $modelManifest
if ($LASTEXITCODE) { throw 'Reject model transfer' }
```

Only after verification may the recipient import the exact untagged archive on the local Linux amd64 engine. On a compatible local Docker Desktop engine using the containerd image store, run the following with 80 GiB free for unpacking and working space.

```powershell
python -B -m deploy.windows.gpu_kit restore vllm --store $transfer --trusted-sha256 $imageManifest
```

Restore repeats the full verification before Docker reads the archive. Recheck the platform digest and image config. Some engines lose the repository reference on archive import. Use the immutable platform image ID with pulls disabled. Stop if that exact digest cannot be resolved locally. Never attach a GPU or execute inference as part of a media check.

For a refresh, re-review the source, new authorization scope, runtime requirements and license, update pins and tests, then generate and compare fresh candidate records before K21 or K35. Retain the previous accepted records and bytes together for rollback. A mismatch blocks use of the affected component. Restore a verified copy and repeat the disconnected check. K27 needs a separate CPU-only BI pin and manifest. K12/R05 acceptance also depends on the starter kit and Mac records.

## Offline receiver rehearsal

Once a full component manifest is independently pinned, run these separately on the Windows staging host. Use the recorded manifest hashes, without substituting archive, image or model file digests.

```powershell
python -B -m deploy.windows.gpu_transfer vllm --trusted-sha256 $imageManifest
python -B -m deploy.windows.gpu_transfer 4b --trusted-sha256 $modelManifest
```

The receiver checks the master before use. It needs room for one additional component plus 40 GiB free. A disposable external directory receives only independently selected paths. The negative case flips one byte in that copy, verifies rejection, restores the byte and checks all files in an isolated non-root Python 3.12 container. Only the transferred files and small verification modules are mounted read-only. Networking, image pulls, Docker sockets, GPUs and inference stay disabled. The rehearsal disposes of the temporary copy on exit. Clean-engine import and device qualification are separate checks.

## K26 isolated candidate

The owner authorized only the [official Red Hat AI snapshot](https://huggingface.co/RedHatAI/Qwen3.5-9B-FP8-dynamic/tree/b7b02b9b0e128b5961be3226ce85d71cd52a94a7) in `qwen9b.files.json`. The [published card](https://huggingface.co/RedHatAI/Qwen3.5-9B-FP8-dynamic) identifies Apache-2.0. Keep the card and license notices with any approved transfer. The receiver checks the actual [compressed-tensors configuration](https://huggingface.co/RedHatAI/Qwen3.5-9B-FP8-dynamic/blob/b7b02b9b0e128b5961be3226ce85d71cd52a94a7/config.json), including static per-channel weights and dynamic per-token activations. The native SM89 control in R11 establishes arithmetic eligibility only.

The uncompressed snapshot is 14,029,792,302 bytes including the auxiliary prediction file. Speculative decoding stays disabled. Keep at least 40 GiB free beyond the remaining media. The downloader copies eight already verified byte-identical primary files into distinct files and streams the other seven into their own directory. No second full output or archive is required. Preserve all partial files. A corrupt prefix or changed completed file needs separate inspection. Never start a second writer.

Run the following only in sequence, once K26 is eligible. The download command is for the authorized staging host, including a confirmed interrupted transfer. Use the seal operation after download. Verify the resulting manifest digest on an independent offline check before use.

```powershell
python -B -m deploy.windows.pilot_gates K26
python -B -m deploy.windows.challenger_media --download
python -B -m deploy.windows.challenger_media --seal
python -B -m deploy.windows.challenger_media --verify $TrustedCandidateDigest
```

Stop after any nonzero exit. The verifier reads each pinned digest, both safetensors headers, 903 exact index entries and 128 scale pairs. The index total includes headers in this release. Preserve the 4B pins. Candidate presence does not qualify a service or add this experiment to the offline baseline. Keep the candidate disconnected and restore the verified primary on a failed check.

## Offline K26 measurement and primary restoration

Run only on a reviewed GPU checkout with the complete verified primary, candidate, approved K25 and K21 synthetic inputs, and no outstanding worker or pairing. The separate expected candidate manifest SHA-256 is `6ba19800a4c94b8737793c055b3f6ebf0c5c5e3049784c6a7506e4f4a2d03107`, computed from pinned payload hashes and independently verified metadata. A matching digest is required even for an already present snapshot. The checks do not grant permission to use another snapshot.

The metadata-only CUDA check is `python -B -m deploy.windows.engine_probe --device-candidate`. It mounts six small files and no weights. The pinned vLLM SDK must select compressed-tensors, BF16 compute, 4,096 hidden units and the candidate alias. A passing cache plan covers neither workspace requirements nor end-to-end latency.

After the media checks, use `python -B -m deploy.windows.challenger_trial --compare` once for the approved comparison. This starts the same network-disabled Compose resident under K26, with its own exact read-only snapshot and internal pipe. The ordinary 4B worker does not stage the candidate module. Both ends check the frozen positions separately before dispatch. The 4B request envelope is part of the frozen input. The guest identifies the real candidate on replies. The host verifies this before using a private copy for the shared proposal check. No candidate service, public route, fallback switch or automatic retry exists.

Measure the family on the SDK clock against GPU-K25-014. Preserve every miss and the omitted suffix after a broken state transition. Only a complete matching family reaches the separate 6,144-token control with 2,048 reserved. Do not mix its counters with the ten answers or infer tail latency from ten samples.

On a hold, reconcile the durable receipt and independently check container absence and an idle device before any further launch. Preserve uncertainty. Never retry an ambiguous position. After retirement restore the approved primary through `python -B -m deploy.windows.model_service smoke` or the independently gated real 4B guard replay if still due. Confirm authenticated 4B responses, worker exit, device idle and no pending receipt. Keep the primary selected on parity, insufficient coverage or any failed control.
