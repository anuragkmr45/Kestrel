# Windows Docker deployment assessment

Observed on 2026-12-29 at 14:16 UTC from `dev/gpu` after recovery of `ea7a455`. The device evidence is at `fba849c`. The Mac owns shared Compose, web, API, worker, PostgreSQL, dashboards and the application mock. Windows owns the following Linux AMD64 workloads. Mac-local CPU Superset is approved for independent synthetic development. No BI or database service is required on Windows.

| Component | Observed before Compose migration | Action and acceptance |
|---|---|---|
| Host and device | Windows 11, NVIDIA 621.47, WSL2 2.7.10.0, Docker Desktop 4.83.0, engine 29.6.2 and Compose 5.3.1 | Keep driver, local Docker, Git and operating system instrumentation on the host. Preserve the OEM rollback and the same K19 probe for the second boot. |
| Approved images | Python 3.12.16 slim, locked checks and vLLM 0.33.0 present on Linux AMD64 | Verify platform and content IDs before use. No network pulls during deployment. Use architecture-specific archives. |
| CPU verification | Python dependencies run inside a non-root image. Direct Docker commands stage an allowlisted temporary context. | Reuse these checks in the test profile and keep original commands as parity controls. |
| GPU diagnostics | One fresh K19 BF16 operation passed in the pinned vLLM container with no model mount | Validate Compose's single device reservation independently. Recheck both sides of the actual restart before release. |
| Inference | A private pipe and supervisor already isolate one pinned resident worker. Both K21 media receivers passed. No live engine yet. | Reuse the isolated worker under Compose. Require health, bounded resources, no network, no database material and a separate writable temporary cache. Never replace the gate with direct detached startup. |
| Gateway and benchmarking | Windows supervisor, mTLS gateway and measurement driver use the host standard library. Disposable loopback controls also run in the checks image. | Containerize self-contained transport tests and keep hardware sampling native. The live host must be able to inspect immutable container identity, process exit, Windows ACLs and the authorized network peer. Never delegate this through a mounted Docker socket. |
| Persistence and recovery | External verified model, runtime and starter archives. Separate private launch receipts. No Docker volumes, no existing Compose project and no running or stopped containers at inventory. | Keep verified snapshots read-only and preserve incomplete receipts across restarts. Keep cache disposable. Preserve any pre-existing jobs and recover only by verified immutable ID. |

## Resource baseline

The WSL2 engine reported 16 logical CPUs and 16,298,696,704 bytes (15.18 GiB) of memory. Windows reported 31.11 GiB usable and 18.50 GiB available, with 273.56 GiB free on the artifact drive. The host GPU had 20,169 of 20,475 MiB available. No native Kestrel application, PostgreSQL, Superset or inference process was observed. The selected development ports had no listener at the sample. No port reservation follows from that observation. Recheck capacity for each run.

Use the separate Windows Compose project with no bridge, public ports, cross-host Docker DNS or automatic restarts. The first target remains one 4B BF16 model with at most 8192 total tokens, 6144 input and 2048 output. Keep the 0.80 GPU memory fraction and restrict the container to six CPUs and 12 GiB without additional swap. Enforce the per-run admission and recovery records outside Docker. A service restart may never clear an unresolved operation.

## Tested one-shot profiles

Run these from the Windows checkout root with the existing standard-library Python launcher and local Linux Docker engine. Each command stages approved inputs outside the checkout, disables Compose environment-file discovery and refuses pulls. The Windows project has no default service. See [Compose GPU reservations](https://docs.docker.com/compose/how-tos/gpu-support/) and [one-off runs](https://docs.docker.com/reference/cli/docker/compose/run/).

```powershell
python -B -m deploy.windows.compose validate
python -B -m deploy.windows.compose tests
python -B -m deploy.windows.compose transport
python -B -m deploy.windows.compose benchmark
python -B -m deploy.windows.compose outage
python -B -m deploy.windows.compose device
```

| Job and profile | Observed on this host with Compose 5.3.1 |
|---|---|
| validate | Five profiles rendered and both platform image IDs inspected. Zero launches. |
| tests · test | Python 3.12.16 imports, 60-task verification, capacity self-test, queue and 335 discovered Windows tests, including 26 skips. Twelve focused native Compose tests passed. |
| transport · mock | Eight synthetic mTLS cases in the isolated container. 15 calls, 12 dispatches finished, one interruption and zero retries. Pairing remains open. |
| benchmark · monitoring | Authenticated synthetic CPU service with one slot. See the table below. |
| outage · monitoring | Twelve CPU interruption and pressure scenarios under loopback mTLS. [Observed results](benchmarks.md#isolated-outage-control). |
| device · device | No weights. One NVIDIA reservation, device 0. Exact BF16, 19,243 of 20,474 MiB free and 11,404,800 peak tensor bytes. 274.631750 ms for this diagnostic. Same boot as the first K19 record. |
| resident · gpu | Configuration validation only. One-model supervised pipe with a separate read-only snapshot and volatile caches. Model launch remains blocked on K19 and R08. |

The first K19 attempt on 2026-12-29 at 14:05:44 UTC failed during container creation. Docker Desktop's VM log recorded the Kestrel CUDA create and start, an unresolved CDI device warning and a fatal OCI prestart failure. The NVIDIA container runtime hook exited 2 with SIGSEGV in the dynamic library load during `HasNvml` platform detection. The worker never started. Neither the warning nor the timing proves the cause of the library fault. The original pinned image and unchanged CUDA script ran successfully after the owner reboot and again under Compose. Retain the second-boot requirement. On recurrence stop the run, preserve the private Docker diagnostic and inspect driver state, boot and device access. Never install a host driver in the container.

| Synthetic clients | Requests | p50 ms | p95 ms | p99 ms | Peak waiting |
|---|---:|---:|---:|---:|---:|
| 1 | 100 | 1.929 | 2.230 | 2.422 | 0 |
| 5 | 100 | 8.018 | 8.609 | 8.850 | 4 |
| 10 | 100 | 15.186 | 17.376 | 18.311 | 9 |
| 20 | 100 | 29.821 | 32.248 | 32.974 | 19 |

All 400 calls returned the expected structured fixture with zero failures or timeouts. The measurement excludes real generation, networking between hosts, warehouse, BI and application traffic. Keep the production admission limit unchanged.

The launcher validates the normalized configuration against the local identities and fixed guest settings. Each job uses `run --rm --no-deps -T --pull never`. No persistent data volume is changed. Abort with Ctrl+C and check for removal. On interruption the supervisor stops only the matching immutable container ID with the expected name, label, project, image and network. Leave an unexplained survivor for operator inspection. Return to `python -B deploy/windows/checks_image.py test` for CPU checks if Compose validation fails. Never start the resident with detached `up`. It depends on the supervised pipe and durable receipts. The credential store, evidence and snapshots stay outside the build context.

## Supervised lifecycle

The K21 supervisor now uses Compose for the resident command. The Windows control process retains exclusive ownership of the pipe. It stages only worker code, validates the project and reserves a private run before calling Compose. It waits up to 45 seconds for the named, labeled container and compares Docker's actual user, image ID, security options, process and network isolation, health command, mounts, temporary storage, environment, resource limits and device allocation with the approved profile. It rechecks K21 and host headroom and flushes an exclusive private binding to the immutable container ID before sending the start frame. The worker waits at most 60 seconds for that frame. No startup retry. Keep the [service gate and stop procedure](model-service.md#single-resident-lifecycle).

`python -B -m tests.windows.probe_compose_lifecycle` passed on Docker Desktop. The test derives a separate disposable project with no device or model, two CPU checks of readiness and withdrawal, the resident resource limits, a placeholder child and a short health interval. Actual Docker inspection, marker creation, refusal of a foreign label, stdin EOF, controlled stop by ID and final absence passed. The child writes to a volatile cache with a read-only root and no network except loopback. Observed Docker's real GPU reservation separately on a weightless diagnostic. It had driver `nvidia`, device ID 0, one GPU capability set and no other devices. That BF16 repeat took 335.711304 ms. Still the same boot. Neither exercise establishes real model startup.

After an unexpected exit preserve the private open receipt and binding files. A renamed, additional or mismatched worker holds recovery. Do not stop an unrelated container. Resolve the cause and verify zero active work before attempting reconciliation. An unavailable Compose runtime leaves the inference route closed. Retain the original standalone Docker control for offline comparison only. No automatic fallback or second launch.

The worker environment must exactly match the local immutable image defaults plus its approved Compose overrides. After creation, before releasing the startup frame, the supervisor checks for added, missing, duplicate or changed variables without printing values. Keep secrets outside Docker configuration and service environments. An unexpected variable holds startup. Check the Docker client configuration with OPS, retain the previous verified images and leave admission closed. Do not dump the container environment to logs.

### Inspect the effective Linux worker permissions

Run `python -B -m tests.windows.probe_compose_lifecycle --storage` from the reviewed Windows source while the model slot is empty. This uses two disposable, CPU-only containers in sequence. Each gets the worker modules and a temporary directory containing one control file at the same read-only mount point as a snapshot. Neither the host model directory nor a GPU is attached. The child checks whether it can open that control for writing without changing its contents. The test expects denial. Cache, data and health markers must be new in each container. The host confirms the control file survived unchanged.

The live worker and this test both run `guest_isolation.verify()` before the first device or model inspection in the worker load path. This checks the effective and saved user and group, five empty capability sets, no new privileges, kernel syscall filtering, cgroup CPU and process limits, mounts and temporary storage. Only the compiler cache is executable among the four configured scratch areas. Memory and swap remain under the separate [memory guard](#linux-memory-guard).

The network check is passive and happens before the inference engine creates local coordination sockets. It requires only loopback, no IPv4 routes, only loopback or unreachable IPv6 routes and no TCP, UDP or raw IP endpoints in the observed tables. It makes no connection, DNS query or external request. Combine this point-in-time check with the supervisor's ongoing network isolation and separate egress observations during a clean-host release drill. If these checks fail, hold startup and inspect the runtime configuration. Never relax isolation to make an image start.

### Check a stalled worker across the real Docker pipe

The isolated Windows SDK tests use the approved image without a device, listening socket in the child or model mount. The only permitted model assets are six verified tokenizer and configuration files. The host uses loopback mTLS with disposable authentication. A test-only startup exchange and synthetic health marker prevent either side from starting a live worker. Run one test at a time with the resident slot empty.

```powershell
python -B -m tests.windows.probe_worker_pipe
if ($LASTEXITCODE) { throw 'Review the isolated cancellation case' }
python -B -m tests.windows.probe_worker_pipe --deadline
if ($LASTEXITCODE) { throw 'Review the isolated deadline case' }
python -B -m deploy.windows.resident status
```

The installed vLLM collector receives fixed token events. The fourth event sequence is held to simulate an outage. Expect 10 HTTP calls and four gateway dispatches per run. The host-only 6,144-token control is separate. One additional caller receives capacity refusal. Both disconnect and deadline cases must report a reconciliation hold, guest abort, zero trailing bytes and retired process. Both deliberately keep the route unavailable after a cancelled write. The host still needs independent retirement and turn reconciliation for a real worker. Never use these controls for GPU performance, K21 acceptance or paired evidence.

In a verified offline copy containing this test and both synthetic controls, use `python -B -m tests.windows.probe_worker_pipe --from-kit`. This path passed in a separate Git-free staging directory. The earlier `7fd2964` snapshot predates this test.

## Diagnostic retention and incident handling

`python -B -m deploy.windows.runtime_log` returns aggregate counts for the most recent 256 foreground operations. The supervisor writes structured JSON lines outside Git under the development store's `evidence` directory. Each row contains UTC time, one fixed action, one fixed outcome and integer duration in milliseconds. The canonical file is capped at 49,152 bytes. A byte lock excludes parallel writers. Each replacement is complete before it becomes visible. A damaged, redirected or busy log produces a fixed warning. The controller preserves the original command result. No credentials, command arguments, container IDs, payloads, URLs, client traces or raw exception strings are recorded. Docker log capture stays disabled. Runtime logs never constitute a qualification receipt.

| Outcome | Operator action |
|---|---|
| `prerequisites` or `restart_required` | Keep the same private evidence. Recheck the dependency queue and boot change. Never restart automatically. |
| `nvml_prestart_fault` or `oci_prestart_fault` | Stop the run. Check driver state and WSL2. Inspect private Docker VM diagnostics. No model was admitted by a failed prestart hook. |
| `driver_requirement` or `gpu_unavailable` | Confirm the pinned driver, platform, local engine and the exact single device assignment. No automatic upgrades or pulls. |
| `device_memory` or `pressure` | Withdraw readiness, stop generation, retain uncertain work and verify headroom before another run. |
| `timeout`, `interrupted`, `unavailable`, `docker_failed` or `failed` | Check the open worker receipt and immutable binding. Confirm process absence and device idle. Reconcile the original turn separately. Never replay an uncertain request. |

Use `python -B -m unittest discover -s tests/windows -p test_runtime_log.py` to check redaction, size and retention, exclusive writes and failure classification. To roll back retain the private file and run the prior reviewed controller. Never restore a log as evidence of application state.

## CUDA library preflight

Run the [model-free compatibility checks](compatibility.md#dependency-checks-inside-the-pinned-linux-amd64-image) one at a time after other lifecycle controls stop. The device probe uses the same dedicated compiler cache flags as the resident profile. The rest of the writable data, temporary storage and health flags remain non-executable. The startup checker rejects a missing isolation flag. The separate CPU lifecycle exercise now checks the real kernel mount flags, telemetry settings, readiness, EOF and scoped stop in the pinned image. The worker has no host path for compiled artifacts. Never reuse a compiled cache from another image or a writable model directory.

## Linux memory guard

The worker verifies the 12 GiB cgroup v2 limit, zero swap allowance and usage and zero OOM events. The Docker VM must report at least 14 GiB total and 6 GiB available on entry. A fresh reading is required between file checks, immediately before engine construction and around each job. During serving an independent asynchronous task reads the counters every 500 ms. The synchronous constructor remains bounded by Docker resource limits and host supervision. Samples cannot establish instantaneous peaks.

The private pipe reports only sample count, memory limit, peak charge, peak working memory and minimum Linux guest availability in MiB. The current charge includes file cache. The working estimate subtracts inactive file pages following the [Docker Linux convention](https://docs.docker.com/reference/cli/docker/container/stats/). A cache reading that overtakes the charge during collection gives no discount. Read [kernel counters](https://docs.kernel.org/admin-guide/cgroup-v2.html) by key. The pressure guard reserves 768 MiB inside the worker limit and 1024 MiB guest availability. These are provisional development margins.

A failed read, pressure, OOM event, replay or invalid summary withdraws the worker. Abort the active generation, reject late replies and inspect any open receipt before another start. Never replay a request to test recovery. Use the prior matched worker and supervisor together for rollback. No guest data appears in authenticated HTTP health responses or shared traces.

`python -B -m tests.windows.probe_compose_lifecycle` verified both normal EOF and a label-checked Docker stop in the pinned Linux AMD64 image with no GPU or model. In each run the test took two guest readings. Peak charged and working memory were 38/19 MiB and 14/14 MiB. Minimum VM availability was 14,515 and 14,497 MiB. These are small Python control processes. Model memory and joint K33 evidence remain unmeasured.

## Test the GPU limits and readiness without weights

On an idle, approved K19 machine with a verified Linux AMD64 runtime, `python -B -m tests.windows.probe_device_role --device` exercises the actual Compose GPU reservation in a disposable service. Use it when the container limits, mounts or runtime change. It needs neither a new qualification pair nor a production request. Keep the original restart evidence separate.

The probe validates the resident template and stages a test-only entry point, three support modules and one inert file in two read-only mounts. There is no network, published port, engine, model, server or service identity. Six CPUs, 384 PIDs, 12 GiB memory, zero swap allowance, private IPC, a 1 GiB shared-memory mount and one GPU are requested. The probe uses a shorter health interval. It checks the rendered configuration and running container before unlocking the device read. It exercises the same health program through initial failure, success and withdrawal. The guest checks native BF16 support and the pinned Torch and CUDA versions. It reads the vLLM package version without importing its engine. Peak sampled host memory includes unrelated work. A zero tensor count does not measure driver allocations.

On timeout, inspect the job before further device use. Automatic cleanup targets only the disposable control after checking its name, image, labels, network and immutable container ID. EOF is the normal exit. No worker receipt is written. Preserve any pending resident operation. The [first result](../../parallel/gpu/handoffs/K19.md#gpu-k19-repeat-004--compose-device-control) supplements the K19 restart test. Model admission still requires R08 and K21 checks.
