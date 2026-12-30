# Synthetic chat load and interruption drills

K36 and R14 measure a development workload. This route has no Windows or Superset dependency. It uses real browser sessions, PostgreSQL, the API, LangGraph worker and the CPU inference simulator. A passing series gives no GPU or production capacity verdict.

## Run on the Mac

Use a clean reviewed checkout and the Python 3.12, Node, Chrome, Docker Desktop and private working directory prerequisites in [core setup](../deployment/core.md). The reviewed ARM64 release must be present locally. The launcher checks the release inputs and the immutable IDs for the Mac API, PostgreSQL and web builds before creating any service. It uses the same API build for migration, worker and mock, disables pulls and builds, and compares running image IDs. A stale local load tag cannot select a different reader. No model, real identities or persistent project volumes participate.

```sh
source .venv/bin/activate
node --test apps/web/scripts/host-cpu.test.mjs
python -B -m scripts.validation.load_fixture
python -B -m scripts.validation.load_browser
python -B -m scripts.validation.compose_load --users 1 5 10 20
python -B -m scripts.validation.compose_overload
```

Only the Python launcher sets the actual stage for a new, randomly named disposable project. Keep the overlay out of ordinary application startup. It requires local observation, synthetic development, mock inference and dashboards off. Each principal may analyze and read India sales only. A second seed or an ordinary login fails. Every stage discards only its own newly created resources. Do not run the fault drill against a persistent stack.

* The fixture check covers denial between owners. The browser control signs in 20 users, creates a second thread for each and submits no questions. Keep startup and login separate from the measured turns.
* Start with an idle host. Stop on low host memory, more than 128 MiB additional host swap, less than 20 GiB free disk, cgroup pressure beyond the guard, service restart, missing observations, a wrong answer or a target breach. Diagnose before rerunning. Use the same image and host limits across a series.
* Each Chrome context starts on an independent thread. Submit once from each prepared browser per wave. Verify T1 through T4, including unavailable months, rank order and the original cohort. Switch threads. Exclude product F and carry that selection to 2024 with the simulated model. Compare all visible cells. Check sign-out, private state and access separately. A failed setup can leave a planned wave unissued.
* The simple class covers T1 and the exclusion. Standard covers T2, T3, T4 and the simulated period change. Keep complex work separate. Strict nearest-rank p95 targets are below 5,000 and 15,000 ms respectively. The browser clock starts before Ask and ends at the answer and matching result table. It includes queuing, service, delivery and rendering. Component percentiles are independent and cannot be summed. Small stages expose maxima at p95.
* Match each issued request to its owner, server correlation, queue event, lease, operation and warehouse receipt. The API and worker supply bounded local stage observations. Count omissions, refusals, timeouts, unconfirmed admissions, failed waits and settled effects separately. A failed or incomplete stage never qualifies. The launcher stops before a larger stage on any failure.
* Private output under the generated run directory contains timings, counters, stages and per-run opaque references. The random comparison secret is discarded. Keep these files outside Git. Memory is the sum of each service's cgroup high-water mark, which can occur at different times. It excludes the host browser and VM. CPU is sampled between counters, with host and PostgreSQL statistics taken at wave boundaries. Warehouse temp deltas cover the measured intervals. Retain separate large-table and catalogue checks.
* The interruption drill queues 20, checks the refusal of a further submission, replays the first admitted request, rejects a foreign cancellation and cancels one owner's turn. A test-only control delay lets the launcher stop the disposable worker after a warehouse commit, before a public answer. A replacement must reconcile the original receipt after lease expiry. Reopen all accepted positions and verify the cancellation, 19 answers and an empty recovery queue. An uncertain write is never resubmitted by the harness.

Use the saved acceptance evidence and the [Mac handoff](../../parallel/mac/handoffs/K36.md) to compare releases. A live decision requires reviewed shared traces, including Windows GPU loss and recovery, matched identities and an agreed workload.

### Whole-host CPU

Measure the Mac separately from Linux cgroup statistics. Read Node's cumulative per-CPU millisecond counters on entry to each browser wave, at 250 ms intervals and just before reporting completion. Keep only relative times and aggregate busy and total deltas. Exclude initialization, inter-wave waits, staging and observer queries from this measure. Other programs can contribute while the wave is running. Do not attribute host time to a single service.

Each interval needs two fresh observations from the same wave. Combine a final interval shorter than 125 ms with its predecessor. Hold the result on missing samples, a CPU count change, stalled counters, large gaps, an incomplete boundary or more than 480 observations. Do not resubmit an admitted request for missing telemetry. The stage average is weighted by total observed ticks. The peak is the highest interval percentage. Neither metric determines admission or replaces the queue and service clocks.

## Recheck a complete series

The launcher prints an opaque local run name on the operator console. Keep it private. To compute a candidate digest, set `RUN` to that name in the same private workspace. For later reviews set `PIN` to the independently saved digest. Neither step starts a service.

```sh
python -B -m scripts.validation.load_report "$RUN" --require-host
python -B -m scripts.validation.load_report "$RUN" --require-host --expected-sha256 "$PIN"
```

For an older series without host samples, omit `--require-host` only when reviewing historical evidence. These records cannot demonstrate whole-host CPU coverage. The reviewer requires the 29 owner-only files for the whole four-stage series. It checks all 216 positions, distinct per-operation references, stage completeness, timing order, effect counts, sealed inputs and recomputed summaries. A candidate only establishes internal consistency. A trusted pin additionally detects replacement of the series. For partial stages keep the original observations and failed waits. Do not treat an incomplete stage as an empty successful one.

The worker-loss drill also captures the sole ready warehouse result before starting the replacement. It binds the owner and operation in memory, requires the same source and control result after settlement, and reports both the time to terminal status and the time through final owner and denial checks. A count alone cannot establish preservation.

The last observed wait of every successful browser caller must fit within its own wave. Check integer milliseconds after rounding, allowing equality. Retain overlong or unconfirmed observations in held evidence. A class with any invalid interval cannot qualify. The same clock rule applies when reading a sealed series, including the historical profile.
