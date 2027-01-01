#Requires -Version 5.1
<# Check an operator-owned store. -Create may only create a new private directory.
   Never edit existing ACLs or bind an interface. #>
[CmdletBinding()]
param([switch]$Create, [switch]$Endpoint, [switch]$Model,
      [ValidateSet('K24','K25','K32','K36','K36-fault','HUMAN','DYNAMIC','REVIEW','PERSONAL','CONTINUOUS','RENEWED','GUARDED','RELIABILITY','RELIABILITY-ATTENDED','RELIABILITY-SECOND','RELIABILITY-THIRD','RELIABILITY-FOURTH','RELIABILITY-FIFTH','RELIABILITY-SIXTH','RELIABILITY-SEVENTH',IgnoreCase=$false)][string]$Trial)

$ErrorActionPreference = 'Stop'
$store = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Kestrel\development'
$folder = Join-Path $store 'service'
$prefix = ''
if ($Model) {
    $folder = Join-Path $store 'model-service'
    $prefix = 'model-'
}
if ($Trial) {
    if (!$Model) { throw 'A model trial needs a separate store.' }
    $leaf = switch -CaseSensitive ($Trial) {
        'K24' { 'interruption-service' }
        'K25' { 'comparison-service' }
        'K32' { 'browser-service' }
        'K36' { 'load-service' }
        'K36-fault' { 'withdrawal-service' }
        'HUMAN' { 'interactive-service' }
        'DYNAMIC' { 'planning-service' }
        'REVIEW' { 'review-4b' }
        'PERSONAL' { 'personal-4b' }
        'CONTINUOUS' { 'resident-4b' }
        'RENEWED' { 'renewed-4b' }
        'GUARDED' { 'guarded-4b' }
        'RELIABILITY' { 'reliability-4b' }
        'RELIABILITY-ATTENDED' { 'reliability-attended-4b' }
        'RELIABILITY-SECOND' { 'reliability-second-4b' }
        'RELIABILITY-THIRD' { 'reliability-third-4b' }
        'RELIABILITY-FOURTH' { 'reliability-fourth-4b' }
        'RELIABILITY-FIFTH' { 'reliability-fifth-4b' }
        'RELIABILITY-SIXTH' { 'reliability-sixth-4b' }
        'RELIABILITY-SEVENTH' { 'reliability-seventh-4b' }
        default { throw 'Unexpected trial.' }
    }
    $folder = Join-Path $store $leaf
}
$owner = [Security.Principal.WindowsIdentity]::GetCurrent().User
$trusted = @($owner.Value, 'S-1-5-18', 'S-1-5-32-544')
$sid = [Security.Principal.SecurityIdentifier]
$allow = [Security.AccessControl.AccessControlType]::Allow
$reparse = [IO.FileAttributes]::ReparsePoint

function Test-KestrelRestrictedObject {
    param([string]$Target)
    if ((Get-Item -LiteralPath $Target -Force).Attributes -band $reparse) { throw 'Unexpected link.' }
    $control = Get-Acl -LiteralPath $Target
    if ($trusted -notcontains $control.GetOwner($sid).Value) { throw 'Review owner.' }
    $access = $control.GetAccessRules($true, $true, $sid)
    if (!$access.Count) { throw 'Review access.' }
    foreach ($rule in $access) {
        if ($rule.AccessControlType -eq $allow -and $trusted -notcontains $rule.IdentityReference.Value) {
            throw 'Private access required.'
        }
    }
}

try {
    if ($Endpoint -and $Create) { throw 'Choose one action.' }
    foreach ($parent in (Split-Path $store -Parent), $store) {
        if ((Get-Item -LiteralPath $parent -Force).Attributes -band $reparse) { throw 'Store link.' }
    }
    if ($Create -and !(Test-Path -LiteralPath $folder)) {
        $private = [Security.AccessControl.DirectorySecurity]::new()
        $private.SetAccessRuleProtection($true, $false)
        $flags = [Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
        foreach ($id in $trusted) {
            $rule = [Security.AccessControl.FileSystemAccessRule]::new(
                [Security.Principal.SecurityIdentifier]::new($id), 'FullControl', $flags, 'None', $allow)
            $private.AddAccessRule($rule)
        }
        $directory = [IO.DirectoryInfo]::new($folder)
        if ($PSVersionTable.PSEdition -eq 'Desktop') { $directory.Create($private) }
        else { [IO.FileSystemAclExtensions]::Create($directory, $private) }
    }
    Test-KestrelRestrictedObject $folder
    if ($Endpoint) {
        foreach ($leaf in 'endpoint.json','identity.json','server.key','server.crt','root.crt') {
            $record = Join-Path $folder ($prefix + $leaf)
            Test-KestrelRestrictedObject $record
            $item = Get-Item -LiteralPath $record -Force
            if ($item.PSIsContainer -or $item.Length -gt 16384) { throw 'Record size.' }
        }
        $config = Get-Content -LiteralPath (Join-Path $folder ($prefix + 'endpoint.json')) -Raw -Encoding UTF8 | ConvertFrom-Json
        $bind = [Net.IPAddress]::Parse($config.address)
        $interfaces = @(Get-NetIPAddress -AddressFamily IPv4 -IPAddress $bind.ToString() -AddressState Preferred)
        if ($interfaces.Count -ne 1) { throw 'Bind interface.' }
        $profile = @(Get-NetConnectionProfile -InterfaceIndex $interfaces[0].InterfaceIndex)
        if ($profile.Count -ne 1 -or $profile[0].NetworkCategory -notin 'Private','DomainAuthenticated') {
            throw 'Private network required.'
        }
    }
    Write-Output 'PASS'
} catch {
    Write-Output 'Identity store or private interface unavailable. Leave the route disabled.'
    exit 1
}
