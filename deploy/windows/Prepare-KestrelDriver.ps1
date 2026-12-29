#Requires -Version 5.1
<# Stage pinned vendor files and export the original display INF. Never install or restart. #>
[CmdletBinding()]
param([switch]$Download)

$ErrorActionPreference = 'Stop'
$prep = & (Join-Path $PSScriptRoot 'Initialize-KestrelStore.ps1') | ConvertFrom-Json
if ($prep.free_gib -lt $prep.planning_envelope_gib) { throw 'Check free space first.' }
$drivers = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Kestrel\development\drivers'
$spec = Get-Content (Join-Path $PSScriptRoot 'driver-packages.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$adapter = @(Get-CimInstance Win32_PnPSignedDriver -Filter "DeviceClass='DISPLAY'" |
    Where-Object DeviceName -eq $spec.product)
if ($adapter.Count -ne 1 -or $adapter[0].DriverVersion -ne $spec.rollback.windows_version -or
        $adapter[0].InfName -notmatch '^oem[0-9]+\.inf$' -or -not $adapter[0].IsSigned) {
    throw 'The pinned rollback profile must match this adapter and installed package.'
}
function Test-KestrelRegularFile {
    param([string]$Path)
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        $item.LinkType) { throw 'Refusing a redirected or linked driver file.' }
}
foreach ($row in $spec.rollback, $spec.release) {
    $v = $row.version
    $name = "$v-quadro-rtx-desktop-notebook-win10-win11-64bit-international-dch-whql.exe"
    if ($v -notin '536.96','621.47' -or
        $row.source -cne "https://us.download.nvidia.com/Windows/Quadro_Certified/$v/$name") {
        throw 'Unexpected vendor source.'
    }
    $file = Join-Path $drivers $name
    $path = $file
    if (-not (Test-Path -LiteralPath $file)) {
        $path = "$file.part"
        if (-not $Download) { throw 'Missing local installer. Connected staging requires -Download.' }
        if (Test-Path -LiteralPath $path) { Test-KestrelRegularFile $path }
        & "$env:SystemRoot\System32\curl.exe" --disable --proto '=https' --tlsv1.2 --connect-timeout 20 --max-time 1800 --retry 3 --fail --silent --show-error --continue-at - --output $path $row.source
        if ($LASTEXITCODE) { throw 'Download interrupted. Preserve partial media.' }
    }
    Test-KestrelRegularFile $path
    if ((Get-Item -LiteralPath $path).Length -ne $row.bytes -or
        (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash -ne $row.sha256) {
        throw 'Installer hash or size mismatch.'
    }
    $s = Get-AuthenticodeSignature -LiteralPath $path
    $kind = [Security.Cryptography.X509Certificates.X509NameType]::SimpleName
    if ($s.Status -ne 'Valid' -or -not $s.TimeStamperCertificate -or
        $s.SignerCertificate.GetNameInfo($kind,$false) -cne 'NVIDIA Corporation') {
        throw 'Installer publisher not verified.'
    }
    if ($path -ne $file) { [IO.File]::Move($path,$file) }
    $target = if ($v -eq $spec.release.version) { "setup-$v" } else { "review-$v" }
    $folder = Join-Path $drivers $target
    if (-not (Test-Path -LiteralPath $folder)) {
        [void](New-Item -ItemType Directory -Path $folder)
        $members = @()
        if ($v -eq $spec.rollback.version) {
            $members = @('Display.Driver/license.txt','Display.Driver/nv_dispwi.inf',
                'Display.Driver/nv_disp.cat','setup.exe','setup.cfg')
        }
        & "$env:SystemRoot\System32\tar.exe" -xf $file -C $folder @members
        if ($LASTEXITCODE) { throw 'Package extraction failed. Preserve staging for review.' }
    }
}
$backup = Join-Path $drivers ('previous-' + $spec.rollback.version)
if (-not (Test-Path -LiteralPath $backup)) {
    [void](New-Item -ItemType Directory -Path $backup)
    & "$env:SystemRoot\System32\pnputil.exe" /export-driver $adapter[0].InfName $backup | Out-Null
    if ($LASTEXITCODE) { throw 'Display driver export failed. Preserve originals.' }
}
& (Join-Path $PSScriptRoot 'Start-KestrelDriverSetup.ps1')
