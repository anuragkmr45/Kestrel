# 07 · Hardware, capacity and offline commissioning

**Project Kestrel · Engineering design**  
**Accountable teams** Platform engineering owns placement and recovery. Inference engineering owns model qualification. The data team owns the warehouse workload and dashboard refresh envelope. Facilities validates power and cooling.

**Use the two available machines for the first working release.** The Mac handles application development, PostgreSQL 17 and the browser. Windows hosts one local inference model at a time. Get the synthetic chat path working first. Qualify the GPU path separately, then add Superset and test the complete conversation. Buying additional GPUs depends on a measured workload, quality gates and resilience requirements.

## 0. Two-machine pilot

The supplied inventory is a point-in-time observation. Recheck free resources immediately before staging the release. The reference run covered SQL. GPU and end-to-end measurements remain open.

| Machine | Observed configuration | First assignment |
|---|---|---|
| Mac mini | Apple M4, 10 CPU cores, 10 GPU cores, 16 GB unified memory, macOS 26.5.2 and roughly 40 GiB free. | Native arm64 Python 3.12 API, one worker, Next.js, browser and PostgreSQL 17. Separate databases and roles for application state and synthetic warehouse. Start with deterministic generator and BI fixtures. |
| Windows workstation | Ryzen 7 9700X, 8 CPU cores, 31.11 GiB reported RAM. About 327 GiB disk free of 464.79 GiB. WSL2 lists only Docker Desktop's managed distribution. | Use the Docker Desktop WSL2 backend for a pre-staged Linux container. Reserve disk here for the model store, image layers and later Superset integration. |
| Windows GPU | NVIDIA RTX 4000 Ada Generation. 20,475 MiB total and 20,186 MiB free at inventory. Driver 536.96. | Qualify one text-only vLLM server after the driver check. Leave display headroom. Desktop GPU memory and WSL system RAM are separate constraints. |

**Mac budget.** As a first tuning target, allow 1 GiB for local PostgreSQL, 2 GiB for API and worker and 3 GiB for UI and browser. Check memory pressure and swap during builds. Cap disposable project data at 10 GiB and protect 20 GiB free as a planning reserve. Keep CUDA image archives and model weights on Windows. The M4 shares its RAM with the desktop. Apple's community Metal runtime is a separate experiment from the primary CUDA contract. [vLLM Apple silicon support](https://docs.vllm.ai/en/stable/getting_started/installation/cpu/?device=apple)

**Windows budget.** Start with a single inference container. Verify the WSL guest limit as well as Windows memory pressure. A 50% guest limit would leave only about 15.6 GiB in the guest. If host memory permits, an 18–20 GiB guest envelope is an experiment for this box, leaving roughly 11–13 GiB to Windows. Measure startup peaks before running BI and inference together. Reserve up to 30 GiB for the two candidate repositories, 80 GiB for imported container layers and rollback images, 30 GiB for BI and service data and 40 GiB for transfer and extraction. That provisional 180 GiB envelope leaves about 147 GiB from the reported free space. Check actual artifact sizes, virtual disk growth and duplicated staging copies. [Microsoft WSL resource settings](https://learn.microsoft.com/windows/wsl/wsl-config)

### Gate A · GPU driver and WSL2 runtime

1. **Resolve the driver blocker first.** CUDA 13.x requires driver branch 580 or later for the standard minor-version compatibility path. The reported 536.96 falls below that floor. Have the Windows administrator qualify an approved current driver matching the pinned container, WSL kernel and exact CUDA runtime. The 580 floor alone cannot confirm that every PTX/JIT kernel is supported. Avoid assuming a CUDA 12.x label guarantees compatibility with this older driver. Keep the CPU fixture route available throughout. [NVIDIA compatibility table](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html) · [vLLM GPU installation](https://docs.vllm.ai/en/stable/getting_started/installation/gpu/)
2. **Use the existing Docker path.** Run Linux containers from the Windows Docker CLI with the WSL2 backend and GPU passthrough. The internal `docker-desktop` distribution belongs to Docker. A separate Ubuntu WSL distribution is optional for a native Linux developer shell. Use the Windows host NVIDIA driver for CUDA under WSL. Keep Linux display drivers out of WSL. [Docker WSL2 architecture](https://docs.docker.com/desktop/features/wsl/) · [Docker GPU support](https://docs.docker.com/desktop/features/gpu/) · [NVIDIA CUDA on WSL](https://docs.nvidia.com/cuda/wsl-user-guide/)
3. **Verify in the target image.** From the internally staged image, confirm that NVIDIA device discovery, a small GPU allocation, a BF16 matrix operation, structured decoding and a maximum-length request succeed. Record host and container driver visibility, CUDA runtime, GPU model, peak allocated memory, first-token time and completion. Stop if the model exceeds available memory or if the desktop becomes unstable. Driver changes alone do not qualify the service.

### Gate B · Model choice and context

| Order | Versioned artifact to approve | Qualification |
|---|---|---|
| 1 · First boot | [Qwen/Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) BF16. Repository about 9.34 GB at review. | Exercise structured plans and the 400 / 350 / 180 fixture. Check turn corrections, mandatory filters, result references and the unsupported-action path. |
| 2 · Larger trial | `RedHatAI/Qwen3.5-9B-FP8-dynamic`. Repository about 14 GB, including a 13.5 GB main tensor file. | Stop the 4B service first. Load the prequantized weights using the artifact's own metadata. Compare the same cases, latency and headroom. Keep the qualified route if this candidate fails. |
| 3 · Optional scale study | Dedicated native Linux GPU host. | Test the larger 16,384-token profile and high availability only if warranted. A single workstation provides no live replica failover. |

The RTX 4000 Ada supports compute capability 8.9, the vLLM FP8 hardware threshold. The Red Hat artifact quantizes selected transformer operators. File sizes differ from live allocations. Confirm the exact image supports its compressed tensors and kernels. Keep both model directories locally available and use only one in GPU memory. [NVIDIA GPU capabilities](https://developer.nvidia.com/cuda/gpus) · [RTX 4000 specifications](https://www.nvidia.com/en-us/products/workstations/rtx-4000/) · [vLLM FP8](https://docs.vllm.ai/en/stable/features/quantization/fp8/) · [Qwen 4B files](https://huggingface.co/Qwen/Qwen3.5-4B/tree/main) · [Red Hat model card](https://huggingface.co/RedHatAI/Qwen3.5-9B-FP8-dynamic) · [9B FP8 files](https://huggingface.co/RedHatAI/Qwen3.5-9B-FP8-dynamic/tree/main)

**Pilot settings for both models.** Use a maximum sequence length of 8,192 tokens, maximum rendered input of 6,144 tokens and at most 2,048 generated tokens including any reasoning. Allow one active sequence. Recount the full template and reserved output for each model. The development profile in [workflow.json](../contracts/workflow.json) allocates 1,450 tokens for instructions and state, 810 for history and summaries, 2,048 for schema, 800 for documentation, 536 for examples and 500 for result evidence. The API’s 8,000-character limit does not guarantee that the user text fits the model. Count the current message in the rendered budget before routing. Trim optional evidence first. If mandatory fields exceed the budget, narrow the request or ask for clarification.

Example process arguments **inside** the approved vLLM container follow. When an image already launches vLLM, pass only the remaining arguments. Mount the selected local revision read-only at `/models/selected`. Have the container runner disable network pulls, pass the GPU and publish the port only on host loopback behind the authenticated internal route. The first launch uses `--dtype bfloat16`. For the second launch use `--dtype auto` and verify the logged quantization method against the artifact.

```sh
vllm serve /models/selected --host 0.0.0.0 --port 8000 \
  --dtype bfloat16 --language-model-only --reasoning-parser qwen3 \
  --max-model-len 8192 --max-num-seqs 1 --gpu-memory-utilization 0.80
```

The 0.80 starting fraction represents about 16,380 MiB of the card. Reconcile actual startup memory, KV capacity and free space against the pinned engine's allocator behavior. Test short prompts before the full 6,144 / 2,048 boundary. If the larger model fails, revert to the last qualified model and preserve committed state. Automatic switching under load requires a separate healthy pool. [vLLM serving flags](https://docs.vllm.ai/en/stable/cli/serve/) · [vLLM memory management](https://docs.vllm.ai/en/stable/configuration/optimization/)

### Gate C · Integrated pilot

Keep the browser on the Mac application origin. Route the server-side inference adapter to Windows through an authenticated internal proxy or an approved private tunnel. The loopback address on each host refers to that host. Verify that both the browser and Superset server can reach the required internal services with the right identity.

Run Superset on Windows after measuring model residency. Use the existing PostgreSQL 17 server with an independent metadata database or a dedicated local PostgreSQL 17 service for BI. Provide restricted access to the synthetic warehouse from Superset. If memory is constrained, qualify dashboard rendering with fixture inference first. A successful pilot requires one simultaneous end-to-end run with live inference and Superset. If that cannot fit, move the BI service to a shared internal VM and repeat. Evaluate failover using synthetic faults on this pair. Reserve the sustained domain-loss gate for the HA environment.

### Development load sequence

Start with one user and increase to 5, 10 and 20. Keep two warehouse sessions and one active generation across the entire pilot. Bound the waiting queue, preserve the turn deadline, and record rejected work. Separate browser wait, warehouse queue, generation queue and execution. Measure peak worker memory, database temporary writes and GPU memory under combined load. Stop increasing concurrency on memory pressure, excessive queue age or correctness drift.

Increase one dimension at a time. Start with the million-row comparison, then test TPC-DS SF10 after estimating PostgreSQL import, index and temporary space. Move to SF30, SF100 or SF300 only on adequately provisioned hosts. Use monthly taxi facts for growth and BIRD or a metadata-only catalogue of 10,000 tables and 500,000 columns for retrieval. These are proposed test targets. Size each dataset independently of model tokens. [PostgreSQL memory settings](https://www.postgresql.org/docs/17/runtime-config-resource.html)

## 1. Inputs for infrastructure sign-off

| Decision | Required input | How it changes sizing |
|---|---|---|
| Peak workload | Active users, turns per minute, simultaneous refreshes, burst duration, p50/p95/p99 rendered tokens and generated tokens per task | Drives concurrent requests, prefill load, decode load and warehouse queue depth. Count all generation passes including planning and repair. |
| Inference | Exact weights, tokenizer, precision, template, parser, model limit, measured per-task acceptance rate | Determines which pool can serve each operation. Benchmark each change, including quantization. |
| Site | Supported server and GPU inventory, drivers, PCIe slots, cards per host, racks, shared power, switch and storage dependencies | Determines the largest correlated failure. Map each replica to the infrastructure it actually shares. |
| Data | Database engine, physical scans, workload management, snapshots, scheduled refreshes and usable result retention | Warehouse scaling is independent of GPU count. Size dashboard tile fan-out explicitly. |
| Recovery | Permitted data-loss window, restoration deadline, critical actions and scope of a site loss | Distinguishes live high availability from recovery at a separate, equally isolated location. |

Measure **turns** at the application, **generation calls** at the gateway, **tokens** at the model and **queries** at the warehouse. One user turn can create zero or several of each. Use peak intervals from internal traces or a staged employee pilot. Size disk with actual daily totals, independently from a short peak.

## 2. Proposed development and deployment profiles

The following optional profiles give headroom for dedicated lab and production environments. The two-machine plan above can proceed first. Procure against measured service levels and the site's approved server list. RAM and disk are per host unless labeled shared. CPU counts refer to allocatable vCPUs. Confirm CPU architecture, clock, memory bandwidth and resource isolation when comparing hardware.

| Stage | Starting compute and storage | Accelerator and network | What this environment proves |
|---|---|---|---|
| Dedicated development VM | 8 vCPU, 32 GiB RAM, 200 GiB free SSD for extra build and service headroom. | CPU only, loopback connections | API, reducer, SQL fixtures, retry semantics, fake model and BI adapter. Use a remote internal integration stack for heavy services. |
| Shared integration | One 16 vCPU, 64 GiB RAM host with 500 GiB SSD for the application, synthetic warehouse, PostgreSQL, Superset and local telemetry. | 1–10 GbE. Optional separate inference host. | Two user roles, catalogue build, dashboard lifecycle, traces, simulated delays and interrupted responses. No HA claim. |
| Small model lab | One Linux server, 16 vCPU, 128 GiB RAM, 1 TiB usable NVMe. | One L40S-class 48 GB GPU, 10 GbE. | Evaluate the 9B model, embeddings and guard models in separate runs. A CPU-only retrieval benchmark can start earlier. |
| Optional large-model lab | One Linux GPU server, 32 vCPU, 256 GiB RAM, 2 TiB usable NVMe. Separate 24 vCPU, 96 GiB RAM application/BI VM and 16 vCPU, 64 GiB RAM PostgreSQL VM with 1 TiB fast storage. | One H200 NVL-class 141 GB GPU, 25 GbE. Existing warehouse, local object store and identity services. | Test the 35B BF16 model, workload traces and offline cold starts. Borrow a second independent GPU host before testing real failover. |
| HA qualification | Use the service layout below. Match site production failure boundaries during the drill. | Example generation placement spans three independent racks. | Sustained accepted workload, failover, model rollback, BI reconciliation, database restore and disconnected operations. |

Do not purchase both GPU classes solely from this table. A shared pilot box can test the smaller model in a separate run. Use identical weights and the same serving configuration across primary replicas. A second model family needs independent qualification and available capacity.

### HA reference layout

| Pool | Initial placement for testing | Capacity check |
|---|---|---|
| Application, gateway and workers | 3 nodes, each 16 vCPU, 64 GiB RAM and 500 GiB SSD. Distribute each service across all three. Reserve resources for chat and cap background jobs. | Drain one node while reconnecting event streams. Verify no duplicate effects, exhausted connections or unbounded queue growth. |
| BI web, refresh and rendering | 3 nodes, each 16 vCPU, 64 GiB RAM and 500 GiB SSD. Use a shared BI metadata database. Allocate a broker and workers if asynchronous features require them. | Test distinct viewers, refresh storms, dashboards with many tiles and correct cache scoping. |
| PostgreSQL 17 | 3 nodes, each 16 vCPU, 128 GiB RAM and 2 TiB usable replicated-host storage, one per domain. Use separate database roles and logical databases for the app, BI and tracking. | Measure commits, WAL growth, lag and index operations after a primary loss. Fencing and a quorum-based failover controller are prerequisites for automated promotion. |
| Retrieval | Initially 3 CPU nodes, each 16 vCPU, 64 GiB RAM and 500 GiB SSD. PostgreSQL supplies catalogue search. Add a separate vector service only after the Mirabase comparison. | Benchmark concurrent embedding, retrieval and reranking. If latency requires acceleration, repeat sizing for a separate accelerator pool. |
| Generation | Per host, 32 vCPU, 256 GiB RAM, 2 TiB NVMe, one qualified GPU. The synthetic example below uses 5 hosts placed 2/2/1. | Remove the two-host rack at peak. A tensor-parallel model split across two cards counts as one serving replica. Keep such groups within one failure domain. |
| Observability and artifacts | Existing internal monitoring and object storage preferred. For a lab trial reserve two collectors, each 4 vCPU and 16 GiB, plus storage sized to retained traces and releases. | Prove that model boot, artifact verification, telemetry and restoration work with external access denied. Size production telemetry stores separately. |

This layout assumes internal orchestration, DNS, time, identity, certificates, secrets, registry, object storage and warehouse services can also withstand the specified domain loss. If any is single-site or single-host, document that constraint before sign-off. Validate every placement against actual power feeds and switches. Kubernetes topology spread rules require accurate domain labels and available node capacity. [Kubernetes topology spread](https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/)

## 3. GPU fit, interconnect and power

The reference cards are examples with published specifications. NVIDIA lists 48 GB GDDR6 and 350 W maximum board power for L40S. H200 NVL is the PCIe variant with 141 GB and configurable TDP up to 600 W. Verify the chassis supports the selected board, firmware, cooling, slot width and power limits. [NVIDIA L40S](https://www.nvidia.com/en-us/data-center/l40s/) · [NVIDIA H200](https://www.nvidia.com/en-us/data-center/h200/)

| Candidate | Approximate resident weight payload | What to measure before use |
|---|---:|---|
| Qwen3.5-9B, BF16 | 9 billion × 2 bytes = 18 GB, about 16.76 GiB | Chat template fidelity, structured-plan validity, latency and usable concurrent context. |
| Qwen3.6-35B-A3B, BF16 | 35 billion × 2 bytes = 70 GB, about 65.19 GiB | Include all experts in memory sizing, even though about 3 billion parameters activate per token. |
| Same 35B at 1 nominal byte per parameter | 35 GB, about 32.60 GiB before scaling metadata and unquantized layers | Test only with supported quantization kernels and an approved artifact. Repeat all precision-sensitive evaluations. |

The parameter counts are rounded. Inspect actual tensor files and runtime allocations. The L40S example cannot hold 70 GB of resident weights on one card. A higher-memory card, verified quantization or a multi-card group changes the fit and throughput. [Qwen3.5-9B model card](https://huggingface.co/Qwen/Qwen3.5-9B) · [Qwen3.6-35B-A3B model card](https://huggingface.co/Qwen/Qwen3.6-35B-A3B)

**Native Linux scale study.** Use the following larger profile only on a qualified host. Start with a 16,384-token model limit. Reserve 10,000 input tokens including the fully rendered chat template, 4,000 output tokens including reasoning where applicable, and 2,384 spare tokens. Recount each attempt with its own tokenizer. This is a per-request maximum. Smaller task-specific output limits protect normal latency. At startup record GPU memory after weights, graph capture, runtime buffers, hybrid attention state and KV-cache allocation. Verify simultaneous worst-case requests under load. A simple dense-attention formula can misestimate hybrid models. [vLLM optimization guide](https://docs.vllm.ai/en/stable/configuration/optimization/)

**Power envelope.** Five single-card H200 NVL hosts imply 3.0 kW in GPU board TDP at the cited maximum. If each host consumes another 400 W for its CPU, fans, memory and storage, a planning illustration yields 5.0 kW IT input. A provisional 25% capacity margin yields 6.25 kW for those hosts alone. Facilities must replace the assumed host cost with vendor power data and measured wall draw and check both normal and feed-loss operation. Add CPU nodes, storage, switches and cooling separately.

**Network envelope.** Start with redundant 25 GbE paths for serving and storage nodes on independent switches. One 70 GB cold model read at an effective 1 GB/s takes at least 70 seconds before loading and warm-up. Five hosts sharing the same 1 GB/s source take at least 350 seconds in aggregate. Pre-stage the active and previous model on each host. Keep tensor parallelism on a supported local interconnect where possible. A multi-node design requires a separate collective-bandwidth and tail-latency test.

## 4. Sizing the inference pool

Run the following from the package root with Python 3.10 or newer. Both checks use only the standard library.

```sh
python3 checks/capacity.py --self-test
python3 checks/capacity.py examples/capacity.json
```

Make a private copy of the supplied JSON before editing it. The self-test uses the original example. Exit 0 means the assumed rate fits after losing any single listed domain. Exit 1 indicates a capacity shortfall. Exit 2 indicates invalid input. A rate fit does not certify model correctness, memory fit or end-to-end latency.

### Synthetic, homogeneous generation pool

| Route | Fraction of turns | Generation calls per turn | Input / output tokens per call |
|---|---:|---:|---:|
| Direct catalogue or state edit | 25% | 0 | 0 / 0 |
| Standard | 50% | 1 | 4,400 / 128 |
| Complex | 25% | 2 | 7,200 / 256 |

1. Peak turns per second = 120 active users ÷ 60 seconds between turns × 1.6 burst multiplier = **3.2**.
2. Weighted generation calls per turn = 0.25 × 0 + 0.50 × 1 + 0.25 × 2 = **1.0**.
3. Allow 25% extra calls for repairs and retries. Design arrival rate = 3.2 × 1.0 × 1.25 = **4.0 calls/s**. Replace the extra-call factor with measured amplification. If recorded calls already include retries, set it to 1.
4. The same mix implies **23,200 input tokens/s and 768 output tokens/s**. These rates must be sustained together. Profile the long tail separately, including full 10,000-token inputs. A single headline output-token rate cannot prove the prompt load fits.
5. Substitute an assumed qualified rate of 2.5 calls/s per replica. At 70% target load, one replica contributes **1.75 calls/s**. Minimum healthy count is the ceiling of 4 ÷ 1.75 = **3**. This is a workload assumption carried forward from the system design, not an H200 performance claim.
6. Five replicas across racks A/B/C as 2/2/1 leave three or four serving after a rack loss. Worst-case planned capacity is 5.25 calls/s, with 1.25 calls/s spare. The same five split 3/2 leave only two after loss of A, which yields 3.5 calls/s and fails.

| Measured qualifying calls/s per replica | Healthy replicas at 70% | Minimum installed with three balanced racks, surviving one rack loss |
|---:|---:|---:|
| 1.0 | 6 | 9, placed 3/3/3 |
| 2.5 | 3 | 5, placed 2/2/1 |
| 4.0 | 2 | 3, placed 1/1/1 |

For each scenario, subtract **every** replica in the lost domain. With independent, equally capable groups the surviving rate equals (installed count − largest domain count) × qualified rate × target load. For heterogeneous throughput, sum measured surviving group rates separately. Re-run with host, rack, switch or maintenance groups that represent real correlated losses. A single run models one nonoverlapping domain partition and one homogeneous pool.

**Pool isolation.** For a separate classifier, judge, embedding, guard or fallback pool, identify calls that actually reach it. Set other routes to zero calls. For fallback, replay its normal traffic plus the displaced eligible work. Keep the retry and deadline policy in that replay. Where a GPU serves several models simultaneously, measure the combined workload. Avoid adding independent peak rates for models sharing the same memory and compute.

**Backend pressure.** At 3.2 turns/s, if 75% launch one SQL job, chat creates 2.4 jobs/s. A refresh burst of 30 viewers × 6 tiles over 30 seconds can add 6 queries/s without cache reuse. At 3 seconds mean service time, the combined 8.4 queries/s requires about 25.2 simultaneous executing slots in steady state. Validate against actual query classes and scheduled workloads. Bound BI refresh concurrency, stagger refreshes, cache only within authorized scope and reserve warehouse capacity for interactive work.

### State and storage

The example stores 30,000 turns/day for 60 days at 48 KiB per turn. Multiply by 2 for table and index overhead, divide by 0.70 to retain 30% free, then round up to **236 GiB per database copy**. Three such copies require at least 708 GiB for this state allocation. Replace the factors with actual relation and index growth under representative update and vacuum activity. Add WAL, temporal snapshots, catalogue, BI metadata, maintenance space, backups, logs, models and result storage separately.

| Store | Sizing calculation | Placement rule |
|---|---|---|
| Metadata vectors | 1 million vectors × 1,024 float32 values × 4 bytes = about 3.81 GiB raw per revision. Measure index and metadata overhead. | Keep room for parallel old and new encoders during a migration. Reapply all withdrawals on rollback. |
| Result snapshots | Mean retained result bytes × results/day × retention days × redundancy multiplier. | Keep large results in the warehouse or authorized object store. A thread stores an expiring handle. |
| Model artifacts | Actual bytes for active and rollback revisions, runtimes, tokenizers and build caches, plus temporary staging space. | Pre-stage on local NVMe. Keep a verified internal source copy in a separate failure domain. |
| Recovery copies | Base recovery image + archived WAL at measured peak generation rate × retention + spare restore space. | Rehearse a clean restore to an independent target. Test read and restore speed with the actual retention policy. |

## 5. Native Linux scale qualification

Section 0 is the two-machine pilot. The commands below are starting templates for an optional dedicated, isolated Linux benchmark host with sufficient memory for the 35B model. Use the exact pinned hardware, driver, CUDA and vLLM build selected for the release. Confirm every flag against its local help. Model files and tokenizer must already exist at the example path. Start with a single isolated device and no other inference processes. A first run on a single card is a fit experiment.

```sh
vllm serve /srv/kestrel/models/qwen36-35b-bf16 \
  --host 127.0.0.1 --port 8000 \
  --dtype bfloat16 --tensor-parallel-size 1 \
  --max-model-len 16384 --max-num-seqs 8 \
  --language-model-only --reasoning-parser qwen3
```

In a second local shell run a synthetic **transport and kernel test**. The endpoint below is the local completions endpoint. The production plan contract requires a separate structured-chat replay.

```sh
vllm bench serve --backend openai \
  --base-url http://127.0.0.1:8000 --endpoint /v1/completions \
  --model /srv/kestrel/models/qwen36-35b-bf16 \
  --dataset-name random --random-input-len 4400 \
  --random-output-len 128 --ignore-eos \
  --request-rate 1 --num-prompts 120 \
  --metric-percentiles 50,95,99 --save-result
```

The concurrency limit of eight is an initial guard for the lab. Inspect achieved traffic, queue growth and cache capacity before raising it. Recheck parser and model support with a real typed-plan request. A random text run has no business accuracy signal. [vLLM serving options](https://docs.vllm.ai/en/stable/cli/serve/) · [Benchmark CLI](https://docs.vllm.ai/en/stable/cli/bench/serve/)

| Test | Procedure | Evidence required |
|---|---|---|
| Cold and warm start | Boot with empty runtime caches and local artifacts. Send a valid plan including one supported metric. Restart with warmed caches. | Time to first valid plan, peak RAM, card memory, tokenizer fidelity, zero attempted external traffic. Readiness requires the valid plan. |
| Mixed traffic | Drive a fixed arrival rate independent of response completion. Start at 0.25 calls/s per replica and double until a gate fails. Narrow the boundary between the last pass and first failure. Test standard, complex, maximum-length and real conversation sessions. | Record offered and completed rate, timeouts, input and output distributions, queue age, TTFT, output token latency, preemptions and GPU faults. |
| Qualification | After warm-up, hold each proposed passing rate at least 30 minutes and repeat three times. Include at least 1,000 calls per run, extending low-rate runs. Keep caching and authorization behavior representative. | Use the lowest sustainable qualifying rate across the three trials. Reject persistent backlog, OOM, dropped work or a breach of approved correctness and latency gates. |
| Integrated peak | Replay through the chatbot, retrieval, warehouse and BI path with realistic simultaneous dashboard requests. | Measure end-to-end p95 directly. Pilot Q6 targets are under 5 s for simple lookups and 15 s for standard interactive analysis. Report asynchronous dashboard completion separately. |
| Fault injection | In staging, remove the largest serving domain after warm-up, hold peak traffic for 30 minutes, restore it, then repeat during a dashboard write. | Q7 requires the remaining pool to sustain the target. Exactly one terminal outcome per accepted operation, no duplicate dashboard and no weakened checks. |
| Soak | Run a full work cycle including a reindex, backup, refresh burst and canary drain. | Track missed deadlines by workload, thermal throttling, memory growth, WAL backlog, disk growth and callback errors. |

Capture every configuration digest, test input revision, per-role accuracy and failure in the local evaluation system. A successful HTTP status with malformed JSON is a failed plan. Monitor hardware with DCGM and serving with vLLM. Keep raw prompts, values and hidden reasoning out of infrastructure metrics. [NVIDIA DCGM](https://docs.nvidia.com/datacenter/cloud-native/gpu-telemetry/latest/dcgm-exporter.html) · [vLLM engine metrics](https://docs.vllm.ai/en/stable/design/metrics/)

## 6. Disconnected installation and rollback

1. **Freeze a release manifest.** Record a digest, origin, license, supported host profile and owner for each container, driver, Python wheel, JS package, model shard, tokenizer, parser, browser runtime, chart plugin, font, map asset and migration. Include the current and prior compatible artifacts, local verification roots and local model evaluation fixtures. Review kernels or build tools that might fetch dependencies during first use.
2. **Transfer and verify.** Move the approved bundle through the organization's offline process. Verify artifacts against trusted local material before publishing them into the internal image registry, package mirrors and model store. Quarantine mismatches. Pin exact model and container revisions.
3. **Stage dependencies.** Resolve internal DNS, time, TLS, identity and registry services. Install PostgreSQL, object storage, telemetry, warehouse adapters and Superset metadata support before enabling generation. Exercise schema migrations against a restored copy. Use independently restorable volumes.
4. **Bring up services.** Load local model files, validate the rendered token budget and run a known structured plan. Test retrieval under each role, then enable the API, workers and chatbot. Allow private dashboard creation only after the chart and refresh rights checks pass.
5. **Test the boundary.** On a fresh host with empty caches, deny outbound routes and inspect denied DNS, HTTP and browser events. Trigger first request, document ingestion, reranking, evaluation, cold dashboard render and restart. Treat attempted external calls as a failed Q5 check even when blocked. Record the manifest and captured evidence.
6. **Roll back.** Drain new work, reconcile in-flight side effects and restore the prior compatible manifest, prompt, parser, eligibility table and encoder/index pair. Replay a committed thread and refresh a draft. Protect revocations throughout. A database restore is reserved for an explicit data recovery plan and requires reconciling every uncertain effect.

Per-service configuration examples for builds that support these switches follow. Configure all callbacks, model endpoints, authentication discovery, license checks and evaluation judges locally. Omit optional services from the bundle unless selected. Replace the example hostname before use.

```text
HF_HUB_OFFLINE=1
HF_HUB_DISABLE_TELEMETRY=1
VLLM_NO_USAGE_STATS=1
MLFLOW_DISABLE_TELEMETRY=true
LITELLM_OFFLINE_MODE=true
MIRABASE_API_URL=https://memory.internal.example
```

The Mirabase CLI and SDK can default to a cloud address. Verify bootstrap behavior separately from the running service. Confirm that the model configuration and embedding download paths also point to local artifacts. [Mirabase deployment](https://github.com/mirabase/mirabase/blob/v0.12.0/docs/self-hosting.md) · [Hub offline settings](https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables) · [vLLM usage controls](https://docs.vllm.ai/en/stable/api/vllm/usage/usage_lib/) · [MLflow telemetry](https://mlflow.org/docs/latest/community/usage-tracking/) · [LiteLLM offline mode](https://docs.litellm.ai/docs/proxy/outbound_requests)

## 7. Recovery and acceptance

| Event | Required recovery | Gate before resuming traffic |
|---|---|---|
| Slow or unreachable model | Respect the original turn deadline and fence the old attempt. Prefer another healthy equivalent replica. Recompile context for a distinct qualified fallback. | At most two transport attempts per stage. If required evidence cannot fit, preserve the turn and ask the user to narrow the request or wait. |
| Repeated transient errors | Trial breaker opens after three consecutive transient faults. Send one probe after 30 seconds, then require consecutive valid probes before increasing weight. | Readiness requires a valid scoped plan, available queue capacity and current model revision. Denials and invalid arguments stay outside transport retries. |
| PostgreSQL primary lost | Fence the old primary. Promote through one failover controller. Recheck active leases and process pending outcomes by operation key. | Verify the last committed version and effect ledger. If durability is uncertain, hold affected writes until external reconciliation completes. |
| Vector index unavailable | Continue approved deterministic lookups. Rebuild from an authorized snapshot with the matching query encoder. | Check evidence versions, deleted records, visibility and retrieval recall before switching the index alias. |
| Entire site unavailable | Recover to a pre-authorized disconnected location from a standby or verified backups. Restore access policy and dependencies before users reconnect. | Proposed state RTO 30 minutes and RPO 5 minutes require a real rehearsal. Verify that the latest revocations remain effective. |

**Durable side effects.** Coordinate primary fencing and synchronous commits for the action ledger across independent domains when the site requires no loss of acknowledged writes. Hold new writes when the required durability cannot be achieved. A remote chart creation and local commit remain separate operations. Compare all uncertain records against actual warehouse job IDs and Superset objects before resubmission, even with synchronous database replication. [PostgreSQL 17 standby replication](https://www.postgresql.org/docs/17/warm-standby.html)

**Restoration math.** Measure recovery time from outage detection to the first verified service transaction. A 1 TiB data image at 500 MiB/s takes about 35 minutes to copy alone. Allowing 20 of the 30 minutes for copying would require at least 874 MiB/s effective throughput before replay and validation. Prefer a pre-positioned standby if restore cannot meet the target. Measure the recovery point against the latest recoverable transaction using periodic markers. Include archive lag, retained logs, BI state and object versions. A schedule by itself is insufficient evidence. [PostgreSQL 17 point-in-time recovery](https://www.postgresql.org/docs/17/continuous-archiving.html)

### Evidence to attach to the release review

- **K35 / Q8.** Signed artifact inventory, tested boot settings, packet or proxy audit summary, file restoration checks, measured RTO/RPO and a rollback record.
- **K36 and K40 / Q6-Q7.** Original workload distribution, benchmark digests, per-pool JSON input and output, worst-domain placement table, latency distributions, GPU and warehouse saturation charts, cancellation and duplicate-write checks.
- **K37 and K41 / Q1-Q8.** Agreed latency and correctness thresholds for each model and fallback, remaining risks, operating owner, and a capacity review trigger whenever the model, cache configuration, average context, task mix or serving topology changes.

## Development checks

R05 verifies the offline kit. Refresh the manifest at K21 and K27 and recheck it at K35. R14 compares complete chat traces at 1, 5, 10 and 20 users, starting with two warehouse sessions and one active generation. R15 documents the missing failure evidence. K40 requires independent infrastructure.
