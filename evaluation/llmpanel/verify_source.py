"""Read a pinned source export. No imported upstream code, Docker, Git hooks or network."""
import hashlib
import sys
from pathlib import Path


def verify(root, manifest):
    rows = manifest.splitlines()
    if len(rows) != 12 or len(set(rows)) != 12:
        raise ValueError("inventory")
    for row in rows:
        digest, name = row.split("  ")
        candidate = root / name
        if candidate.resolve() != candidate or not candidate.is_file():
            raise ValueError("missing_or_redirected")
        if not candidate.is_relative_to(root) or candidate.stat().st_size > 2_000_000:
            raise ValueError("unexpected_file")
        if hashlib.sha256(candidate.read_bytes()).hexdigest() != digest:
            raise ValueError("source_drift")


if __name__ == "__main__":
    try:
        if len(sys.argv) != 2:
            raise ValueError("source_path")
        verify(Path(sys.argv[1]).resolve(), Path(__file__).with_name("source.sha256").read_text("ascii"))
    except (ValueError, OSError):
        sys.exit("HOLD: source inventory differs or unavailable")
    print("12 reference files match. Source comparison only. Runtime remains on hold.")
