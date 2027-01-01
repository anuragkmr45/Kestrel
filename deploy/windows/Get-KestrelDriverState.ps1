#Requires -Version 5.1
<# Inspect the two pinned installers and live display state. Return only safe fields. #>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Kestrel\development\drivers'
$spec = Get-Content (Join-Path $PSScriptRoot 'driver-packages.json') -Raw -Encoding UTF8 | ConvertFrom-Json

function Test-KestrelPublisher {
    param([string]$Path, [string]$Publisher, [switch]$Timestamp)
    $s = Get-AuthenticodeSignature -LiteralPath $Path
    if ($s.Status -ne 'Valid' -or ($Timestamp -and -not $s.TimeStamperCertificate)) { return $false }
    $kind = [Security.Cryptography.X509Certificates.X509NameType]::SimpleName
    return $s.SignerCertificate.GetNameInfo($kind, $false) -ceq $Publisher
}

function Test-KestrelIdle {
    $smi = Join-Path $env:SystemRoot 'System32\nvidia-smi.exe'
    $view = (& $smi | Out-String)
    if ($LASTEXITCODE -ne 0 -or $view -notmatch 'No running processes found') { return $false }
    $compute = @(& $smi --query-compute-apps=pid --format=csv,noheader,nounits | Where-Object { $_.Trim() })
    if ($LASTEXITCODE -ne 0 -or $compute.Count -ne 0) { return $false }
    $samples = @(& $smi --query-gpu=driver_model.current,display_active,utilization.gpu --format=csv,noheader,nounits)
    return ($LASTEXITCODE -eq 0 -and $samples.Count -eq 1 -and $samples[0] -match '^WDDM, Disabled, 0$')
}

$release = Join-Path $root ('setup-' + $spec.release.version)
$archive = Join-Path $root ([IO.Path]::GetFileName($spec.release.source))
$old = Join-Path $root ([IO.Path]::GetFileName($spec.rollback.source))
$backup = Join-Path $root ('previous-' + $spec.rollback.version)
$review = Join-Path $root ('review-' + $spec.rollback.version)
$catalog = @(Get-ChildItem -LiteralPath $backup -Filter '*.cat' -Recurse -File)
if ($catalog.Count -ne 1) { throw 'Expected the exported display catalog.' }
$whql = 'Microsoft Windows Hardware Compatibility Publisher'
$nvidia = 'NVIDIA Corporation'
$checked = [ordered]@{
    candidate = Test-KestrelPublisher $archive $nvidia -Timestamp
    rollback = Test-KestrelPublisher $old $nvidia -Timestamp
    setup = Test-KestrelPublisher (Join-Path $release 'setup.exe') $nvidia -Timestamp
    catalog = Test-KestrelPublisher (Join-Path $release 'Display.Driver\nv_disp.cat') $whql
    rollback_catalog = Test-KestrelPublisher (Join-Path $review 'Display.Driver\nv_disp.cat') $whql
    exported_catalog = Test-KestrelPublisher $catalog[0].FullName $whql
}
$os = Get-CimInstance Win32_OperatingSystem
$win = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$devices = @(Get-CimInstance Win32_PnPSignedDriver -Filter "DeviceClass='DISPLAY'" |
    Where-Object DeviceName -Like '*NVIDIA*')
if ($devices.Count -ne 1) { throw 'Need one identifiable NVIDIA adapter.' }
$device = $devices[0]
$gpu = @(Get-CimInstance Win32_VideoController | Where-Object Name -eq $spec.product)
# Compare locally. Never export device, instance or account identifiers.
$match = $device.DeviceID -match '^(PCI\\VEN_[A-F0-9]{4}&DEV_[A-F0-9]{4}&SUBSYS_[A-F0-9]{8})'
if (-not $match) { throw 'Cannot compare display adapter to INF.' }
$hw = $Matches[1]
$export = @(Get-ChildItem -LiteralPath $backup -Filter '*.inf' -Recurse -File)
if ($export.Count -ne 1) { throw 'Expected one exported INF.' }
function Test-KestrelInf {
    param([string]$Path, [string]$Expected)
    $content = Get-Content -LiteralPath $Path -Raw
    return ($content.Contains($hw) -and $content.Contains($spec.product) -and
        $content -match ('(?im)^DriverVer\s*=.+,\s*' + [regex]::Escape($Expected) + '\s*$'))
}
$matchAll = (Test-KestrelInf (Join-Path $release 'Display.Driver\nv_dispwi.inf') $spec.release.windows_version) -and
            (Test-KestrelInf (Join-Path $review 'Display.Driver\nv_dispwi.inf') $spec.rollback.windows_version) -and
            (Test-KestrelInf $export[0].FullName $spec.rollback.windows_version)
$pending = (Test-Path -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or
    (Test-Path -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')
$renames = (Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager' -Name PendingFileRenameOperations -ErrorAction SilentlyContinue).PendingFileRenameOperations
$conflicts = @($renames | Where-Object { $_ -match 'nvidia|driverstore|display\.driver|nv_disp|nvlddmkm' })
$installers = @(Get-Process -Name 'setup','NVI2','msiexec' -ErrorAction SilentlyContinue)
[ordered]@{
    signatures = $checked
    version = $win.DisplayVersion
    build = $os.BuildNumber
    amd64 = [Environment]::Is64BitOperatingSystem -and $env:PROCESSOR_ARCHITECTURE -eq 'AMD64'
    display_signed = [bool]($device.IsSigned -and $device.Signer -eq $whql)
    display_version = $device.DriverVersion
    device_healthy = [bool]($gpu.Count -eq 1 -and $gpu[0].Status -eq 'OK' -and $gpu[0].ConfigManagerErrorCode -eq 0)
    matches_all_inf = $matchAll
    reboot_pending = [bool]($pending -or $conflicts.Count)
    installer_active = $installers.Count -gt 0
    idle = Test-KestrelIdle
    boot_utc = $os.LastBootUpTime.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
} | ConvertTo-Json -Depth 3 -Compress
