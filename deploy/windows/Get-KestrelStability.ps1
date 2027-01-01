#Requires -Version 5.1
<# Driver and hardware event counts only. Do not return event bodies, users or identifiers. #>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
$start = (Get-Date).AddMinutes(-10)
if ($boot -gt $start) { $start = $boot }
$events = @()
try {
    $events = @(Get-WinEvent -FilterHashtable @{ LogName='System'; StartTime=$start; Level=1,2,3 } -MaxEvents 2001)
} catch {
    if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { throw }
}
if ($events.Count -gt 2000) { throw 'Review System events before continuing.' }
$display = @(Get-CimInstance Win32_VideoController)
$present = @($display | Where-Object { $_.Name -eq 'NVIDIA RTX 4000 Ada Generation' -and $_.Status -eq 'OK' })
$primary = @($display | Where-Object { $_.Name -like 'AMD*' -and $_.CurrentHorizontalResolution -gt 0 -and $_.Status -eq 'OK' })
[ordered]@{
    boot_utc = $boot.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    window_seconds = [int]((Get-Date) - $start).TotalSeconds
    adapter_healthy = $present.Count -eq 1
    display_healthy = $primary.Count -eq 1
    display_faults = @($events | Where-Object {
        ($_.ProviderName -eq 'Display' -and $_.Id -eq 4101) -or
        ($_.ProviderName -eq 'nvlddmkm' -and $_.Level -le 2)
    }).Count
    hardware_errors = @($events | Where-Object {
        ($_.ProviderName -eq 'Microsoft-Windows-WHEA-Logger' -and $_.Level -le 2) -or
        ($_.ProviderName -eq 'Microsoft-Windows-Kernel-Power' -and $_.Id -eq 41)
    }).Count
} | ConvertTo-Json -Compress
