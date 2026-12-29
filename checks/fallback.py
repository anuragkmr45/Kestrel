"""R11. Verify frozen inputs, then run only the retrieval validation cases."""

from hashlib import sha256
from math import ceil
from pathlib import Path
from time import perf_counter_ns

from checks.scale_domains import stub_tokens
from src.kestrel.evidence import retrieve
from src.kestrel.http.contract import decode

ROOT = Path(__file__).resolve().parents[1] / "eval/fallback/v1"
MANIFEST = "24ec9411b58435f02b838b309157ad1e924b61cd69d105e668faa1bca568afa8"


def validation(root=ROOT):
    """The holdout is hashed, never sent to a router or evaluated during development."""
    manifest = (root / "SHA256SUMS").read_bytes()
    if sha256(manifest).hexdigest() != MANIFEST:
        raise ValueError("unreviewed_manifest")
    for line in manifest.decode().splitlines():
        pin, name = line.split("  ")
        path = root / name
        if path.is_symlink() or path.stat().st_size > 65536:
            raise ValueError("fixture_file")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != pin:
            raise ValueError("changed_fixture")
        if name == "retrieval.json":
            fixture = decode(raw)
    return fixture


def measure(index, actor, release):
    doc = validation()
    if actor.scope_ref != doc["scope"] or actor.role != doc["role"]:
        raise ValueError("evaluation_role")
    timings = []
    failed = []
    tally = dict(complete=0, required=0, abstained=0, prohibited=0, peak_units=0, repairs=0)
    for case, source, target, expected, repairs in doc["cases"]:
        start = perf_counter_ns()
        result = retrieve(index, actor, (source, target), count_tokens=stub_tokens)
        timings.append((perf_counter_ns() - start) // 1000)
        tally["peak_units"] = max(tally["peak_units"], result.tokens)
        tally["repairs"] += result.repairs
        if expected is None:
            tally["prohibited"] += 1
            ok = result.clarify and result.release is None and result.tokens == 0
            tally["abstained"] += int(ok)
        else:
            tally["required"] += 1
            ok = (
                result.release == release
                and list(result.path) == doc["paths"][expected]
                and 0 < result.tokens <= 2048
            )
            tally["complete"] += int(ok)
        if not ok or result.repairs != repairs:
            failed.append(case)
    ordered = sorted(timings)
    return dict(
        **tally,
        failed=failed,
        p50_us=ordered[ceil(0.5 * len(ordered)) - 1],
        p95_us=ordered[ceil(0.95 * len(ordered)) - 1],
    )


if __name__ == "__main__":
    print(
        f"PASS R11 reviewed digests. {len(validation()['cases'])} retrieval validation cases. Holdout not scored."
    )
