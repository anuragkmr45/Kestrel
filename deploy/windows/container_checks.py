"""In-guest CPU controls. Only a disposable test CA and synthetic data are permitted."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

from . import r08_probe


def isolated():
    if (os.name != "posix" or os.geteuid() != 65534 or sys.version_info[:2] != (3, 12)
            or {p.name for p in Path("/sys/class/net").iterdir()} != {"lo"}
            or any(Path(path).exists() for path in ("/dev/dxg", "/dev/nvidia0", "/models/selected",
                                                     "/var/run/docker.sock", "/work/.git", "/work/.env"))
            or not os.statvfs("/work").f_flag & os.ST_RDONLY
            or not os.statvfs("/").f_flag & os.ST_RDONLY):
        raise RuntimeError("isolation_required")


def main():
    isolated()
    if sys.argv[1:] == ["transport"]:
        # Exercise the gateway only. Paired acceptance belongs to the gated R08 host probe.
        cases = asyncio.run(r08_probe.paired())
        print(json.dumps(dict(kind="synthetic_loopback", paired=False, cases=cases), sort_keys=True))
        return
    if len(sys.argv) != 1:
        raise SystemExit("Unknown check")
    for args in (("-c", "import rpds, pydantic_core, yaml, lazy_object_proxy, jsonschema, openapi_spec_validator"),
                 ("checks/verify.py",), ("checks/capacity.py", "--self-test"), ("checks/queue.py", "gpu"),
                 ("-m", "unittest", "discover", "-s", "tests/windows")):
        subprocess.run([sys.executable, "-B", *args], timeout=180, check=True)


if __name__ == "__main__":
    main()
