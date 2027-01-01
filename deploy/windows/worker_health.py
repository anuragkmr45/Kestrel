"""Docker checks the last engine acknowledgement. The authenticated API checks readiness independently."""
import os
from pathlib import Path
from time import monotonic_ns

PATH = Path("/run/kestrel-health/ready")
MAX_AGE = 15 * 10**9


def publish(ready, path=PATH):
    if type(ready) is not bool:
        raise ValueError("health_state")
    temp = path.with_name("next")
    with temp.open("xb") as target:
        target.write(str(monotonic_ns()).encode("ascii") if ready else b"offline")
    os.replace(temp, path)


def current(path=PATH):
    try:
        info = path.stat()
        if path.is_symlink() or not path.is_file() or info.st_nlink != 1 or not 0 < info.st_size <= 20:
            return False
        value = path.read_bytes()
        return value.isdigit() and 0 <= monotonic_ns() - int(value) < MAX_AGE
    except OSError:
        return False


if __name__ == "__main__":
    raise SystemExit(0 if current() else 1)
