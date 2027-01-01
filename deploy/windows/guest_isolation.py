"""Read effective Linux worker restrictions before loading any weights. No outbound probes."""
import os
from pathlib import Path
import socket

CAPS = {"CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"}
IDENTITY = "65534"
LIMIT = 65536


def require(condition):
    if not condition:
        raise ValueError("worker_isolation")


def rows(path):
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT)
    return [line.split() for line in raw.decode("ascii").splitlines() if line.strip()]


def privileges(status):
    expected = {key: ["0000000000000000"] for key in CAPS}
    expected.update(NoNewPrivs=["1"], Seccomp=["2"], Uid=[IDENTITY] * 4, Gid=[IDENTITY] * 4)
    watched = {key + ":" for key in expected}
    for name, *values in status:
        if name in watched:
            require(expected.pop(name[:-1], None) == values)
    require(not expected)


def network(net, interfaces):
    """No route off loopback and no TCP, UDP or raw IP endpoints before worker initialization."""
    require([name for _, name in interfaces] == ["lo"])
    routes = rows(net / "route")
    require(len(routes) == 1 and routes[0][:2] == ["Iface", "Destination"])
    ipv6 = (net / "ipv6_route").is_file()
    require(ipv6 == (net / "if_inet6").is_file())
    if ipv6:
        for route in rows(net / "ipv6_route"):
            require(len(route) == 10 and route[-1] == "lo")
            # Linux also lists unreachable defaults. Permit those only with RTF_REJECT and no UP flag.
            flags = int(route[8], 16)
            require((route[:2] == ["0" * 31 + "1", "80"] and route[4] == "0" * 32)
                    or (flags & 0x200 and not flags & 1))
    for family in ("", "6") if ipv6 else ("",):
        for proto in ("tcp", "udp", "raw"):
            table = rows(net / (proto + family))
            require(len(table) == 1 and table[0][:2] == ["sl", "local_address"])


def limits(cgroup):
    quota, = rows(cgroup / "cpu.max")
    require(len(quota) == 2 and all(v.isdecimal() for v in quota)
            and int(quota[0]) == 6 * int(quota[1]) > 0)
    require(rows(cgroup / "pids.max") == [["384"]])


def mounts():
    for name in ("/", "/work", "/models/selected"):
        path = Path(name)
        require(path.is_dir() and path.resolve() == path and os.statvfs(name).f_flag & os.ST_RDONLY)
    for name in ("/run/docker.sock", "/var/run/docker.sock", "/run/containerd/containerd.sock",
                 "/work/.git", "/work/.env"):
        require(not os.path.lexists(name))
    for name, mib in (("/tmp", 1024), ("/run/kestrel-cache", 128), ("/run/kestrel-data", 384),
                      ("/run/kestrel-health", 1)):
        if name.endswith("health") and os.environ.get("KESTREL_HEALTH") != "1":
            continue
        fs = os.statvfs(name)
        require(not fs.f_flag & os.ST_RDONLY and fs.f_flag & os.ST_NOSUID and fs.f_flag & os.ST_NODEV
                and bool(fs.f_flag & os.ST_NOEXEC) == (name != "/run/kestrel-cache")
                and fs.f_blocks * fs.f_frsize == mib * 2**20)
        if name != "/tmp":
            info = os.stat(name)
            require(info.st_uid == info.st_gid == 65534 and info.st_mode & 0o777 == 0o700)


def verify():
    require(os.name == "posix" and os.geteuid() == os.getegid() == 65534 and set(os.getgroups()) <= {65534})
    privileges(rows(Path("/proc/self/status")))
    network(Path("/proc/self/net"), socket.if_nameindex())
    limits(Path("/sys/fs/cgroup"))
    mounts()
