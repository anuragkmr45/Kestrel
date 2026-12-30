"""K25. Frozen eligible period family. No live approval or service-time inference."""

from hashlib import sha256
from json import dumps
from pathlib import Path

from src.kestrel.http.contract import decode, encode

ROOT = Path(__file__).resolve().parents[1] / "eval/period/v1"
INPUT = "92041b30fada48c9b6fb62b0682f89b3cf95b5406799803628041afd592a8918"
ORACLE = "d2f9c80fa95157dc5eeb38b63e3960445db744071a26e7d1fdb7b4ae42e2b251"
REQUESTS = "898f9f2ec3a85fc83caec86e5a4775f3ea9a5d699d28803297fd6d6da15552fe"


def read(path, pin):
    with path.open("rb") as stream:
        raw = stream.read(8193)
    if len(raw) > 8192 or sha256(raw).hexdigest() != pin:
        raise ValueError("validation_fixture_changed")
    return decode(raw)


def cases(directory=ROOT):
    return read(directory / "cases.json", INPUT)


def reference(directory=ROOT):
    oracle = read(directory / "oracle.json", ORACLE)
    result = {}
    for version, (name, year) in enumerate(oracle["year"].items(), 1):
        period = dict(start=f"{year}-01-01", end_exclusive=f"{year + 1}-01-01")
        amount = oracle["amounts"][str(year)]
        result[name] = dict(
            state=oracle["common"] | {"period": period},
            version=version,
            rows=[[amount]],
            answer=f"India net revenue in {year} for C was INR {amount}.",
            snapshot=oracle["snapshot"],
            effects=oracle["allowed"],
            role=oracle["role"],
            receipts=1,
        )
    return result


class Requests:
    """Digest actual compact K21 requests, never prompt logs or oracle output."""

    def __init__(self):
        self._hash = sha256()
        self._count = 0

    def add(self, wire):
        if self._count >= 10 or type(wire) is not bytes or not 1 <= len(wire) <= 32768 or b"\n" in wire:
            raise ValueError("unexpected_request")
        self._hash.update(wire + b"\n")
        self._count += 1

    def verify(self):
        if self._count != 10 or self._hash.hexdigest() != REQUESTS:
            raise ValueError("validation_projection_drift")


def same(a, b):
    # JSON value types and array order matter. Object key order does not.
    return dumps(a, sort_keys=True, allow_nan=False) == dumps(b, sort_keys=True, allow_nan=False)


def score(mode, rows):
    """The CPU entry point cannot declare a real paired result."""
    if mode not in ("deterministic", "simulation"):
        raise ValueError("unsupported_run")
    return application_score(rows, model=mode == "simulation")


def application_score(rows, *, model: bool):
    """Score only the observed application. Transport settlement is independent."""
    if type(model) is not bool or type(rows) is not list or len(rows) > 22:
        raise ValueError("unsupported_run")
    encode(rows, 65536)
    expected = reference()
    failures = {}
    durations = []
    transports = [
        event
        for row in rows
        if type(row) is dict and type(row.get("transports")) is list
        for event in row["transports"]
        if type(event) is str
    ]
    # Retain evidence from duplicate or misplaced observations, including
    # uncredited or unresolved generations. Never infer arrival from a probe.
    generation = [v for v in transports if v.startswith(("analysis/", "repair/"))]
    prefix = 0
    fields = 0
    for i, (key, gold) in enumerate(expected.items()):
        row = rows[i] if i < len(rows) else None
        if type(row) is not dict or row.get("id") != key:
            failures[key] = ["missing_or_reordered"]
            continue
        issues = []
        if set(row) != set(gold) | {"id", "elapsed_us", "transports", "correlated"}:
            issues.append("shape")
        for field, value in gold.items():
            if not same(row.get(field), value):
                issues.append(field)
        state = row.get("state")
        if i and type(state) is dict:
            fields += sum(same(state.get(k), v) for k, v in gold["state"].items())
        required = ["health/probe", "analysis/answered"] if i and model else []
        if row.get("transports") != required or row.get("correlated") is not True:
            issues.append("attempts")
        elapsed = row.get("elapsed_us")
        if type(elapsed) is not int or not 1 <= elapsed <= 3_600_000_000:
            issues.append("timing")
        elif i:
            durations.append(elapsed)
        if issues:
            failures[key] = issues
        elif not failures and i:
            prefix += 1
    extra = max(0, len(rows) - len(expected))
    return dict(
        qualified=False,
        passed=not failures and not extra,
        setup_ok="setup" not in failures,
        eligible=10,
        exact=prefix,
        missing=sum(
            kind == ["missing_or_reordered"] for key, kind in failures.items() if key != "setup"
        ),
        fields=[fields, 90],
        probes=transports.count("health/probe"),
        generation_records=len(generation),
        answered=sum(x.endswith("/answered") for x in generation),
        unsettled=sum(x.endswith(("/issued", "/unknown")) for x in generation),
        extra=extra,
        failures=failures,
        # nearest-rank p95 of ten dependent client intervals is their maximum.
        p95_client_us=max(durations) if len(durations) == 10 and not extra and not failures else None,
    )
