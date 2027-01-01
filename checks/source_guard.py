"""Offline check of indexed source, optionally including reachable local history.

Print only rule names and paths. This is a backstop, not a publication approval.
"""

import argparse
import re
import subprocess
from functools import lru_cache
from pathlib import PurePosixPath

MAX_FILE = 5 * 1024 * 1024
EXCLUDED = {
    ".private",
    ".ssh",
    "evidence",
    "node_modules",
    ".venv",
    ".next",
    "artifacts",
    "logs",
    "pgdata",
    "secrets",
    "models",
    "data",
    "test-results",
    "playwright-report",
    ".auth",
}
DENIED_SUFFIX = {
    ".key",
    ".pem",
    ".pfx",
    ".p12",
    ".pub",
    ".sqlite",
    ".db",
    ".dump",
    ".log",
    ".parquet",
    ".safetensors",
    ".gguf",
    ".onnx",
    ".pt",
    ".pth",
    ".ckpt",
    ".bin",
    ".jsonl",
    ".ndjson",
    ".har",
    ".bundle",
    ".zip",
    ".tgz",
    ".tar",
    ".gz",
    ".whl",
    ".jks",
    ".der",
}
SENSITIVE = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    rb"|(?<![A-Za-z0-9])(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|AKIA|xox[baprs]-)[A-Za-z0-9_-]{16,}"
    rb"|(?:postgres(?:ql)?|https?)://[^\s/:@]+:[^\s/@]+@"
    rb"|(?im:^\s*(?:export\s+)?[A-Za-z0-9_]*(?:password|api_key|secret|auth_token|private_key)"
    rb"\s*[:=]\s*['\"]?[A-Za-z0-9+/_.-]{12,}['\"]?\s*$)"
    rb"|(?i:_authToken\s*=\s*\S+)"
    rb"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
)


def path_rule(path: str) -> str | None:
    p = PurePosixPath(path.lower())
    if (
        EXCLUDED.intersection(p.parts)
        or p.suffix in DENIED_SUFFIX
        or p.name.startswith(("id_rsa", "id_ed25519", "credentials", "known_hosts", "authorized_keys"))
        or (p.name.startswith(".env") and p.name != ".env.example")
        or p.name in {".netrc", ".pgpass", ".pypirc", ".pg_service.conf"}
    ):
        return "private path"
    return None


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args])


@lru_cache(maxsize=8192)
def content_rule(oid: str) -> str | None:
    if int(git("cat-file", "-s", oid)) > MAX_FILE:
        return "oversize file"
    if SENSITIVE.search(git("cat-file", "blob", oid)):
        return "possible credential"
    return None


def scan(history: bool) -> int:
    def snapshots():
        yield git("ls-files", "--stage", "-z")
        if history:
            for rev in git("rev-list", "HEAD").decode().splitlines():
                yield git("ls-tree", "-rz", rev)

    rejected = set()
    checked = set()
    for snapshot in snapshots():
        for entry in snapshot.split(b"\0"):
            if not entry:
                continue
            info, name = entry.split(b"\t", 1)
            mode, middle, end = info.split()
            path = name.decode("utf8", "replace")
            oid = (middle if len(middle) > 8 else end).decode()
            if (path, oid, mode) in checked:
                continue
            checked.add((path, oid, mode))
            if mode not in {b"100644", b"100755"}:
                rejected.add(("unexpected file type", path))
                continue
            error = path_rule(path) or content_rule(oid)
            if error:
                rejected.add((error, path))
    for error, path in sorted(rejected):
        print(error, repr(path))
    if rejected:
        return 1
    if not checked:
        raise ValueError("No indexed files")
    print(f"PASS source guard, {len(checked)} indexed path versions")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="Also check HEAD and ancestors")
    raise SystemExit(scan(parser.parse_args().history))
