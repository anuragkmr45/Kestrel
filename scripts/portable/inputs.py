"""Independent receiver inputs retained byte-for-byte from the d231e01 rehearsal."""

import hashlib
import os
import stat

from scripts.validation.project import ROOT

RECEIVER_INPUTS = {
    "scripts/validation/native_access.py": (
        6884,
        "554bf2802bd5613b1e13089007c6c9fc41e6d20500618023dfd000ed64580393",
    ),
    "scripts/validation/restore.yaml": (
        501,
        "38c7c452834f323156d1d43fd8e6d6f3b2cf97dda1620be125dc5648efbebcfb",
    ),
    "scripts/validation/retained.sql": (
        2778,
        "f2c001a373621e938ffa353ea921fd313ac5db47e2c65dc3781bdc21a6bd390e",
    ),
    "apps/web/scripts/live.mjs": (
        2862,
        "d76df173fb7299061c7338be2a207440b976974cd4fd0abcd8fbfd078d893441",
    ),
    "apps/web/scripts/boards.mjs": (
        18506,
        "26e2044e812b20fa53c58134495ddd05d935c41f045583465802232bfa1a6bf2",
    ),
    "eval/sales/v1/critical.json": (
        4638,
        "5ead7df263c1ae0d3f21b7ede309418d22eac8a9a9e99d435eb0a6dce478b235",
    ),
}


def trusted(name, root=ROOT):
    size, pin = RECEIVER_INPUTS[name]
    path = root / name
    if path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Untrusted receiver input")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Unexpected receiver input")
        raw = handle.read(size + 1)
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError("Receiver input mismatch")
    return raw


def verify_inputs(root=ROOT):
    for name in RECEIVER_INPUTS:
        trusted(name, root)
