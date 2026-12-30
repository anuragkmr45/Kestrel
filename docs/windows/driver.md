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

## K19 device check

On Windows clients the effective [Restricted policy](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies?view=powershell-5.1) permits individual commands and disallows script files. The Python inventory uses fixed read-only CIM queries, [Authenticode checks](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.security/get-authenticodesignature?view=powershell-5.1), [Windows event queries](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/wevtutil), the registry, NVIDIA tools and the local Docker context. It never reads a PowerShell file for execution or changes policy. Keep service credentials and detailed reports outside Git. Use `python -B -m deploy.windows.windows_probe | python -B deploy/windows/readiness.py` for the post-installation inventory. Leave the signed installation unchanged.

After validated installation and an idle adapter, run the following on Windows for a new pair only. Leave the test disabled if images, access, ownership or signatures are unresolved.

```powershell
python -B -m deploy.windows.qualify_cuda
```

The check reads only the committed dependency graph and reviewed peer status. It verifies the installed and rollback media, image pin, host readiness, non-NVIDIA display and recent Windows hardware and display event counts. The local engine starts one temporary container as an unprivileged user. It receives a single read-only test script, no network, no weights and no credentials. In Docker's WSL2 Linux guest the script verifies a character device at `/dev/dxg`, NVIDIA driver visibility, the installed CUDA runtime and driver API, native BF16 and the vLLM distribution version. Then it allocates a small patterned matrix and multiplies by the identity in BF16. It checks the entire result and a known final element. The latency includes allocation and initialization. Tensor peak and this operation time are device diagnostics only.

Run `python -B -m deploy.windows.qualify_cuda --pending` to count open pairs. The command prints no identifiers. Only a successful first probe creates one. Keep boot and device records private. Review the display, close work safely and request a manual Windows restart. Once the Docker Desktop Linux engine is back, repeat against the single open pair.

```powershell
python -B -m deploy.windows.qualify_cuda --resume
```

The second probe requires the first observation to precede the later Windows boot and both records to match the pinned image, probe script, driver, PyTorch build, hardware and CUDA APIs. An empty or ambiguous set never starts a repeat. With zero open pairs after a failed first probe, diagnose it and start again without `--resume`. It refuses a second after-record for the same pair. Review both records in the external evidence store and the stability checks before signing off. A failed or inconclusive run leaves the gate open. A timeout may stop only the generated, labeled container after verifying its identity. No driver, WSL or host restart is performed by these commands.

## Read-only restart eligibility

`python -B -m deploy.windows.qualify_cuda --pending` counts open pairs. When exactly one exists, run `python -B -m deploy.windows.qualify_cuda --restart-status`. The latter validates the prior record, current host and health, and compares the Windows boot to the actual first observation. It starts no container, returns no private ID and never settles a pair. A zero exit indicates that the observation succeeded. Require `later_than_observation=true` and `next=resume_existing_pair` before using `--resume`. A same-boot result, time preceding the first test, ambiguous pairs or malformed records must stay on hold. A Docker restart, user statement or other kernel exercise cannot establish the later Windows boot. Preserve all original records and the pinned smoke script.

### Distinguish a later boot from an orderly restart

Use `python -B -m deploy.windows.qualify_cuda --restart-review` on Windows before recording the K19 verdict. This reads existing records without starting a probe. The rolling ten-minute fault check can miss a startup fault if the session resumes later. The additional query covers the hour before the current boot through its first ten minutes. Only provider, event ID and UTC enter the local comparison. No event message, username, machine name, time or pair identifier is included in the result.

[Microsoft's restart event guidance](https://learn.microsoft.com/en-us/troubleshoot/windows-server/performance/troubleshoot-unexpected-reboots-system-event-logs) describes normal and unexpected shutdown sequences. Match User32 1074, Kernel-General 13, the current Kernel-General 12 and EventLog 6009 by event time. Inspect any Kernel-Power 41 or EventLog 6008 in that boot separately. A normal sequence before the first CUDA observation does not count. Missing or ambiguous events need review. The event sequence alone says nothing about operator authorization.

A clean repeat needs the shutdown request to follow the first successful probe, the after record to belong to the current boot and the pinned runtime facts to match. Free memory, allocation peaks and durations can vary. Both CUDA API values must agree even when each meets the minimum. Preserve both observations if comparison fails. Never start a new pair to replace a failed, missing or uncertain verdict.

For an open pair, `clean_repeat` stays false until the second observation exists. Use `--restart-status` for the next action. A later boot with a current 41 or 6008 reports `manual_restart_required`. An incomplete sequence without those events reports `review_restart_evidence`. Stop on either result or a failed query. Check the current boot in Windows with OPS before proceeding. Only `resume_existing_pair` permits the existing repeat procedure. Both `--resume` and `--after` recheck the event history and the single open pair before GPU work, even if status previously allowed a repeat. Run `--restart-review` again afterwards. No command here initiates a restart.
