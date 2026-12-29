# D03 display driver change and rollback

This operator procedure is scoped to the approved Windows 11 development workstation. It leaves the AMD display, WSL installation, Docker settings, Defender, Application Control, account privileges and network settings alone. Keep the deterministic path in service. No model should be loaded during maintenance.

## Package choice

The [official Windows release table](https://learn.microsoft.com/en-us/windows/release-health/windows11-release-information) identifies 26300.10251 as a Windows 11 26H2 general availability build. The NVIDIA Windows 11 desktop RTX 4000 Ada WHQL production lookup returned [R620 U4, 621.47](https://www.nvidia.com/download/driverResults.aspx/289247/en-us/1000/) on 2026-12-29. The [release notes](https://us.download.nvidia.com/Windows/Quadro_Certified/621.47/621.47-win10-win11-nvidia-rtx-quadro-release-notes.pdf) describe CUDA 13.5 support. The 13.0.2 container targets this GPU's architecture. Keep WDDM and verify actual passthrough and kernels. Do not install Linux display drivers or disable CUDA version checks.

The prior [536.96 WHQL](https://www.nvidia.com/download/driverResults.aspx/210450/en-us/1000/) supports this adapter and preserves the original display path. Its reported CUDA 12.2 blocks the approved runtime. See [compatibility matrix](compatibility.md) and [staging status](../../parallel/gpu/handoffs/gpu-staging-status.md). A host displaying a higher CUDA API alone cannot satisfy K19.

## Preparation

The owner approved official NVIDIA staging and conditional installation. The owner will review the [license](https://www.nvidia.com/en-us/drivers/geforce-license/) in the vendor UI. Preserve the exact packaged EULA. Keep all files under the private store. This procedure uses Windows tar, PnPUtil, Authenticode, CIM and Python standard library checks. Console output excludes the device instance ID and host identity.

```powershell
# On an authorized connected workstation only, for the two locked NVIDIA executables
& deploy/windows/Prepare-KestrelDriver.ps1 -Download
# For already staged files, no package download
& deploy/windows/Prepare-KestrelDriver.ps1
# Repeat validation without extracting or exporting files
& deploy/windows/Start-KestrelDriverSetup.ps1
```

1. Before the change verify Windows version, GPU state, the current signed PnP driver and a spare working display. Keep the current installed display package exported via `pnputil /export-driver`. Save work. Keep an administrator available for UAC. Preserve other display, networking and compute jobs.
2. The [package pins](../../deploy/windows/driver-packages.json) are measured SHA-256 values of vendor-signed binaries from the recorded HTTPS sources. The extracted tree digests hash sorted UTF-8 JSON keyed by relative POSIX path with `bytes` and `sha256` values and compact separators. The rollback review subset checks the prior installer INF and catalog. The separate previous-driver tree covers the full original export. Existing files are preserved. Stop for a redirected path, new file, changed signature, digest, driver, device, competing setup, GPU load or pending servicing restart. Review these pins again on any hardware change.
3. Compare the exact adapter PCI match and Windows driver version in all three INFs. Verify the signed vendor setup executable, both installers with timestamps and all three WHQL catalogs. No extracted code runs in this step. Keep the preflight state and matching binaries for rollback. An interrupted download remains a partial. Isolate a damaged copy before trying the approved source again.

## Interactive installation

Review the latest Mac status and the backlog locally. Confirm K03, K12 and R05 first. Recheck the downloaded platform image. Notify the owner immediately before UAC. From an ordinary local Windows session, run the following only during the approved maintenance window.

```powershell
python -B -m deploy.windows.pilot_gates K19
if ($LASTEXITCODE) { throw 'Hold for verified prerequisites' }
& deploy/windows/Start-KestrelDriverSetup.ps1 -Install
```

Only the signed vendor UI is elevated. Inspect the verified NVIDIA publisher in UAC. The project owner reviews and accepts the packaged license personally. Use Custom and select the graphics driver only. Leave **Perform a clean installation** unchecked. Decline optional applications, audio and unrelated drivers. If the UI cannot preserve that scope, cancel. The package configuration maps `-n` to IgnoreReboot. Consult [NVIDIA setup guidance](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/latest/windows.html). Choose restart later. Never use silent license acceptance, forced setup, a clean removal or automated reboot.

Re-query Windows even if setup reports success. A cancellation or uncertain result is a stop for inspection. Never start another installer until the original has finished. If Windows requires a restart to finish installation, record the intermediate state and notify the owner to restart manually after saving work and ending transfers. Record a successful working baseline before the independent K19 clean restart.

## Health and rollback

```powershell
nvidia-smi --query-gpu=name,driver_version,compute_cap,memory.total,memory.free,utilization.gpu --format=csv
python -B -m deploy.windows.driver_media after
& deploy/windows/Get-KestrelHost.ps1 | python -B deploy/windows/readiness.py
```

Recheck the WSL2 backend and pinned container with a bounded device operation. Save sanitized results on both sides of an owner-initiated Windows restart. Compare boot markers privately. Verify the other display still works, inspect relevant driver errors, temperatures, free RAM and VRAM. K19 remains open on a failed check. No inference until K19 and the separate R08 and R05 checks are complete.

For display or stability regression stop Kestrel activity. Have the Windows administrator use Device Manager, Display adapters, the affected NVIDIA device, Properties, Driver, Roll Back Driver. If rollback is unavailable, use the retained signed 536.96 installer, or select the original exported matching INF through the supported Device Manager driver selection flow. Verify the publisher and version again. Keep both packages and logs. Do not remove display packages, force a downgrade or use generic cleanup tools. Any restart stays with the owner. Verify the original display and 536.96 in PnP and NVIDIA tools after rollback. Restore the CPU-only route and record the expected CUDA incompatibility. The rollback media have been validated. No destructive rollback drill is implied.
