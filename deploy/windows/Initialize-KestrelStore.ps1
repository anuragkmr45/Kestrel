#Requires -Version 5.1
<# Prepare the owner's local development layout. No installation, ACL or service changes. #>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = [Environment]::GetFolderPath('LocalApplicationData')
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
if (-not $root -or $root.StartsWith('\\') -or $root.StartsWith($repo, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Use a local application data directory outside the repository.'
}
$drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($root))
if ($drive.DriveType -ne 'Fixed') { throw 'The artifact store needs a fixed local volume.' }
foreach ($folder in 'Kestrel', 'Kestrel\development') {
    $path = Join-Path $root $folder
    [void][IO.Directory]::CreateDirectory($path)
    if (([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Rejecting redirected storage.'
    }
}
$store = $path
foreach ($folder in 'images', 'models', 'evidence', 'handoffs', 'checks', 'checks\wheels', 'drivers') {
    $path = Join-Path $store $folder
    [void][IO.Directory]::CreateDirectory($path)
    if (([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Rejecting redirected storage.'
    }
}
# Only our new, exclusive probe is removed when the handle closes.
$probe = Join-Path (Join-Path $store 'images') ([IO.Path]::GetRandomFileName())
$file = [IO.FileStream]::new($probe, [IO.FileMode]::CreateNew, [IO.FileAccess]::ReadWrite,
    [IO.FileShare]::None, 4096, [IO.FileOptions]::DeleteOnClose)
try {
    $file.WriteByte(73)
    $file.Flush($true)
    $file.Position = 0
    if ($file.ReadByte() -ne 73) { throw 'Image staging probe failed.' }
} finally {
    $file.Dispose()
}
if (Test-Path -LiteralPath $probe) { throw 'Unable to retire this run''s exclusive test file.' }
[ordered]@{
    store = 'LocalApplicationData/Kestrel/development'
    image_read_write = $true
    free_gib = [math]::Round($drive.AvailableFreeSpace / 1GB, 2)
    planning_envelope_gib = 180
} | ConvertTo-Json -Compress
