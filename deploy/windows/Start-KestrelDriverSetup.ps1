#Requires -Version 5.1
<# Default is inspection. Only -Install opens the vendor UI. No automatic license acceptance or restart. #>
[CmdletBinding()]
param([switch]$Install)

$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$store = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Kestrel\development'
$spec = Get-Content (Join-Path $PSScriptRoot 'driver-packages.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$folder = Join-Path $store 'drivers\setup-621.47'
$setup = Join-Path $folder 'setup.exe'
$action = if ($Install) { 'install-check' } else { 'before' }
Push-Location -LiteralPath $repo
try {
    & python.exe -B -m deploy.windows.driver_media $action
    if ($LASTEXITCODE -ne 0) { throw 'Driver checks did not pass. Nothing was launched.' }
    if (-not $Install) { return }
    if (-not [Environment]::UserInteractive) { throw 'Owner must review the agreement on the console.' }
    if ($spec.release.version -ne '621.47' -or
        (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash -ne $spec.release.setup_sha256) {
        throw 'Unexpected setup executable.'
    }
    $s = Get-AuthenticodeSignature -LiteralPath $setup
    $kind = [Security.Cryptography.X509Certificates.X509NameType]::SimpleName
    if ($s.Status -ne 'Valid' -or $s.SignerCertificate.GetNameInfo($kind, $false) -cne 'NVIDIA Corporation') {
        throw 'Unverified setup publisher.'
    }
    $smi = Join-Path $env:SystemRoot 'System32\nvidia-smi.exe'
    $view = (& $smi | Out-String)
    if ($LASTEXITCODE -ne 0 -or $view -notmatch 'No running processes found') {
        throw 'The adapter may be active. Leave existing workloads intact.'
    }
    Write-Output 'Review NVIDIA UAC and license locally. Select only the display driver. Preserve settings. Restart later.'
    # Interactive mode only. NVIDIA maps -n to IgnoreReboot in this signed package.
    $installer = Start-Process -FilePath $setup -WorkingDirectory $folder -Verb RunAs -WindowStyle Normal -ArgumentList '-n','Display.Driver' -PassThru
    $installer.WaitForExit()
    $code = $installer.ExitCode
    Write-Output "Setup returned $code. Recheck actual driver state before proceeding."
    if ($code -eq 1) { Write-Output 'A manual Windows restart may be required.' }
    if ($code -notin 0,1) { throw 'Review the installer result locally. Do not retry automatically.' }
} finally {
    Pop-Location
}
