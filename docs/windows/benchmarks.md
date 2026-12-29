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
