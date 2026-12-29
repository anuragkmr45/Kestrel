# Windows inference measurements

## Reproduce the CPU transport control

```powershell
python -B -m deploy.windows.benchmark --stub --samples 1000
```

Use the native Windows helper with OpenSSL 3 to include host counters. The CPU fixture uses a one-use test issuer, verified client and server certificates, a random service bearer and per-call correlation IDs on IPv4 loopback. Each client opens a fresh TLS connection. Every request and complete result must match one of the four K05 controls. Clients operate in simultaneous waves, one request each and no automatic retry. Setup and the authorized readiness check precede the timing window. The transport limit is three seconds. The gate holds one active slot and up to 19 waiting calls. An invalid, late or incomplete response, a resource hold or a failed measurement stops further stages.

Durations include TLS, gateway admission, mock handling, return and client-side validation. Queue and service timings are independent samples from the gate. Percentiles use nearest rank, with at least 2, 20 and 100 measurements for p50, p95 and p99. Successful and failed latencies are separate. Failure and timeout percentages use all issued requests as denominator. The combined percentile is measured directly and cannot be reconstructed by adding separate percentiles.

## win-tls-stages-01 · Observed 2026-12-29

Windows 11 x64, native Python 3.14.6 standard library, OpenSSL 3.5.7 test identity utility. CPU fixtures only. No warehouse, web browser, LAN, model weights or GPU work. All four stages completed 1,000 of 1,000 exact fixture checks with zero errors or timeouts.

| Clients | p50 ms | p95 ms | p99 ms | Queue p95 ms | Service p95 ms | Peak waiting | Successful calls/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1.995 | 2.131 | 2.327 | 0.005 | 0.054 | 0 | 476.985 |
| 5 | 8.907 | 9.562 | 10.362 | 1.333 | 2.562 | 3 | 500.449 |
| 10 | 18.062 | 19.546 | 20.553 | 5.371 | 4.082 | 6 | 490.165 |
| 20 | 35.302 | 37.590 | 38.582 | 15.314 | 4.303 | 13 | 499.857 |

Nine whole-host observations per stage. Largest sample gap 287.271 ms. Sampled CPU peaks were 16.42%, 33.33%, 20.46% and 18.75% respectively. Maximum sampled host RAM in use was 11,845 MiB. Display workstation baseline was 289 MiB of VRAM in use and 0% GPU utilization. Shorter peaks may be missed. This is an isolated service control and provides no model throughput, accuracy, release capacity or full-chat latency measurement.

## Gated model measurements

K21 verifies a single authenticated request and its recovery path first. K36 needs the paired application prerequisites before staged model load. The `--live` option enforces those gates. Use the reviewed MAC-K21-002 input with the same client counts, one active generation and the 15-second worker ceiling. Never infer a production concurrency increase from a synthetic control.

Record the resident engine start and full supervisor startup separately. For a validated model response record input and generated token counts, time to first token, service time, gateway wait and engine queue. Prefill throughput divides prompt tokens by the measured first-token minus scheduling interval. Decode throughput divides tokens after the first by the observed first-to-last interval. Omit missing or zero intervals. Count invalid model output separately. Inspect the trace and both private ledgers after any interruption. Withdraw the service if the host has under 3 GiB of memory available, the GPU has under 2 GiB free or sampling is unreliable. Check the actual pressure and identify the constrained resource before tuning. Restart only after [reconciliation](model-service.md#stop-and-reconcile).

R14 separately needs complete paired chat traces including application, browser and warehouse queues, errors and throughput at each stage. Keep the two-session warehouse limit. D10's simple p95 under 5 seconds and standard p95 under 15 seconds are provisional full-chat targets. Classify complex requests separately. Require full traces for every accepted case before comparing targets. The CPU control above cannot be scored against them.

## Repeated from the Windows transfer

2026-12-29, source `c92b54f`. Ran `python -B -m deploy.windows.compose benchmark` from the verified private copy, twice. This table is the second run. The single active slot handled K05 deterministic fixtures over local mutual TLS. Each stage returned 100 of 100 validated responses and no failures or timeouts. Durations in ms.

| Clients | p50 | p95 | p99 | Queue p95 | Peak waiting |
|---:|---:|---:|---:|---:|---:|
| 1 | 1.848 | 1.956 | 2.043 | 0.006 | 0 |
| 5 | 7.757 | 8.460 | 9.513 | 0.504 | 4 |
| 10 | 14.712 | 16.948 | 17.823 | 1.655 | 9 |
| 20 | 29.007 | 34.104 | 34.696 | 4.101 | 19 |

Wall time including Compose was 2,508 ms. Each p99 uses only 100 observations. No hardware sampler ran inside this isolated job. No LAN, GPU inference, database, full-chat throughput or service level was measured. Keep the one-generation limit.

## Isolated outage control

Windows QA, 2026-12-29. Ran `python -B -m deploy.windows.compose outage` five times in the pinned Linux AMD64 checks container. Each run used 1, 5, 10 and 20 simultaneous loopback clients. Each stage began with one occupied slot, a full queue sized to the remaining clients and an additional overflow request. Tested shutdown of admission, termination of a dedicated CPU child process and simulated pressure withdrawal separately. No physical memory exhaustion or GPU interruption.

| Clients | Trials | Peak waiting | Median to withdraw (ms) | Median to replacement probe (ms) | Maximum to probe (ms) |
|---:|---:|---:|---:|---:|---:|
| 1 | 15 | 0 | 3.676 | 14.281 | 15.433 |
| 5 | 15 | 4 | 3.874 | 14.354 | 15.509 |
| 10 | 15 | 9 | 4.094 | 14.551 | 16.223 |
| 20 | 15 | 19 | 5.456 | 16.171 | 17.936 |

Across 60 trials, 600 unique request IDs were accounted for in memory. All 540 in-flight or waiting requests received 503. All 60 overflow requests received 429. One dispatch per trial, zero successful original replies and zero retries. The original child exited and a readiness probe returned 503 before retirement. A fresh process and gateway refused the old bearer, accepted the new one and executed no generation. Interrupted and pressure cases retained the uncertain state. These observations cannot settle a Mac reservation.

Times start at the injected event. Withdrawal includes waiting for responses, process exit, local ID checks, negative health and shutdown. Recovery ends at the successful authenticated probe of the fresh CPU process. Across the balanced sample the combined p50 and p95 were 4.056 and 5.954 ms to withdraw, 14.583 and 17.174 ms to the probe. No per-load p95 or overall p99 from this small set. No model initialization, database restore, GPU saturation, service availability target or R14 result.

A separate `compose benchmark` regression issued 100 successful synthetic calls per stage with zero timeouts or errors. End-to-end p50, p95 and p99 in milliseconds were 1.925/2.386/2.585, 7.966/9.234/9.708, 14.986/16.296/17.215 and 30.574/33.517/33.852 at the respective loads. The eight transport controls also passed. Keep one active generation.

## Lifetime sampling and load withdrawal

Use `python -B -m tests.windows.probe_startup_watch` on the Windows host. It checks the actual sampler over two consecutive intervals without loading a model or opening a port. The recorded control on 2026-12-29 returned 35 samples with a 304.954 ms maximum gap. Peaks were 12.42% host CPU, 10,285 MiB system RAM, 0% GPU utilization and 306 MiB VRAM. This reflects the whole workstation during that check.

Live smoke, pairing and staged measurements require a healthy host before preflight, before releasing the worker load frame and through teardown. Either a five-second sampling timeout or a longer inter-sample gap holds the route. Pressure during startup cancels the wait for acknowledgement. The supervisor closes the pipe and independently checks retirement. A forced stop or missing receipt still needs reconciliation.

One lifetime stream supplies all live stages. The first reading is a CPU delta baseline. Its earlier RAM, GPU and VRAM peaks stay out of the new interval. A reading that began before a stage and finished during it contributes only to lifetime safety and the next CPU delta. The stage report counts these separately as `excluded_crossing`. Only complete polls before the last response count toward `in_window_samples`. No fresh poll means no peak claim and `covered=false`. A gap over five seconds, pressure or an unhealthy counter also prevents acceptance. Draining and retirement cannot supply the missing sample.

For the fixed K36 transport control, each accepted generation needs the agreed 400 input tokens, validated output and measured queue, prefill and decode intervals. Any missing time leaves `engine_complete=false`. Successful HTTP replies alone cannot pass this measurement. Keep Linux worker memory cumulative since launch. On failure stop testing, retain the evidence and check worker absence before reverting the controller.

The revised Windows sampler control `win-stage-coverage-01` observed 13 and 20 complete readings over consecutive four- and six-second windows. The 35 lifetime samples included startup and shutdown. Maximum gap 304.985 ms. Peak CPU 14.97%, RAM in use 10,580 MiB, GPU utilization 0%, VRAM in use 306 MiB. These are aggregate host readings with no model loaded. In six isolated worker simulations, the good sample passed and five incomplete measurements held despite successful responses.

## Queue alerts and failed attempts

The local admission summary records overflows, timeouts, cancellations, dropped timing counts, wait and service distributions for failed admissions. At most 4,096 failed timings are retained. A failed timing covers admission up to the observed failure. Only a dispatched operation gets service time. A refusal before joining the queue has neither queue nor service time. Process exit and recovery are independent observations.

The development alert latches on an overflow, timeout or observed queue wait of at least 1000 ms. A queued request that times out never acquires a generation slot. When the queue is full, the authenticated `/ready` probe returns the same generic 503 as an unavailable service. A new generation beyond capacity returns 429. Keep the slot limit at one. Inspect admission, identity, pressure and lease evidence before resuming. No automated retry or scale-up.

### win-queue-alert-01 · Docker CPU loopback

Ran `python -B -m deploy.windows.compose benchmark` with 100 calls per stage. K05 synthetic authenticated calls, no warehouse, GPU or live proposals. Zero failures, timeouts or queue alerts. Whole-call and queue times are milliseconds.

| Clients | p50 | p95 | p99 | Queue p95 |
|---:|---:|---:|---:|---:|
| 1 | 1.882 | 1.987 | 2.028 | 0.007 |
| 5 | 7.822 | 9.156 | 9.540 | 0.500 |
| 10 | 15.040 | 16.527 | 17.421 | 1.972 |
| 20 | 29.066 | 31.702 | 32.444 | 4.199 |

Then `python -B -m deploy.windows.compose outage` raised twelve queue alerts and recorded twelve authenticated busy refusals. Across the four loads and three faults, 108 held requests got 503, 12 excess got 429. All 108 had wait timings, only the 12 dispatched had service timings. No successful answer or repeated dispatch. At 20 clients, failed wait p95 was 4.109 ms for shutdown, 4.765 ms for child loss and 3.871 ms for pressure, each from 20 samples. Do not apply percentiles to one active generation. The transport profile also passed all eight independent cases.

## Per-request reconciliation on 2026-12-29

`win-receipts-01` repeated `python -B -m deploy.windows.benchmark --stub --samples 300` on Windows and `python -B -m deploy.windows.compose benchmark` on Linux AMD64 with the revised collector. These are CPU K05 mutual TLS results in milliseconds. The readiness check has its own trace. Each stage matched one execution span to every issued request. All 1,600 calls succeeded. No dropped, duplicate, unexpected or missing spans. The measured peak was one running operation in every stage. The Windows control intentionally crosses the default 256-entry buffer at each stage.

| Runtime | Clients | Matched | p50 | p95 | p99 | Queue p95 | Service p95 | Peak waiting |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Windows | 1 | 300 | 1.973 | 2.081 | 2.226 | 0.005 | 0.056 | 0 |
| Windows | 5 | 300 | 8.845 | 9.463 | 10.108 | 1.332 | 2.548 | 3 |
| Windows | 10 | 300 | 17.656 | 18.81 | 19.289 | 5.277 | 4.026 | 6 |
| Windows | 20 | 300 | 35.677 | 39.291 | 40.828 | 15.452 | 4.391 | 13 |
| Compose | 1 | 100 | 1.881 | 2.011 | 2.066 | 0.006 | 0.068 | 0 |
| Compose | 5 | 100 | 7.743 | 8.352 | 9.629 | 0.527 | 0.286 | 4 |
| Compose | 10 | 100 | 15.063 | 15.982 | 16.686 | 1.941 | 0.379 | 9 |
| Compose | 20 | 100 | 29.421 | 32.757 | 33.464 | 4.41 | 0.375 | 19 |

Four whole-host observations per native stage. Maxima across stages were 16.87% CPU, 10,268 MiB RAM, 306 MiB GPU memory and 0% GPU utilization. The largest gap was 301.939 ms. Compose CPU jobs have no device or host sampler. These counters describe local operations through completion or cancellation. They cannot establish retirement on a separate device. No live model, warehouse or combined chat timing.

Keep only aggregate counts. An unmatched call, span eviction, extra dispatch, missing engine statistic or unfinished service operation invalidates the stage. Reconcile interrupted work before retrying. Preserve separate failure and deadline latency distributions. Keep production and full-chat evaluation independent.
