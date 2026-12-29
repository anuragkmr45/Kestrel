# K27 · Decide whether to test Superset on Windows

Run from the reviewed Windows checkout on `dev/gpu`. These checks read the [host inventory](../../deploy/windows/Get-KestrelHost.ps1) and [candidate profile](../../deploy/windows/bi-images.json). They do not start Docker Desktop, a GPU workload or a BI service. No database connection, download, grant or credential is needed.

```powershell
python -B -m deploy.windows.pilot_gates K27
.\deploy\windows\Get-KestrelHost.ps1 | python -B -m deploy.windows.bi_preflight
python -B -m unittest discover -s tests/windows -p test_bi_preflight.py
```

An inventory alone returns exit 1 and a hold. Exit 2 indicates invalid, stale or unavailable evidence. Only exit 0 identifies a **candidate for a simultaneous test**. Every report has `qualified=false`. A fit estimate cannot confirm memory pressure, correct access controls or end-to-end success.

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
