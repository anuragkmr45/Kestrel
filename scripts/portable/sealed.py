"""Local owner-only files for disconnected synthetic rehearsals. Never follow links."""

import os
import stat
from contextlib import ExitStack


def require(ok, reason):
    if not ok:
        raise RuntimeError("Unsafe local media: " + reason)


def exact_entries(folder, expected):
    """Bound the directory scan to the approved set plus one rejected entry."""
    pending = set(expected)
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name not in pending:
                return False
            pending.remove(entry.name)
    return not pending


def private_writer(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb")


def seal(f):
    f.flush()
    os.fchmod(f.fileno(), 0o400)
    os.fsync(f.fileno())


def reader(path, limit):
    # Reject links, devices and pipes before opening. Recheck identity afterwards.
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and stat.S_IMODE(info.st_mode) == 0o400
        and info.st_uid == os.getuid()
        and 0 < info.st_size <= limit,
        "owner-only file",
    )
    with ExitStack() as stack:
        file = stack.enter_context(
            os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
        )
        now = os.fstat(file.fileno())
        require(now == info, "file changed during open")
        stack.pop_all()
        return file
