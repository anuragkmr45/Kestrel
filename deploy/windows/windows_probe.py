"""Read-only Windows device evidence, with no script execution or policy changes."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from xml.etree import ElementTree

from . import checks_image, gpu_kit
from .gpu_kit import require

SPEC = json.loads(Path(__file__).with_name("driver-packages.json").read_bytes())
WHQL = "Microsoft Windows Hardware Compatibility Publisher"
# Fixed read-only cmdlet queries. No file contents, CLI options or addresses enter command text.
QUERIES = {
    "os": "Get-CimInstance Win32_OperatingSystem -ErrorAction Stop | "
          "Select-Object Caption,BuildNumber,TotalVisibleMemorySize,FreePhysicalMemory,LastBootUpTime",
    "video": "Get-CimInstance Win32_VideoController -ErrorAction Stop | "
             "Select-Object Name,Status,ConfigManagerErrorCode,CurrentHorizontalResolution",
    "driver": '''Get-CimInstance Win32_PnPSignedDriver -Filter "DeviceClass='DISPLAY'" -ErrorAction Stop | '''
              "Select-Object DeviceName,DeviceID,DriverVersion,IsSigned,Signer",
    "signature": "Get-AuthenticodeSignature -LiteralPath $env:KESTREL_SIGNATURE_FILE -ErrorAction Stop | "
                 "Select-Object Status,SignerCertificate,TimeStamperCertificate",
    "processes": "Get-Process -ErrorAction Stop | Select-Object -ExpandProperty ProcessName",
    "restart": "$b=(Get-CimInstance Win32_OperatingSystem -ErrorAction Stop).LastBootUpTime; "
               "Get-WinEvent -ErrorAction Stop -MaxEvents 65 -FilterHashtable @{LogName='System';"
               "ProviderName=@('User32','Microsoft-Windows-Kernel-General','EventLog','Microsoft-Windows-Kernel-Power');"
               "ID=@(1074,13,12,6009,41,6008);StartTime=$b.AddHours(-1);EndTime=$b.AddMinutes(10)} | "
               "Select-Object ProviderName,Id,@{Name='utc';Expression={$_.TimeCreated.ToUniversalTime().ToString('o')}}",
}


def run(tool, *args, env=None, encoding="utf-8", timeout=15):
    require(os.name == "nt", "windows_only")
    exe = Path(os.environ["SystemRoot"]) / "System32" / tool
    result = subprocess.run([str(exe), *args], env=env, capture_output=True, timeout=timeout)
    require(result.returncode == 0 and len(result.stdout) <= 4 * 2**20, "windows_query_failed")
    return result.stdout.decode(encoding).strip()


def query(key, path=None):
    require(key in QUERIES and (key == "signature") == (path is not None), "unknown_inventory_query")
    env = None if path is None else os.environ | {"KESTREL_SIGNATURE_FILE": str(path)}
    text = run("WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
               QUERIES[key] + " | ConvertTo-Json -Compress -Depth 1", env=env, timeout=30)
    return json.loads(text)


def boot(system):
    marker = re.fullmatch(r"/Date\((\d{13})\)/", system["LastBootUpTime"])
    require(marker, "boot_query")
    return datetime.fromtimestamp(int(marker[1]) / 1000, timezone.utc).replace(microsecond=0)


def restart_history(current, observed):
    """Return counts and ordering only. The ten-minute rolling health sample can miss an old boot fault."""
    rows = query("restart")
    require(type(rows) is list and 1 <= len(rows) <= 64, "restart_events")
    providers = {1074: "user32", 13: "microsoft-windows-kernel-general", 12: "microsoft-windows-kernel-general",
                 6009: "eventlog", 41: "microsoft-windows-kernel-power", 6008: "eventlog"}
    events = {key: [] for key in providers}
    for row in rows:
        require(type(row) is dict and set(row) == {"ProviderName", "Id", "utc"}
                and type(row["Id"]) is int and type(row["ProviderName"]) is str
                and type(row["utc"]) is str and row["utc"].endswith("Z"), "restart_event")
        code = row["Id"]
        if providers.get(code) == row["ProviderName"].lower():
            stamp = datetime.fromisoformat(row["utc"])
            require(current - timedelta(hours=1) <= stamp <= current + timedelta(minutes=10, seconds=1),
                    "restart_clock")
            events[code].append(stamp)
    # Event log insertion order differs across providers. Use event UTC, never record numbers.
    starts = [t for t in events[12] if t >= current]
    last_start = max((t for t in events[12] if t < current), default=current - timedelta(hours=1))
    stops = [t for t in events[13] if last_start < t < current]
    requests = [t for t in events[1074] if last_start < t < current]
    unexpected = sum(t >= current for code in (41, 6008) for t in events[code])
    ordered = (len(starts) == len(stops) == 1 and bool(requests) and max(requests) <= stops[0]
               and any(t >= starts[0] for t in events[6009]))
    return dict(orderly_sequence=ordered, unexpected_events=unexpected,
                requested_after_observation=ordered and max(requests) > observed)


def video():
    data = query("video")
    return data if isinstance(data, list) else [data]


def gpu_rows(raw):
    rows = []
    for line in raw.splitlines():
        row = re.fullmatch(r"([A-Za-z0-9 .()-]{1,80}), ([\d.]+), ([\d.]+), (\d+), (\d+), (\d+), (\d+(?:\.\d+)?)", line)
        require(row, "gpu_format")
        rows.append(dict(model=row[1], driver=row[2], compute=row[3], total_mib=int(row[4]),
                         free_mib=int(row[5]), utilization_pct=int(row[6]), temperature_c=float(row[7])))
    return rows


def smi(fields=None):
    args = (fields, "--format=csv,noheader,nounits") if fields else ()
    return run("nvidia-smi.exe", *args)


def engine():
    if any(os.environ.get(name) for name in ("DOCKER_HOST", "BUILDKIT_HOST", "BUILDX_BUILDER")):
        return None
    checks_image.require_local()
    raw = checks_image.docker("info", "--format", "{{.ServerVersion}} {{.OSType}} {{.Architecture}} "
                              "{{.NCPU}} {{.MemTotal}} {{.KernelVersion}} {{.Images}}", capture=True, timeout=15)
    server, system, arch, cpus, memory, kernel, images = raw.split()
    require(re.fullmatch(r"[\d.]+", server) and re.fullmatch(r"[\w.+-]+", kernel), "engine_format")
    return dict(server=server, os=system, arch=arch, cpus=int(cpus), memory_bytes=int(memory),
                kernel=kernel, images=int(images))


def host():
    """Minimum inventory for driver_media, readiness and single-resident checks."""
    os_info = query("os")
    gpu = gpu_rows(smi("--query-gpu=name,driver_version,compute_cap,memory.total,memory.free,"
                       "utilization.gpu,temperature.gpu"))
    cuda = re.search(r"CUDA (?:UMD )?Version:\s*([0-9.]+)", smi())
    wsl = re.search(r"WSL version:\s*([\d.]+)", run("wsl.exe", "--version", encoding="utf-16-le"))
    guest = run("wsl.exe", "-l", "-v", encoding="utf-16-le")
    return dict(schema=1, os=os_info["Caption"], build=os_info["BuildNumber"],
                ram_gib=os_info["TotalVisibleMemorySize"] / 2**20,
                available_gib=os_info["FreePhysicalMemory"] / 2**20,
                free_gib=shutil.disk_usage(os.environ["LOCALAPPDATA"]).free / 2**30,
                gpu=gpu, driver_cuda=cuda[1] if cuda else None, wsl=wsl[1] if wsl else None,
                desktop_wsl2=bool(re.search(r"(?m)docker-desktop\s+\S+\s+2\s*$", guest)), engine=engine())


def signed(path, publisher, timestamp=False):
    gpu_kit.regular(path)
    sig = query("signature", path)
    return (type(sig["Status"]) is int and sig["Status"] == 0
            and sig["SignerCertificate"]["Subject"].split(", ", 1)[0] == "CN=" + publisher
            and (not timestamp or bool(sig["TimeStamperCertificate"])))


def inf(path, hardware, version):
    gpu_kit.regular(path)
    data = path.read_bytes()
    require(0 < len(data) < 16 * 2**20, "invalid_inf_size")
    source = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "latin-1")
    return (hardware in source and SPEC["product"] in source
            and bool(re.search(r"(?im)^DriverVer\s*=.+,\s*" + re.escape(version) + r"\s*$", source)))


def installation(hardware):
    root = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development/drivers"
    new, old = SPEC["release"], SPEC["rollback"]
    release = root / ("setup-" + new["version"])
    review = root / ("review-" + old["version"])
    previous = root / ("previous-" + old["version"])
    catalog, = previous.rglob("*.cat")
    exported, = previous.rglob("*.inf")
    display = release / "Display.Driver"
    rollback = review / "Display.Driver"
    verified = {
        "candidate": signed(root / Path(new["source"]).name, "NVIDIA Corporation", True),
        "rollback": signed(root / Path(old["source"]).name, "NVIDIA Corporation", True),
        "setup": signed(release / "setup.exe", "NVIDIA Corporation", True),
        "catalog": signed(display / "nv_disp.cat", WHQL),
        "rollback_catalog": signed(rollback / "nv_disp.cat", WHQL),
        "exported_catalog": signed(catalog, WHQL),
    }
    return verified, (inf(display / "nv_dispwi.inf", hardware, new["windows_version"])
                      and inf(rollback / "nv_dispwi.inf", hardware, old["windows_version"])
                      and inf(exported, hardware, old["windows_version"]))


def restart_pending():
    import winreg

    for key in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending",
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key):
                return True
        except FileNotFoundError:
            continue
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager") as key:
        try:
            paths, kind = winreg.QueryValueEx(key, "PendingFileRenameOperations")
        except FileNotFoundError:
            return False
    require(kind == winreg.REG_MULTI_SZ, "unknown_pending_files")
    return any(re.search(r"nvidia|driverstore|display\.driver|nv_disp|nvlddmkm", path, re.I) for path in paths)


def state():
    system = query("os")
    drivers = query("driver")
    selected = drivers if isinstance(drivers, list) else [drivers]
    driver, = [r for r in selected if "NVIDIA" in r["DeviceName"]]
    identity = re.match(r"^(PCI\\VEN_[A-F0-9]{4}&DEV_[A-F0-9]{4}&SUBSYS_[A-F0-9]{8})", driver["DeviceID"])
    require(identity and driver["DeviceName"] == SPEC["product"], "unidentified_hardware")
    adapter, = [r for r in video() if r["Name"] == SPEC["product"]]
    signatures, compatible = installation(identity[1])
    processes = query("processes")
    require(isinstance(processes, list) and processes, "process_query")
    return dict(signatures=signatures, build=system["BuildNumber"],
                amd64=sys.maxsize > 2**32 and os.environ.get("PROCESSOR_ARCHITECTURE") == "AMD64",
                display_signed=driver["IsSigned"] is True and driver["Signer"] == WHQL,
                display_version=driver["DriverVersion"], matches_all_inf=compatible,
                device_healthy=adapter["Status"] == "OK" and adapter["ConfigManagerErrorCode"] == 0,
                installer_active=any(p.lower() in ("setup", "nvi2", "msiexec") for p in processes),
                reboot_pending=restart_pending(), boot_utc=boot(system).strftime("%Y-%m-%dT%H:%M:%SZ"),
                idle=("No running processes found" in smi() and not smi("--query-compute-apps=pid")
                      and smi("--query-gpu=driver_model.current,display_active,utilization.gpu") == "WDDM, Disabled, 0"))


def count_events(xml):
    root = ElementTree.fromstring(xml)
    require(root.tag == "Events" and len(root) <= 2000, "event_window")
    display = hardware = 0
    for event in root:
        data = event.find("{*}System")
        provider = data.find("{*}Provider").attrib["Name"].lower()
        code, level = int(data.findtext("{*}EventID")), int(data.findtext("{*}Level"))
        display += (provider == "display" and code == 4101) or (provider == "nvlddmkm" and level <= 2)
        hardware += ((provider == "microsoft-windows-whea-logger" and level <= 2)
                     or (provider == "microsoft-windows-kernel-power" and code == 41))
    return display, hardware


def stability():
    since = boot(query("os"))
    duration = min(600, int((datetime.now(timezone.utc) - since).total_seconds()))
    require(duration > 0, "boot_clock")
    # Restrict the query at source. No event body, device ID or account is ever returned.
    selector = (f"*[System[(Level=1 or Level=2 or Level=3) and TimeCreated[timediff(@SystemTime) <= {duration*1000}] "
                'and (Provider[@Name="Display"] or Provider[@Name="nvlddmkm"] or '
                'Provider[@Name="Microsoft-Windows-WHEA-Logger"] or Provider[@Name="Microsoft-Windows-Kernel-Power"])]]')
    raw = run("wevtutil.exe", "qe", "System", "/q:" + selector, "/c:2001", "/f:xml", "/e:Events",
              "/uni:true", encoding="utf-16")
    faults, errors = count_events(raw)
    cards = [r for r in video() if r["Status"] == "OK"]
    return dict(boot_utc=since.strftime("%Y-%m-%dT%H:%M:%SZ"), window_seconds=duration,
                adapter_healthy=sum(r["Name"] == SPEC["product"] for r in cards) == 1,
                display_healthy=sum(r["Name"].startswith("AMD") and (r["CurrentHorizontalResolution"] or 0) > 0
                                    for r in cards) == 1, display_faults=faults, hardware_errors=errors)


if __name__ == "__main__":
    try:
        print(json.dumps(host(), allow_nan=False))
    except Exception:
        sys.exit("Windows inventory unavailable. Check local system utilities and Docker Desktop.")
