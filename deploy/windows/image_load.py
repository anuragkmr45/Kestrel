"""Windows offline image import. Keep one authenticated read handle through Docker's stdin."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import file_digest
import os
from pathlib import Path
import subprocess
from typing import BinaryIO
import zlib

from . import checks_image, gpu_kit, layer_check, offline_checks
from .gpu_kit import require


def _open(path, flags):
    if os.name != "nt":
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT.
    # A writer or rename cannot coexist with the verification and load on Windows.
    handle = create(path, 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(wintypes.HANDLE(handle))
        raise


@dataclass(frozen=True, repr=False)
class Archive:
    path: Path
    pin: str
    stream: BinaryIO
    identity: tuple[int, ...]
    order: list[str]

    def intact(self):
        info = os.fstat(self.stream.fileno())
        require(info.st_nlink == 1 and self.identity == layer_check.identity(self.path)
                == (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns), "archive_changed")

    def load(self):
        checks_image.require_local()
        self.intact()
        require(self.stream.tell() == 0, "archive_position")
        subprocess.run(["docker", "image", "load", "--platform=linux/amd64", "--quiet"],
                       stdin=self.stream, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=1800, check=True, shell=False)
        self.intact()

    def compare(self):
        require(layer_check.installed_order(self.pin) == self.order, "installed_layer_order")


@contextmanager
def prepared(path, pin, row, deadline):
    """Call only with the archive row from the independently verified release or component receipt."""
    allowed = {p: name for name, p, *_ in offline_checks.IMAGES} | {gpu_kit.DIGEST: gpu_kit.ARCHIVE}
    require(allowed.get(pin) == path.name and path.parent.name == "images"
            and row["path"] == "images/" + path.name, "archive_role")
    before = layer_check.identity(path)
    require(type(row["bytes"]) is int and 0 < before[2] == row["bytes"] <= 16 * gpu_kit.GIB, "archive_size")
    with open(path, "rb", opener=_open) as source:
        require(os.path.samestat(path.stat(), os.fstat(source.fileno())), "archive_changed")
        require(file_digest(source, "sha256").hexdigest() == row["sha256"], "archive_digest")
        source.seek(0)
        try:
            _, order = layer_check.measure_image(path, pin, deadline)
        except (EOFError, zlib.error) as exc:
            raise ValueError("bad_layer_stream") from exc
        verified = Archive(path, pin, source, before, order)
        verified.intact()
        yield verified
        verified.intact()
