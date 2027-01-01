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

## K33 · Per-attempt observations and cleanup

Run `python -B -m tests.windows.probe_observations` at the checkout root. The test creates a disposable mutually authenticated loopback service, holds one synthetic call through its timeout and delays final cancellation. It does not open a private route or start a model.

The Windows observer is opt-in and lives only in the service process. A window holds at most 4,096 arrivals. A private qualification window uses 256. Every slot holds an arrival number, the trusted turn and route after authentication, timings and the four-field R03 span. It never retains request bodies, auth headers or responses. Invalid or incomplete headers cannot supply a trusted correlation. On overflow the service continues, increments the dropped count and holds the evidence. The observer never decides whether to retry.

1. Reconcile the complete R03 set against arrivals. Compare per-turn order, independently counted successful sends, pre-queue refusals, queue waits, service intervals, dispatches and local exits. The queue and service pairs must exactly match the gate records, including failures. An empty sample, substituted span, missing acknowledgement or lost observation cannot certify a measurement.
2. Distinguish busy readiness from an outage even though both return 503. Count authentication denials independently. A failed response after dispatch is not permission to resubmit. Waiting requests have no service time until dispatch. Measure local task exit separately from elapsed service at the caller deadline.
3. For cross-host checks compare with the trusted Mac attempt records in private. Windows arrival order cannot prove a Mac transport ordinal or whether a missing call was sent. A server-side success cannot prove a client parsed or accepted a reply. After a timeout, ambiguous response or termination keep the original reservation until reconciliation. Backend exit and a durable application decision require their own evidence, even when the Windows loop has gone idle.
4. On observation failure retain the existing ledger and stop the trial. Inspect local queue, R03 and retirement evidence. Correct the observer or return to the previous verified implementation before another authorized run. No automatic replay, admission change or increase in concurrency.

### win-observation-01 · 2026-12-29

Windows and offline Docker each observed seven terminal calls over two trusted turns plus an untrusted denial. One timeout, one capacity refusal, one busy and one withdrawn readiness probe, two successful health or readiness replies. No generation was visible. The service limit was 250 ms. On Windows the measured interval until failure was 260.032 ms and local operation exit took 307.758 ms from execution start. Docker measured 250.544 and 295.850 ms. The slot stayed occupied through cleanup. These single observations have no percentile claim.

The same checks ran on twelve Compose CPU outage trials. They distinguished 96 waiting failures, 12 running failures, 12 pre-queue capacity refusals and separate sets of 12 busy and 12 offline readiness probes. Eight outcomes required explicit child exit reconciliation. All twelve replacement probes passed without replay. Four 100-call CPU stages matched all spans at 1, 5, 10 and 20 clients. Local success p95 was 2.017, 8.818, 16.503 and 32.959 ms. One active operation throughout. No model speed, cross-host availability or D10 capacity claim.

## K36 · Docker worker interruption while the queue is full

Use `python -B -m tests.windows.probe_worker_outage` in a reviewed idle Windows checkout with the verified pinned image, original tokenizer and the agreed K21 data. The tool uses the existing CPU-only Compose test fixture. It will stop only a test child it created. Each instance must match the disposable name, run label, bound Docker ID, offline image and isolated profile. An occupied slot, pending resident record or identity mismatch holds the procedure. No live worker, model weights, volume removal or external endpoint. The child uses real vLLM SDK processing with synthetic events.

1. Require an authenticated known-good control and Docker health. Fill one generation and the remaining waiting slots. Check Docker withdrawal of health, a separate 429 overflow and a busy readiness denial.
2. Close the pipe at loads 1 and 10. Check both SDK aborts before a clean exit. At loads 5 and 20 send the scoped Docker stop to the test child. Its test-only process exits on termination with status 143. A memory kill cannot pass as that result.
3. Account for every client and every locally timed interval. Require all affected results unavailable. Require the post-failure readiness denial, transport closure, host hold and independent container exit before creating a replacement. On any discrepancy stop the sequence, inspect the private record and do not retry an uncertain turn.
4. Reject the previous bearer before a fresh authenticated readiness check and a distinct approved diagnostic. The four interrupted positions are never retried. The diagnostic uses the separate original control. Local retirement confirms only the disposable worker lifecycle.

### win-sdk-outage-01 · 2026-12-29 UTC

| Concurrent clients | Fault | Peak waiting | Unavailable | Exit | Withdrawal ms | Recovery ms |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Pipe closed | 0 | 1 | 0 | 2364.411 | 9769.321 |
| 5 | Docker stop | 4 | 5 | 143 | 1163.914 | 8578.594 |
| 10 | Pipe closed | 9 | 10 | 0 | 1785.833 | 9181.341 |
| 20 | Docker stop | 19 | 20 | 143 | 1165.080 | 8513.835 |

One observation per stage. The clock starts before the stop identity checks. Withdrawal ends after the responses, application drain, child exit and Docker absence check. Recovery includes staging the next disposable container, loading the tokenizer, rejecting the retired bearer and completing fresh authenticated health and diagnostic checks. The 20-client stage had a failed-call p95 of 1984.358 ms and a queue p95 of 1966.112 ms. Both include deliberate waiting for the fault. No p99, recovery percentile or comparison across fault types. This does not measure GPU saturation, real model reload, warehouse effects, full chat or production recovery.

## K36 · Mixed success and failure accounting

On 2026-12-29 UTC we ran `python -B -m deploy.windows.compose benchmark` and `python -B -m tests.windows.probe_mixed` in the offline Linux AMD64 Python 3.12 CPU environment. Both used mutual TLS on loopback with a fresh connection per call and one active operation. No GPU, application, warehouse or network transfer between hosts. Each row compares two independent synthetic tests.

| Clients | Clean p50 ms | Clean p95 ms | Clean p99 ms | Mixed p95 ms | Mixed p99 ms | Mixed queue p95 ms | Mixed service p95 ms | Peak waiting |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1.905 | 2.052 | 2.195 | 2.022 | 2.115 | 0.006 | 0.073 | 0 |
| 5 | 8.099 | 8.944 | 10.242 | 9.064 | 9.323 | 0.646 | 0.358 | 4 |
| 10 | 15.191 | 16.289 | 16.994 | 17.156 | 18.099 | 2.008 | 0.383 | 9 |
| 20 | 29.484 | 33.574 | 34.449 | 32.858 | 33.693 | 4.51 | 0.397 | 19 |

`win-mixed-01`. All 400 normal requests passed. Each independent fault trial planned 120 calls, withheld final review at dispatch 100, observed one safe 503 after 99 good replies, then left 20 unsent. Each trial recorded 100 client, queue, service and settlement intervals. Mixed percentiles include all 100 issued calls. Each successful subset contains only 99 samples, so it has no p99. Each failure subset has one sample and no percentile. No retry. No comparison to D10 full-chat targets.

For live or unsuccessful stages inspect `attempts` for all issued intervals, missing coverage, omitted calls, refusals, failed waits, failed dispatches and required reconciliation. Counts of omitted work cannot create zero-time observations. The successful CPU Compose format is unchanged. An uncorrelated error cannot establish a capacity refusal. A retired or unhealthy worker invalidates a stage even after good usage counters. The live launcher rechecks the committed K36 prerequisites and revision before increasing load. A later hold retains earlier measurements with the remaining client counts under `pending_users`. Inspect the gate and local worker before a new trial. Do not replay unresolved work.

## K36 · Independent callers in the final wave

MAC-K36-001 has six positions per user. Five use deterministic application paths. Only the final position needs a model probe followed by one analysis. Run `python -B -m tests.windows.probe_chat_stage` from the reviewed Windows checkout with an idle worker slot and the verified Docker artifacts. In a verified transfer containing this script use `--from-kit` for the same frozen control. Do not mix source revisions. No new route, model or database is needed.

One offline Linux AMD64 Compose worker uses the real tokenizer and iterator with simulated events, no GPU access and no weights. Windows measures authenticated loopback exchanges. Each stage uses distinct synthetic turn keys, admits the probes, then submits the analyses together. This barrier deliberately concentrates demand. The worker accepts only 36 such requests for this test and checks 400 input and 66 output tokens including the stop at the two boundaries. A failed or uncertain call stops the run. Verify shutdown before investigation. Never infer client receipt or a warehouse effect from local completion.

`win-wave-01` on 2026-12-29 UTC settled all 36 generation calls on one active slot. Caller times below cover the analysis transport. The health check is separate. Independent maxima and percentiles need not come from the same request.

| Clients | Transports | Peak waiting | Statistic | Queue ms | Service ms | Caller ms | Fresh host readings |
|---:|---:|---:|---|---:|---:|---:|---:|
| 1 | 2 | 0 | Max | 0.009 | 54.665 | 57.385 | 0 |
| 5 | 10 | 4 | Max | 13.682 | 5.746 | 25.458 | 0 |
| 10 | 20 | 8 | Max | 29.246 | 10.067 | 49.656 | 0 |
| 20 | 40 | 17 | p95 | 57.065 | 11.559 | 95.552 | 1 |

Caller p50 for 5, 10 and 20 clients was 19.023, 32.066 and 64.075 ms. No stage supports p99. The worker's cumulative peak charge was 2,486 MiB and working set 821 MiB under the 12 GiB cgroup cap. Only the last stage captured a host sample. That sample showed 306 MiB device memory in use, 0% GPU, 13,189 MiB system RAM in use and 11.56% CPU over the counter interval. The GPU was idle. Leave the other readings missing. Keep this separate from measured inference and D10 targets.

The local receipt comparison requires the trusted turn for each position, original runtime, probe ordinal one, analysis ordinal two and an observed end to each probe before its own analysis starts. Other owners may interleave. All 147 changed evidence variants held without another call. A lost reply retains its observed cost. A request known to be unsent contributes no latency sample. Full chat needs the original Mac positions, scope and effect checks, both observations, complete resource coverage and the interruption drill.

## Sustained authenticated CPU series

From Windows with the offline kit ready and Docker idle, run `python -B -m tests.windows.probe_chat_stage --sustained`. Use `--from-kit` as well for the reviewed Git-free control. The host drives one disposable, network-isolated Linux CPU worker with the pinned tokenizer and simulated SDK events. It opens one authenticated loopback listener per stage. No model, GPU allocation, peer traffic, dashboard or database. Keep the default single-wave check separate. No calls from a previous run are retried.

Each stage contains 200 distinct synthetic positions. Each caller completes a health probe followed by one analysis, with a barrier between groups. Order within an independent group is free. The local observer checks the original runtime, position, ordinal, settlement and timing coverage. The guest requires exactly 800 inputs at 400 tokens each and the host checks 66 returned tokens per input. Worker receipt, transport or resource failure holds the trial. A missing full CPU interval on a sustained run makes the command exit unsuccessfully after printing aggregate coverage. Do not smooth gaps with sleeps or post-stage readings.

`win-series-01` on 2026-12-29 UTC settled 800/800 analyses and matched all 1,600 authenticated transports, with one active slot. Zero observed errors, timeouts or retries. Values in each triple are p50 / p95 / p99 milliseconds, nearest rank among 200 individual observations. Caller latency is the analysis exchange only. It excludes the separate health exchange. The first stage includes first use of the simulated worker.

| Clients | Bursts | Peak waiting | Queue ms | Service ms | Caller ms | Caller max ms |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 200 | 0 | 0.005 / 0.006 / 0.009 | 3.677 / 4.402 / 5.185 | 5.893 / 6.816 / 7.550 | 61.477 |
| 5 | 40 | 4 | 6.727 / 13.461 / 14.041 | 3.662 / 5.766 / 6.227 | 18.227 / 25.601 / 26.668 | 27.583 |
| 10 | 20 | 8 | 16.500 / 29.215 / 29.874 | 3.639 / 10.191 / 10.725 | 33.504 / 49.434 / 50.520 | 51.235 |
| 20 | 10 | 17 | 38.225 / 58.172 / 60.923 | 3.584 / 12.215 / 13.313 | 65.376 / 96.171 / 99.065 | 99.657 |

| Clients | Stage ms | Fresh polls | Whole CPU intervals | Peak CPU % | Peak host RAM MiB |
|---:|---:|---:|---:|---:|---:|
| 1 | 1747.818 | 6 | 5 | 17.26 | 14,349 |
| 5 | 1434.478 | 5 | 4 | 16.50 | 14,367 |
| 10 | 1405.373 | 5 | 4 | 17.91 | 14,369 |
| 20 | 1394.828 | 4 | 3 | 10.47 | 14,366 |

All stages saw 306 MiB device memory in use and 0% GPU use at sample times. The guest cumulative peak charge was 788 MiB with a 767 MiB working estimate. These are process group measurements on this run. Previous observations remain separate. Polling is sampled and may miss transient peaks.

The first fresh poll can include CPU time from before the workload. The five-user peak using that delta was 19.79%. The within-stage peak was 16.50%. Use `in_window_peak_cpu_pct` with `full_cpu_intervals` for stage comparisons. A single fresh poll still records RAM and GPU readings. The gated live transport benchmark now requires at least one entire CPU interval per stage. This control establishes neither model capacity nor D10 application latency.

### Stage duration and host counter checks

`win-series-02` used the same `--sustained` command with the added duration and counter checks. Each group had one outstanding analysis per caller. A measured response longer than its entire group stops new work. The gated benchmark preserves existing outcomes, `attempts.outside_wave` and omitted calls. An inconsistent time cannot qualify even if the result itself matched.

For each pair of Windows [GetSystemTimes readings](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getsystemtimes), total ticks include idle. Require increasing host timestamps and plausible progression across the observed logical processor count. The provisional 50 ms aggregate tolerance covers counter granularity and read timing. Compare the timestamps of the host readings before the GPU subprocess. With unchanged hardware a sustained failure calls for a counter and clock review. Keep the original measurements and hold qualification.

Use `in_window_cpu_pct` for busy ticks divided by total ticks over complete intervals. The corresponding `in_window_cpu_span_ms` covers the first fresh host read through the last. It omits unsampled edges. A single point has zero measured span and no utilization. The earlier `peak_cpu_pct` remains a safety observation. Windows samples one stage with many short groups. Mac samples complete Chrome waves separately. Keep the source and units with each record.

On 2026-12-29 UTC all 800 simulated analysis positions settled across 270 groups. All 1,600 loopback exchanges matched. No timeout, replay, queue overflow or lost result. Each stage has 200 caller durations. Peak waiting was 17 with one active slot. The 20-client stage excluded one crossing poll.

| Clients | Groups | Caller p50 / p95 / p99 ms | Queue p95 ms | Service p95 ms | Stage ms | Sample span ms | Intervals | CPU busy / peak % | Host RAM peak MiB |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 200 | 5.805 / 6.478 / 6.673 | 0.006 | 4.183 | 1688.481 | 1475 | 5 | 11.15 / 13.49 | 14961 |
| 5 | 40 | 18.360 / 25.603 / 26.965 | 13.476 | 5.593 | 1437.002 | 1183 | 4 | 10.43 / 11.18 | 14971 |
| 10 | 20 | 34.290 / 49.167 / 50.765 | 28.692 | 10.133 | 1406.139 | 889 | 3 | 10.78 / 11.51 | 14986 |
| 20 | 10 | 66.234 / 96.298 / 99.379 | 58.686 | 12.167 | 1396.860 | 889 | 3 | 13.29 / 21.71 | 14991 |

The guest peak charge was 767 MiB. GPU readings showed 306 MiB used and 0% utilization. The simulated worker retired. There was no model, database, cross-machine traffic or application capacity measurement. Retain `win-series-01` as a separate trial.
