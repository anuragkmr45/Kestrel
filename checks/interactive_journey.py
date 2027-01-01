"""Bounded, pre-reviewed synthetic browser evidence driver. No access to human workspaces."""

import os
import re
import subprocess
from pathlib import Path

from checks.ordered import require
from scripts.bootstrap.interactive import Project
from scripts.validation.compose_core import session
from scripts.validation.project import ROOT
from src.kestrel.http.contract import decode, encode


def start_browser(app: Project, examples, *, root=ROOT, rotation=None, reopen=False):
    require(not (rotation is not None and reopen))
    require(rotation is None or type(rotation) is int and rotation >= 3 and len(examples) == 2)
    require(re.fullmatch("kestrel-live-proof-[0-9a-f]{12}", app.name) and app.port == 3195)
    require(type(examples) is list and len(examples) <= 10 and root == Path(root).resolve(strict=True))
    frames = encode(examples, 8192)
    credential = session(app, "analyst").encode("ascii")
    read, write = os.pipe()
    try:
        require(os.write(write, frames) == len(frames))
        os.close(write)
        write = None
        process = subprocess.Popen(
            [
                "node",
                "scripts/interactive-proof.mjs",
                str(app.port),
                str(read),
                *(["reopen"] if reopen else [str(rotation)] if rotation is not None else []),
            ],
            cwd=root / "apps/web",
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            pass_fds=(read,) if rotation is None else (read, rotation),
            env={
                k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL"}
            },
        )
        process.stdin.write(credential)
        process.stdin.close()
        return process
    finally:
        os.close(read)
        if write is not None:
            os.close(write)


def evidence(process, *, count, observations):
    require(process.poll() == 0)
    raw = process.stdout.read(16385)
    require(0 < len(raw) <= 16384 and raw.endswith(b"\n"))
    rows = [decode(line, 1024) for line in raw.splitlines()]
    require(len(rows) == count + 1 and rows[-1] == {"complete": True, "positions": count})
    require(type(rows[-1]["complete"]) is bool and type(rows[-1]["positions"]) is int)
    delivered = checked_rows(rows[:-1])
    require(delivered == observations and 1 <= len(delivered) <= 10)
    return rows[:-1]


def held_evidence(process, *, count, observations):
    """Preserve only verified browser observations before a hold. Never create a close claim."""
    require(process.poll() not in (0, None) and 1 <= count <= 10)
    raw = process.stdout.read(16385)
    require(len(raw) <= 16384)
    rows = []
    for line in raw.splitlines(keepends=True):
        if not line.endswith(b"\n"):
            break
        row = decode(line, 1024)
        require(type(row) is dict)
        if row.get("held") is True:
            break
        rows.append(row)
    require(len(rows) <= count)
    delivered = checked_rows(rows)
    require(delivered == observations[: len(delivered)])
    return rows


def checked_rows(rows):
    delivered = []
    for i, row in enumerate(rows, 1):
        require(row["position"] == i and type(row["position"]) is int)
        if row.get("omitted") is True:
            require(row == {"position": i, "omitted": True})
            continue
        fields = {"correct", "source", "sql", "filter", "chart", "table", "dashboard"}
        require(
            set(row) - {"rows"} == fields | {"phase", "input", "output", "latency", "position"}
            and all(type(row[k]) is bool for k in fields)
            and type(row.get("rows", 0)) is int
            and 0 <= row.get("rows", 0) <= 100
            and row["phase"] in ("answered", "unsupported", "clarify")
            and all(type(row[k]) is int for k in ("input", "output", "latency"))
            and 1 <= row["input"] <= 6144
            and 1 <= row["output"] <= 2048
            and 0 <= row["latency"] <= 120000
        )
        delivered.append((row["phase"], row["input"], row["output"], row["latency"]))
    return delivered


def offline(app):
    with start_browser(app, []) as process:
        require(process.wait(timeout=35) == 0)
        info = decode(process.stdout.read(256), 255)
        require(info == {"offline": True, "sources": 8})
