#Requires -Version 5.1
<# Read-only inventory. Never start WSL distributions, import images or query a remote daemon. #>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
function Invoke-KestrelProbe {
    param([string]$Tool, [string]$Arguments, [switch]$Unicode)
    $exe = Get-Command -Name $Tool -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $exe) { return '' }
    $process = [Diagnostics.Process]::new()
    try {
        $start = $process.StartInfo
        $start.FileName = $exe.Source
        $start.Arguments = $Arguments
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
        if ($Unicode) { $start.StandardOutputEncoding = [Text.Encoding]::Unicode }
        [void]$process.Start()
        $output = $process.StandardOutput.ReadToEndAsync()
        $errors = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(10000)) {
            $process.Kill()
            return ''
        }
        if ($process.ExitCode -eq 0) { return $output.Result.Trim() }
    } catch {
        return ''
    } finally {
        $process.Dispose()
    }
    return ''
}

function Get-KestrelMatch {
    param([string]$Value, [string]$Pattern)
    if ($Value -match $Pattern) { return $Matches[1] }
    return $null
}

$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$disk = [IO.DriveInfo]::new([IO.Path]::GetPathRoot([Environment]::GetFolderPath('LocalApplicationData')))
$gpu = Invoke-KestrelProbe 'nvidia-smi.exe' '--query-gpu=name,driver_version,compute_cap,memory.total,memory.free,utilization.gpu,temperature.gpu --format=csv,noheader,nounits'
$gpus = @(
    foreach ($line in ($gpu -split '\r?\n')) {
        if ($line -match '^([A-Za-z0-9 .()-]{1,80}), ([\d.]+), ([\d.]+), (\d+), (\d+), (\d+), (\d+(?:\.\d+)?)$') {
            [ordered]@{ model=$Matches[1]; driver=$Matches[2]; compute=$Matches[3]
                total_mib=[int]$Matches[4]; free_mib=[int]$Matches[5]
                utilization_pct=[int]$Matches[6]; temperature_c=[double]$Matches[7] }
        }
    }
)
$cuda = Get-KestrelMatch (Invoke-KestrelProbe 'nvidia-smi.exe' '') 'CUDA (?:UMD )?Version:\s*([0-9.]+)'
$wsl = Invoke-KestrelProbe 'wsl.exe' '--version' -Unicode
$distros = Invoke-KestrelProbe 'wsl.exe' '-l -v' -Unicode
$desktop = Get-Command 'docker.exe' -CommandType Application -ErrorAction SilentlyContinue
$desktopVersion = $null
if ($desktop) {
    $binary = Join-Path (Split-Path -Parent $desktop.Source) '..\..\Docker Desktop.exe'
    if (Test-Path -LiteralPath $binary) {
        $desktopVersion = Get-KestrelMatch ([Diagnostics.FileVersionInfo]::GetVersionInfo($binary).ProductVersion) '^([\d.]+)'
    }
}
$engine = $null
$pipe = Invoke-KestrelProbe 'docker.exe' 'context inspect --format "{{.Endpoints.docker.Host}}"'
if (-not $env:DOCKER_HOST -and $pipe -in 'npipe:////./pipe/dockerDesktopLinuxEngine','npipe:////./pipe/docker_engine') {
    $info = Invoke-KestrelProbe 'docker.exe' 'info --format "{{.ServerVersion}} {{.OSType}} {{.Architecture}} {{.NCPU}} {{.MemTotal}} {{.KernelVersion}} {{.Images}}"'
    if ($info -match '^([\d.]+) (linux|windows) (\w+) (\d+) (\d+) ([\w.+-]+) (\d+)$') {
        $engine = [ordered]@{ server=$Matches[1]; os=$Matches[2]; arch=$Matches[3]; cpus=[int]$Matches[4]
            memory_bytes=[long]$Matches[5]; kernel=$Matches[6]; images=[int]$Matches[7] }
        $client = Invoke-KestrelProbe 'docker.exe' 'version --format "{{.Client.Version}}"'
        $engine.client = Get-KestrelMatch $client '^([\d.]+)$'
        $images = Invoke-KestrelProbe 'docker.exe' 'image ls --digests --format "{{.Repository}} {{.Tag}} {{.Digest}}"'
        $relevant = @($images -split '\r?\n' | Where-Object {$_ -match 'cuda|vllm|pytorch|superset|qwen'})
        $engine.candidate_image_rows = $relevant.Count
        $engine.pinned_candidate_rows = @($relevant | Where-Object {$_ -match 'sha256:[a-f0-9]{64}$'}).Count
    }
}
$ci = Get-CimInstance -Namespace 'root\Microsoft\Windows\DeviceGuard' -ClassName Win32_DeviceGuard -ErrorAction SilentlyContinue
$lan = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object Status -eq 'Up')
$models = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Kestrel\development\models'
$weights = @()
if ((Test-Path -LiteralPath $models) -and -not ([IO.File]::GetAttributes($models) -band [IO.FileAttributes]::ReparsePoint)) {
    $weights = @(Get-ChildItem -LiteralPath $models -File -Depth 2 -ErrorAction SilentlyContinue |
        Where-Object Extension -in '.safetensors','.gguf','.onnx','.pt')
}
[ordered]@{
    schema = 1
    observed_utc = [datetime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    os = $os.Caption
    build = $os.BuildNumber
    cpu = $cpu.Name.Trim()
    cores = $cpu.NumberOfCores
    threads = $cpu.NumberOfLogicalProcessors
    cpu_pct = $cpu.LoadPercentage
    ram_gib = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
    available_gib = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
    store_drive_gib = [math]::Round($disk.TotalSize / 1GB, 2)
    free_gib = [math]::Round($disk.AvailableFreeSpace / 1GB, 2)
    adapters_up = $lan.Count
    code_integrity = $ci.UsermodeCodeIntegrityPolicyEnforcementStatus
    host_python = Get-KestrelMatch (Invoke-KestrelProbe 'python.exe' '--version') '^Python ([\d.]+)$'
    git = Get-KestrelMatch (Invoke-KestrelProbe 'git.exe' '--version') '^git version ([\w.]+)$'
    gpu = $gpus
    driver_cuda = $cuda
    toolkit = Get-KestrelMatch (Invoke-KestrelProbe 'nvcc.exe' '--version') 'release ([\d.]+)'
    wsl = Get-KestrelMatch $wsl 'WSL version:\s*([\d.]+)'
    kernel = Get-KestrelMatch $wsl 'Kernel version:\s*([\d.-]+)'
    desktop_wsl2 = [bool]($distros -match '(?m)docker-desktop\s+\S+\s+2\s*$')
    desktop = $desktopVersion
    engine = $engine
    weight_files = $weights.Count
    weight_bytes = [long]($weights | Measure-Object -Property Length -Sum).Sum
} | ConvertTo-Json -Depth 5
