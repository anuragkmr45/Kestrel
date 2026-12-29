"""Verify the three final test-only COPY layers against the reviewed source."""

import gzip
import hashlib
import io
import tarfile
from pathlib import PurePosixPath

from scripts.validation.layers import LAYER
from scripts.validation.oci import require

COPIES = (
    ("checks/journey.py",),
    ("eval/sales/v1/SHA256SUMS", "eval/sales/v1/critical.json", "eval/sales/v1/families.json"),
    (
        "scripts/validation/compose_core.py",
        "scripts/validation/project.py",
        "scripts/validation/service.py",
    ),
)
SOURCES = frozenset(name for group in COPIES for name in group)
ROOT = "opt/kestrel/"
MAX_COPY = 256 * 1024


def verify_copy(source, names, inputs):
    """Keep a small hard limit even on malformed tar headers. Never unpack to disk."""
    expected = {ROOT + name: inputs[name] for name in names}
    directories = {str(p) for path in expected for p in PurePosixPath(path).parents if p.parts}
    try:
        with gzip.GzipFile(fileobj=source, mode="rb") as stream:
            data = stream.read(MAX_COPY + 1)
        require(0 < len(data) <= MAX_COPY and len(data) % 512 == 0)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
            seen = set()
            for member in archive:
                name = member.name
                require(name not in seen and not member.issparse())
                seen.add(name)
                if member.isdir():
                    require(name in directories and member.size == 0)
                    continue
                # These copies have no symbolic links, hard links or whiteouts.
                require(
                    member.type in (tarfile.REGTYPE, tarfile.AREGTYPE)
                    and name in expected
                    and member.uid == member.gid == 0
                    and member.mode == 0o644
                    and 0 < member.size <= MAX_COPY
                )
                with archive.extractfile(member) as file:
                    require(hashlib.file_digest(file, "sha256").hexdigest() == expected.pop(name))
            require(not expected and not any(data[archive.offset :]))
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise ValueError("Unreadable test image layer") from exc


def verify_tests(tar, manifest, paths, inputs):
    """Even a locally built image must contain the exact same checks as the host."""
    require(len(paths) >= len(COPIES) and SOURCES <= inputs.keys())
    for names, desc, path in zip(
        COPIES, manifest["layers"][-len(COPIES) :], paths[-len(COPIES) :], strict=True
    ):
        require(desc["mediaType"] == LAYER and 0 < desc["size"] <= MAX_COPY)
        with tar.extractfile(path) as source:
            verify_copy(source, names, inputs)
