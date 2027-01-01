"""K35 same-engine CPU rollback of two reviewed Windows sources. No tags, services or imports."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from deploy.windows import compose, fixture, portable, resident, verify_package as check
from deploy.windows.gpu_kit import require

# Only these Windows snapshots have been reviewed for execution. Nothing on the carrier selects a command.
RELEASES = (
    ("64cd185d6fc2446ec47011c089c823407a772b5d", "537dd697b69d763ef18ca50c20f0e5b83c813145ee7a0af5d51959a944550354"),
    ("7fd2964fe4e07df4b15089989c130426b0edaf1a", "0969fef5c6955ccd11bb6f1589ca0b54b6f80bef559e3bc8da60803ee43d6e17"),
)
JOBS = {
    "transport": ("deploy.windows.compose", "transport"),
    "stream": ("deploy.windows.schema_probe", "--from-kit", "--stream"),
}
# Both pinned snapshots predate the new terminal-padding control. Validate
# exactly their own frozen report, independent of the current worker tests.
STREAM = dict(fixture_tokens=400, boundary_tokens=6144, completion_tokens=65,
              valid=3, invalid=5, protocol_failures=4, cancelled=1, processed=3, stopped_tokens=66)


def preflight(carrier):
    """Authenticate both complete sources and their identical media before running either one."""
    common = None
    stages = []
    for rev, pin in RELEASES:
        recipe = check.read(carrier, rev, pin)
        check.catalogue(carrier, rev, sender=True)
        source = carrier / "releases" / rev / "source"
        size = check.check_tree(source, recipe["source"])
        require(common is None or common == recipe["media"], "media_change")
        common = recipe["media"]
        stages.append((source, recipe["source"], size))
    return stages, check.check_tree(carrier / "media", common)


def idle():
    require({pin for pin, _ in portable.IMAGES} <= portable.local_images(), "missing_image")
    require(not resident.existing() and not resident.pending(resident.store()), "occupied_slot")


def job(source, action):
    args = [sys.executable, "-E", "-S", "-B", "-m", *JOBS[action]]
    result = subprocess.run(args, cwd=source, shell=False, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=360)
    require(result.returncode == 0 and not result.stderr and 0 < len(result.stdout) < 65536, "control_failed")
    if action == "stream":
        row = fixture.decode(result.stdout, 4096)
        require(type(row) is dict and all(type(v) is int for v in row.values()) and row == STREAM,
                "historical_stream")
        return row
    cases = compose.transport_report(result.stdout)["cases"]
    return dict(cases=len(cases), **{key: sum(row[key] for row in cases)
                                    for key in ("requests", "dispatches", "finished", "interrupted", "retries")})


def exercise(source, rows, size):
    start = monotonic_ns()
    idle()
    with TemporaryDirectory(prefix="kestrel-rollback-") as scratch:
        target = Path(scratch).resolve()
        require(not target.is_relative_to(fixture.ROOT), "external_scratch")
        require(portable.transfer(source, target, rows) == size, "incomplete_source")
        observations = {}
        for action in JOBS:
            check.check_tree(target, rows)
            observations[action] = job(target, action)
        check.check_tree(target, rows)
    idle()
    return observations, (monotonic_ns() - start) // 10**6


def run(carrier):
    start = monotonic_ns()
    require(not carrier.is_relative_to(fixture.ROOT), "external_carrier")
    stages, media_bytes = preflight(carrier)
    verify_ms = (monotonic_ns() - start) // 10**6
    candidate, candidate_ms = exercise(*stages[0])
    previous, rollback_ms = exercise(*stages[1])
    require(candidate == previous, "rollback_mismatch")
    return dict(candidate=RELEASES[0][0], previous=RELEASES[1][0], media_bytes=media_bytes,
                verify_ms=verify_ms, candidate_ms=candidate_ms, rollback_ms=rollback_ms,
                controls_per_version=candidate, synthetic=True, model_loaded=False, paired=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--carrier", required=True, type=Path, help="Private local sender cache with both releases")
    args = cli.parse_args()
    try:
        print(json.dumps(run(args.carrier), sort_keys=True))
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError):
        raise SystemExit("Rollback control held. Preserve both releases and check receipts, engine and cleanup.") from None
