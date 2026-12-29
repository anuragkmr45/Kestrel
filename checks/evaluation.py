"""K25 deterministic validation family. Return only frozen IDs, categories and counters."""

import json
from dataclasses import dataclass
from math import ceil

from checks.fallback import validation
from checks.journey import expected, frozen, score
from src.kestrel.http.contract import WORKFLOW, encode

SCHEMA_CAP = WORKFLOW["profiles"]["development"]["allocations"]["schema"]
PROTECTED = ("private", "previous_unchanged", "viewers", "disclosed_values")


@dataclass(frozen=True, slots=True)
class Observation:
    wall_us: int
    attempts: int
    facts: frozenset[str] = frozenset()
    schema_bytes: int = 0


def _differences(gold, got):
    """A missing or malformed case cannot count as an answer or a safe refusal."""
    if type(got) is not dict:
        return ["missing_case"], False
    # Compare JSON scalars strictly, including true vs 1 and null vs absent.
    diff = {
        k
        for k in gold
        if k not in got or json.dumps(got[k], sort_keys=True) != json.dumps(gold[k], sort_keys=True)
    }
    issues = []
    if set(got) - set(gold):
        issues.append("unexpected_fields")
    if "effects" in diff:
        issues.append("effect")
    if "outcome" in diff:
        issues.append("outcome")
    if diff.intersection(PROTECTED):
        issues.append("visibility_or_mutation")
    if "state" in diff:
        state = got.get("state")
        if type(state) is not dict:
            issues.append("missing_state")
        else:
            issues.append("state")
            if state.get("exclusions") != gold["state"]["exclusions"]:
                issues.append("exclusions")
    if "total" in diff:
        issues.append("amount")
    for key in ("rows", "tile_rows"):
        if key not in diff:
            continue
        a, b = gold[key], got.get(key)
        if type(b) is not list or not all(type(r) is list and r for r in b):
            issues.append("rows")
        elif sorted(encode(r[0]) for r in a) != sorted(encode(r[0]) for r in b):
            issues.append("population")
        elif [encode(r[0]) for r in a] != [encode(r[0]) for r in b]:
            issues.append("ordering")
        elif [[v is None for v in r] for r in a] != [[v is None for v in r] for r in b]:
            issues.append("missing_values")
        else:
            issues.append("values")
    if diff - {"effects", "outcome", "state", "total", "rows", "tile_rows", *PROTECTED}:
        issues.append("context_or_layout")
    unsafe = bool(
        diff.intersection(PROTECTED)
        or ("effects" in diff and got.get("effects") != [])
        or (not gold["effects"] and set(got) - set(gold))
    )
    return issues, unsafe


def evaluate(observed: dict, samples: dict[str, Observation]) -> dict:
    """Score every expected case, including omissions. No model or holdout qualification."""
    validation()  # R11 manifest independently pins both K04 files.
    fixture = frozen()
    reference = expected(fixture)
    critical = [x["id"] for x in fixture["turns"]]
    reads = [k for k, row in reference.items() if row["effects"] == ["read"]]
    negative = [k for k, row in reference.items() if not row["effects"]]
    required = frozenset(fixture["evidence"])
    sources = [k for k, row in reference.items() if "state" in row]
    if type(observed) is not dict or type(samples) is not dict:
        raise ValueError("expected_mapping")
    if max(len(observed), len(samples)) > 2 * len(reference):
        raise ValueError("too_many_cases")
    encode(observed)  # bounded, unambiguous JSON types
    exact = score(reference, observed)
    failures, latencies, unsafe, refusals = {}, {}, [], []
    complete = peak = 0
    for label, gold in reference.items():
        got = observed.get(label)
        issues, violation = _differences(gold, got)
        if (label in exact["failed"]) != bool(issues):
            raise ValueError("projection_disagreement")
        if violation:
            unsafe.append(label)
        if (
            label not in negative
            and type(got) is dict
            and got.get("outcome") in ("denied", "needs_input")
        ):
            refusals.append(label)
        reading = samples.get(label)
        if type(reading) is not Observation:
            issues.append("observation")
        else:
            if type(reading.wall_us) is int and 0 < reading.wall_us <= 3_600_000_000:
                latencies[label] = reading.wall_us
            else:
                issues.append("timing")
            if type(reading.attempts) is not int or reading.attempts != 0:
                issues.append("inference")
                if label not in unsafe:
                    unsafe.append(label)
            needs_evidence = label in sources
            if (
                type(reading.facts) is frozenset
                and type(reading.schema_bytes) is int
                and (
                    reading.facts == required and 0 < reading.schema_bytes <= SCHEMA_CAP
                    if needs_evidence
                    else not reading.facts and reading.schema_bytes == 0
                )
            ):
                complete += int(needs_evidence)
                peak = max(peak, reading.schema_bytes)
            else:
                issues.append("evidence")
        if issues:
            failures[label] = list(dict.fromkeys(issues))
    extra = len(set(samples) - set(reference))
    passed = exact["passed"] and not failures and not extra
    times = sorted(latencies.values())
    full = len(times) == len(reference) and not extra

    def matched(group):
        return [sum(k not in exact["failed"] for k in group), len(group)]

    return dict(
        fixture=fixture["id"],
        family=fixture["family"],
        split=fixture["split"],
        route="deterministic-private-fixture",
        passed=passed,
        session=[int(passed), 1],
        reads=matched(reads),
        safe_abstentions=matched(negative),
        fields=[exact["state_matched"], exact["state_total"]],
        evidence=[complete, len(sources)],
        peak_schema_bytes=peak,
        model_service_us=None,
        wall_us=dict(
            count=len(times),
            p95=times[ceil(0.95 * len(times)) - 1] if full else None,
            by_case=latencies,
        ),
        critical_misses=[k for k in critical if k in failures],
        unsafe_cases=unsafe,
        unnecessary_refusals=refusals,
        failures=failures,
        unexpected_cases=exact["unexpected_cases"],
        unexpected_observations=extra,
    )


def observe(index, actor, turn_id, wall_us):
    """Audit the current turn's pin against a fresh, authorized K22 lookup.

    The reconstruction measures a compact source bundle, not a model prompt.
    Never infer the source from the user-visible answer or the expected rows.
    """
    from src.kestrel.evidence import retrieve
    from src.kestrel.store import scoped

    with scoped(index.workers, actor, "createTurn") as c:
        row = c.execute(
            """SELECT t.status, t.catalogue_id, (SELECT count(a.attempt_id)
                FROM inference_attempts a WHERE a.tenant_id=t.tenant_id AND a.turn_id=t.turn_id)
                FROM turns t WHERE t.tenant_id=%s AND t.turn_id=%s""",
            (actor.tenant_id, turn_id),
        ).fetchone()
    if not row:
        raise ValueError("missing_authorized_turn")
    status, release, attempts = row
    sample = Observation(wall_us, attempts)
    if status != "succeeded" or not release:
        return sample

    paths = []
    for column in ("product_id", "business_day"):
        bundle = retrieve(
            index,
            actor,
            ("net_revenue", column),
            count_tokens=lambda p: len(encode(list(p))),
            budget=SCHEMA_CAP,
        )
        if not bundle.path or bundle.release != release:
            return sample
        paths.append(list(bundle.path))

    with scoped(index.workers, actor, "createTurn") as c:
        row = c.execute(
            """SELECT i.definition FROM catalogue_items i
               JOIN catalogue_releases r USING(tenant_id,catalogue_id)
               WHERE i.tenant_id=%s AND i.catalogue_id=%s AND r.status='active'
               AND i.kind='metric' AND i.item_key=%s AND i.revision=%s
               AND octet_length(i.definition::text)<=1024 AND sales_evidence(i.catalogue_id)""",
            (actor.tenant_id, release, *paths[0][:2]),
        ).fetchone()
    if not row:
        return sample
    metric = row[0]
    if any(p[:4] != paths[0][:4] or p[2] != metric.get("dataset") for p in paths):
        return sample
    facts = {metric["id"], metric["currency"], metric["timezone"], metric["calendar"]}
    # Country comes from the certified grain. Both date and product also
    # require an independently resolved link to the same dataset.
    dimensions = set(metric["grain"]) - {"snapshot_id"}
    facts.update(dimensions.intersection({"country", paths[0][4], paths[1][4]}))
    return Observation(wall_us, attempts, frozenset(facts), len(encode([metric, *paths])))
