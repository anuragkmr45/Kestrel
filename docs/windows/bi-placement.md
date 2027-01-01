# K27 · Decide whether to test Superset on Windows

Run from the reviewed Windows checkout on `dev/gpu`. These checks read the [host inventory](../../deploy/windows/Get-KestrelHost.ps1) and [candidate profile](../../deploy/windows/bi-images.json). They do not start Docker Desktop, a GPU workload or a BI service. No database connection, download, grant or credential is needed.

```powershell
python -B -m deploy.windows.pilot_gates K27
.\deploy\windows\Get-KestrelHost.ps1 | python -B -m deploy.windows.bi_preflight
python -B -m unittest discover -s tests/windows -p test_bi_preflight.py
```

An inventory alone returns exit 1 and a hold. Exit 2 indicates invalid, stale or unavailable evidence. Only exit 0 identifies a **candidate for a simultaneous test**. Every report has `qualified=false`. A fit estimate cannot confirm memory pressure, correct access controls or end-to-end success.

## Observe resource use

Use `python -B -m deploy.windows.bi_sample --seconds 10` during a reviewed window. The utility samples for 1 to 300 seconds on Windows and the local Docker Desktop WSL2 engine. It starts one disposable non-root observer in the pinned K12 Python base image. It has no network, mounts, GPU access, secrets or image pulls. The Windows process queries the local driver. No model, BI service, installer or recurring job starts. Aggregate numbers go to stdout. No sample file is written.

The observer records the Windows minimum available physical memory from [GlobalMemoryStatusEx](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-globalmemorystatusex) and uses the idle fraction of kernel plus user ticks from [GetSystemTimes](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getsystemtimes). The kernel count includes idle time. Guest counters come from [Linux procfs](https://docs.kernel.org/filesystems/proc.html). Count all guest memory outside MemFree as used, including reclaimable cache, to avoid overstating headroom. Count only idle ticks as spare CPU. Use the smaller observed spare CPU across both systems. The observer itself and unrelated processes contribute to usage. GPU values are device-wide. Never infer the loaded model from memory use.

Retain separate runs for baseline, startup and representative load with a verified resident 4B model. Record the highest guest use and lowest host and CPU headroom over those windows. Confirm all engine limits match. Capture short spikes separately with the runtime's own telemetry. One-second polling can miss peaks. Exit 2 indicates missing or inconsistent evidence, including counter resets, intervals over 2.5 seconds or a changed engine limit. Repeat after resolving the cause. Exit 0 indicates a completed sample with `placement=hold`. Do not feed this report directly into `--measured`. It cannot establish model identity or BI cost.

Run `python -B -m unittest discover -s tests/windows -p test_bi_sample.py` for isolated arithmetic, observer constraints, missing data and failure cases. To roll back, stop using the optional observer and retain the existing inventory-only hold.

## After residency measurements

Keep the measurements out of Git. Use the approved store under local application data, in `Kestrel/development/bi/placement.json`. Provide one UTF-8 JSON object with the exact fields below. Record the 4B startup and representative peak load before adding BI. Use an independent measurement of the same CPU-only BI build, connector and fixture, including startup and rendering. If those measurements are unavailable, keep the hold. Do not substitute a guessed value or a GPU memory reading.

| Fields | Meaning |
|---|---|
| `measured_utc` | End of the measurement run, UTC in YYYY-MM-DDTHH:MM:SSZ form |
| `resident_4b`, `model_revision`, `runtime` | True only after observing one primary BF16 model resident. Match the primary revision and full pinned image in [runtime.json](../../deploy/windows/runtime.json). |
| `superset` | Exact image origin with platform digest from the BI profile |
| `guest_memory_bytes`, `guest_cpus` | Observed WSL2 engine limits. A changed limit requires a new run. |
| `host_min_available_mib`, `guest_peak_used_mib` | Minimum Windows physical memory available and maximum total guest memory in use during the model test |
| `bi_peak_mib`, `host_margin_mib`, `guest_margin_mib` | Additional measured BI peak and planned safety margins on each side |
| `cpu_min_available_millicores`, `bi_peak_millicores` | Minimum effective spare CPU across host and guest and BI peak demand. 1,000 units equal one logical processor. |
| `bi_storage_mib`, `transfer_mib`, `pending_other_storage_mib` | Remaining BI allocation, transfer and extraction needs, plus other outstanding growth including runtime rollback and VM disk expansion |

Use positive integer resource values. Remaining other growth may be zero. Keep the inputs within a single ten-minute review interval. This local comparison window avoids reusing an old hardware snapshot. The profile and observations come from the reviewed run, not an HTTP request or a remote status file.

```powershell
.\deploy\windows\Get-KestrelHost.ps1 | python -B -m deploy.windows.bi_preflight --measured
```

The estimate adjusts for inventory rounding and uses the lower of current and observed host availability. Subtract the BI peak and margins separately from the Windows and WSL2 headroom. Compare spare CPU with the measured BI peak. Apply the [planning reserves](../07-Hardware.md) of 30 GiB for BI and 40 GiB for transfer, or actual outstanding requirements if larger. Add remaining other storage once. The compressed image plus wheel size excludes unpacked layers, logs, virtual disk growth and rollback.

For a shortfall, keep the BI fixture route or use a separately approved private VM. Do not change WSL limits, start a second model or store warehouse credentials on Windows to improve the result. Repeat the [artifact checks](offline-manifests.md#k27--superset-candidate) after placement and acquisition approval. The [Mac handoff](../../parallel/gpu/handoffs/K27.md) defines independent operator review, private TLS, discovery checks, authenticated denials and owner reads. Live access, single-model co-residency and joint sign-off remain separate. Roll back by retaining the accepted runtime and disconnecting the disposable BI sessions.

## Approved placement and K28 comparison

The owner approved a separate Mac CPU Superset sandbox. [Joint K27](../../parallel/gpu/handoffs/K27.md) closed at Mac `be05f8b`. Keep the Windows placement probe as a contingency. Do not start a duplicate server or transfer warehouse credentials.

On the Windows development checkout run `python -B -m deploy.windows.tile_review --render`. This requires the reviewed peer and both prerequisites. The command prints the content-addressed HTML filename under the private `%LOCALAPPDATA%\Kestrel\development\evidence` directory. No external requests, scripts or user input. The label distinguishes the offline reference from Superset. Retain the file for visual comparison or leave it unused. It cannot promote K28. For the import comparison see [the BI handoff](../../parallel/gpu/handoffs/K28.md). The test suite checks each bar against the corresponding table value. A swapped product, rerank, changed year or privacy mutation stops comparison even if totals agree.

Run `python -B -m deploy.windows.tile_review --mac-tiles --render` for the reviewed MAC-K28-002 comparison at `50e2320`. It reads the exact pinned handoff from Git and checks the bar and table independently. It never imports peer modules or contacts Superset. Windows accepted all 20 values in [GPU-K28-002](../../parallel/gpu/handoffs/K28.md) for disposable use. A local HTML preview is for reviewer inspection only.

## Compare a proposed T5 edit

Run `python -B -m deploy.windows.revision_review` for two synthetic HTML files in the same private evidence directory. The original is byte-pinned. In the edited copy select 2024 alone and then both years. Confirm A through E stay in their saved order, the table matches each horizontal bar and the old reference still shows the vertical chart. There is no BI writer, native session or promotion.

Optional Windows QA uses the existing Node 24 and Chrome installations. Run `node tests/windows/probe_tiles.mjs` from the source root. It opens a separate headless profile over a local pipe, emulates an offline page, checks both widths and removes its own temporary profile. Add `--capture` to retain synthetic PNGs outside Git. The Python tests run without these QA tools. To roll back, use the original file. Do not substitute these views or synthetic conflict checks for [native edit evidence](../../parallel/gpu/handoffs/K30.md).

## Verify the K30 receiver evidence

Run `python -B -m deploy.windows.revision_review --mac-copy` in the reviewed development checkout. The comparison pins Mac receiver `017d815`, report `6f08ed2`, its case index and the K18 critical fixture. The script reads Git blobs as data. It compares the reported before and after pointers, branch versions, retained totals, private object counts and refusal codes. It checks the expected edit against both references. The 20 individual values are from the earlier K28 tile observation. The K30 supplement at `00f6536` also checks the ordered digest of four successful previews per project. Windows computes the same digest from the independent reference. Do not treat the reference as another native session.

Run `node tests/windows/probe_tiles.mjs` separately to check geometry, labels, prior-year selection and previous version refresh in the isolated Windows browser. See [GPU-K30-003](../../parallel/gpu/handoffs/K30.md#gpu-k30-003--independent-native-comparison) for the two Mac owner edits and conflict outcomes. On mismatch keep the private receiver isolated. Preserve both native versions and their ledgers and require an explicit owner decision. No automatic rebase, deletion or new write.

## Compare viewer observations

Run `python -B -m unittest discover -s tests/windows -p test_viewer_review.py` for synthetic controls. `viewer_review.compare` is a Windows review helper for the K30 pair. It cannot log in, fetch a result, authorize a viewer or close R13. Compare only independently verified, redacted observations. Keep raw status headers, account mappings, cache keys, native references and sessions on the operator's machine.

The reference matrix has four phases in order. Warm the owner, query with the active excluded identity, repeat the original owner and refresh the previously authorized session after revocation. In each phase inspect the dataset, both dashboards, both memberships, four chart details, three discovery lists, bar and table data and both cached reads. Count unexpected details including identifying response headers. Confirm the private no-store policy separately from server cache behavior. A denied discovery may be an empty authenticated list. An unauthenticated, delayed, redirected, stale or unavailable response cannot stand in for an object denial. Check all five retained rows on each successful data read. A refused disabled cache route does not count as a successful warm data read.

This matrix describes one controlled test arrangement. If the receiver closes a route, disables an entire account or implements a different cache boundary, report the actual scope separately. Do not fabricate rows to fit the matrix. Require independent deployment, identity and role mutation evidence, including open application tabs and previous versions, before the Mac and Windows operators sign off. Stop display and retain the incident on any discrepancy. See [the requested observations](../../parallel/gpu/handoffs/R13.md).

### Review the pinned Mac target for R13

Run `python -B -m deploy.windows.viewer_review --mac-viewer` after reviewing Mac `c64c798` and checking K30 and K31. It compares the pinned MAC-R13-001 report and case with the K30 ordered values and the independent sales fixture. It reads Git data without starting BI. There were four phases, each with nine details, three lists and two data reads. Two additional non-forced queries and two direct cache lookups in each phase must all remain closed. Interpret the 72 observations separately from the browser, session checks and supplementary role changes. The private deployment had no enabled result cache.

For K32, use `compare(..., cache="disabled", include_lookups=True)` with a new set of trusted, redacted observations only for this same cache policy. Keep non-forced reads and direct key probes separate. Rerun the Mac receiver, account withdrawal, history, delayed delivery and blank-on-revalidation controls after any policy or viewer change. If caching is enabled later, obtain real warm-cache evidence with the owner, excluded and withdrawn sessions before sign-off. A disabled-route refusal cannot settle an enabled-cache test.

### Review the deterministic K32 browser report

On the reviewed Windows checkout run `python -B -m deploy.windows.browser_review`. This compares the original K18 reference, both K32 case rows, the R02 index and the common OpenAPI contract at Mac `dd4cb9d`. It grants the isolated offline Python 3.12 container read access only to a temporary copy of the local contract. The Mac branch is read as data. The 15 distinct operations describe contract coverage. The actual browser results and limitations are in [GPU-K32-001](../../parallel/gpu/handoffs/K32.md). Use a new, independently reviewed observation for live acceptance.
