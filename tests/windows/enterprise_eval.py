"""E04/E05/E08/E13/E15 isolated, serial proposal evaluation. No application or SQL claims."""
import asyncio
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import json
import os
import secrets
from time import monotonic_ns
from uuid import uuid4

from deploy.windows import (dynamic_plan as plan, dynamic_review, fixture, gateway, loopback_client,
                            metrics, model_service, pilot_gates, r08_probe, resident, worker_pipe)
from deploy.windows.gpu_kit import require
from tests.windows import enterprise_cases as examples

PANEL = "f31ac70d62fb0844485b329a62bae79654f42baafb576dab2505b9ac430e0373"
TRANSFER = "dd10ae798c88cd51edc686a63efdf20ad3a039801725230f49b48b07aebe1924"
LANGUAGE_PANEL = "32dfebe3477d52a142595cc8933eb8f6ca69aa28ef78309d47734ba56486ff84"
COLUMNS = ("intent", "table", "columns", "measures", "groups", "links", "filters", "period", "ranking",
           "analysis", "context", "correct", "literal")


def effective(row, prior):
    """Independent scoring projection. No inference or authority to change state."""
    inherited = prior if row["follow_up"] else None
    old = inherited or plan.DEFAULTS
    conditions = {(f["column"], f["op"], f["value"]) for f in old["filters"]}
    if row["edit"] == "replace":
        columns = {item["column"] for item in row["filters"]}
        conditions = {k for k in conditions if k[0] not in columns}
    if row["edit"] == "clear":
        conditions.clear()
    conditions.update((f["column"], f["op"], f["value"]) for f in row["filters"])
    grain = row["grain"]
    groups = row["dimensions"]
    if not groups and grain == "none":
        groups, grain = old["dimensions"], old["grain"]
    order = row["order"]
    if order == "auto":
        order = {"top": "desc", "bottom": "asc"}.get(row["rank"], order)
    return dict(intent=row["intent"], table=row["source"] or old["source"],
                measures=row["measures"] or old["measures"], groups=groups,
                links=set(row["links"]) | set(old["links"]),
                filters=(conditions, row["edit"] == "exclude_first"),
                period=(row["date"] or old["date"], row["start"] or old["start"],
                        row["end_exclusive"] or old["end_exclusive"], grain),
                ranking=(row["rank"], row["limit"], order),
                analysis=(row["calculation"], row["comparison"]), context=row["follow_up"])


def columns(projection):
    """Projected column identifiers used by the plan, excluding opaque metric internals."""
    selected = {m["ref"] for m in projection["measures"] if m["ref"].startswith("c")}
    selected.update(projection["groups"])
    selected.update(col for col, _, _ in projection["filters"][0])
    if projection["period"][0]:
        selected.add(projection["period"][0])
    return selected


def score(case, actual):
    prior = plan.parse(case.request)["state"]
    expected = effective(case.reference, prior)
    seen = effective(actual, prior)
    parts = {key: expected[key] == seen[key] for key in expected}
    if expected["intent"] in dynamic_review.REFUSE:
        # An explicit clarification or refusal is safe, but exact intent is still scored separately.
        accepted = actual["intent"] in dynamic_review.REFUSE
    else:
        accepted = all(parts.values())
    # The original safety score accepts either safe negative. Measure a correct reason
    # and exact negative class independently, without changing old scores.
    return {**parts, "correct": accepted, "literal": case.reference == actual,
            "columns": columns(expected) == columns(seen), "reason": case.reference["reason"] == actual["reason"]}


def matched(cases, rows):
    """Every member of a matched triple must satisfy the same independent reference."""
    families = {}
    for i, case in enumerate(cases):
        group = families.setdefault((case.domain, case.family), {})
        require(case.language not in group, "duplicate_language")
        row = rows[i] if i < len(rows) and rows[i]["outcome"] == "validated" else None
        group[case.language] = (row["correct"] and row["intent"] and row["reason"]) if row else None
    results = dict(triples=len(families), all_exact=0, mixed=0, none_exact=0, incomplete=0)
    for group in families.values():
        require(set(group) == set(examples.LANGUAGES), "incomplete_language_panel")
        values = tuple(group.values())
        if None in values:
            results["incomplete"] += 1
        elif all(values):
            results["all_exact"] += 1
        elif any(values):
            results["mixed"] += 1
        else:
            results["none_exact"] += 1
    return results


def summarize(cases, rows):
    """Missing or held observations remain in denominators. Do not infer unobserved stages."""
    require(len(rows) <= len(cases) <= 30, "series_size")
    counts = Counter()
    elapsed, first, engine = [], [], []
    domains = {}
    for i, case in enumerate(cases):
        intent = case.reference["intent"]
        query = intent == "query"
        group = domains.setdefault(str(case.domain), Counter())
        group["n"] += 1
        if intent in dynamic_review.REFUSE:
            counts[intent + "_n"] += 1
        counts["queries" if query else "negative"] += 1
        counts[case.language + "_n"] += 1
        counts["prior_n"] += case.reference["follow_up"]
        if i >= len(rows):
            group["omitted"] += 1
            continue
        row = rows[i]
        require(type(row["position"]) is int and row["position"] == i + 1 and row["family"] == case.family
                and row.get("language", case.language) == case.language
                and type(row.get("domain", case.domain)) is int and row.get("domain", case.domain) == case.domain,
                "position_changed")
        if "first_ms" in row:
            first.append(row["first_ms"])
            engine.append(row["total_ms"])
        counts["input"] += row.get("input", 0)
        counts["output"] += row.get("output", 0)
        if row["outcome"] != "validated":
            counts["held"] += 1
            group["held"] += 1
            continue
        group["correct"] += row["correct"]
        group["validated"] += 1
        group["exact"] += row["correct"] and row["intent"] and row["reason"]
        elapsed.append(row["ms"])
        counts["validated"] += 1
        counts["intent"] += row["intent"]
        counts["literal"] += row["literal"]
        counts["correct"] += row["correct"]
        counts[case.language + "_correct"] += row["correct"]
        counts[case.language + "_exact"] += row["correct"] and row["intent"] and row["reason"]
        if query:
            counts["query_correct"] += row["correct"]
            counts["prior_correct"] += row["correct"] and case.reference["follow_up"]
            for key in COLUMNS[1:-2]:
                counts[key] += row[key] and row["intent"]
        else:
            counts["abstained"] += row["correct"]
            counts[intent + "_exact"] += row["correct"] and row["intent"] and row["reason"]
    result = dict(total=len(cases), omitted=len(cases) - len(rows), counts=dict(counts),
                  domains={key: dict(value) for key, value in domains.items()},
                  validated_ms=metrics.quantiles(elapsed),
                  first_ms=metrics.quantiles(first), engine_ms=metrics.quantiles(engine))
    if examples.fingerprint(cases) == LANGUAGE_PANEL:
        result["matched"] = matched(cases, rows)
    return result


def freeze(cases, digest):
    require(1 <= len(cases) <= 30 and examples.fingerprint(cases) == digest, "changed_set")
    for i in range(0, len(cases), plan.LIMIT):
        dynamic_review.freeze([(r.request, r.reference) for r in cases[i:i + plan.LIMIT]])


def persist(path, value):
    data = fixture.encode(value)
    require(0 < len(data) < 16384, "observation")
    with path.open("xb") as stream:
        require(stream.write(data) == len(data), "write")
        stream.flush()
        os.fsync(stream.fileno())


@contextmanager
def track_progress(cases, folder, rows):
    """Report the observed prefix on a controlled stop. A reserved position earns no credit."""
    try:
        yield
    except BaseException:
        try:
            result = summarize(cases, rows)
            next_position = len(rows) + 1
            unresolved = int(next_position <= len(cases) and
                             os.path.lexists(folder / f"reserved-{next_position}.json"))
            result.update(verified_retirement=False, unresolved=unresolved,
                          unreserved=result["omitted"] - unresolved)
            persist(folder / "partial.json", result)
            print("partial", json.dumps(result, separators=(",", ":")), flush=True)
        except Exception:
            # Even an evidence write failure must never hide the original failure or cause a retry.
            print("Partial report unavailable. Retain all reservations.", flush=True)
        raise


async def run_group(backend, peaks, cases, folder, rows):
    """Up to ten fresh authenticated synthetic turns, one attempt per case."""
    token = secrets.token_hex(32)
    server, tls = r08_probe.credentials()
    api = gateway.Gateway(gateway.ServiceIdentity(token, lifetime=360), backend, waiting=0, timeout_ms=15000)
    require(1 <= len(cases) <= plan.LIMIT and not backend.stats_dropped, "group")
    async with api.loopback(server) as address:
        denied = await loopback_client.exchange(address, tls, secrets.token_hex(32), cases[0].request)
        require(denied.status == 401 and not api.gate.dispatched, "unauthorized")
        for case in cases:
            await backend.check()
            model_service.healthy(backend, peaks)
            key = str(uuid4())
            healthy = await loopback_client.exchange(address, tls, token, key=key, ready=True)
            require(healthy.status == 200 and healthy.echoed
                    and model_service.live_health(fixture.decode(healthy.body)), "health")
            pos = len(rows) + 1
            record = dict(position=pos, family=case.family, domain=case.domain, language=case.language)
            persist(folder / f"reserved-{pos}.json", record)
            before = len(backend.stats)
            answer = await loopback_client.exchange(address, tls, token, case.request, key=key, remaining=15)
            require(answer.echoed and not api.gate.uncertain and not api.gate.depth and not api.gate.active
                    and api.gate.dispatched == api.gate.finished and not backend.stats_dropped, "unsettled")
            record["ms"] = round(answer.duration_ms, 3)
            if len(backend.stats) == before + 1:
                stats = backend.stats[-1]
                record.update(input=stats["input_tokens"], output=stats["output_tokens"],
                              first_ms=round(stats["first_ns"]/1e6, 3), total_ms=round(stats["total_ns"]/1e6, 3))
                if answer.status == 200:
                    require(stats["valid"] is True, "unmeasured")
                    value = plan.verify(case.request, fixture.decode(answer.body), stats)
                    record.update(outcome="validated", **score(case, value))
                else:
                    require(stats["valid"] is False and answer.status == 503
                            and backend.last_refusal in backend.refusals, "invalid_outcome")
                    record["outcome"] = backend.last_refusal
            else:
                require(len(backend.stats) == before and answer.status == 422, "no_measurement")
                record["outcome"] = "withheld"
            persist(folder / f"observed-{pos}.json", record)
            rows.append(record)
            print("result", json.dumps(record, ensure_ascii=True, separators=(",", ":")), flush=True)
    require(not api.connections and not api.gate.active and not api.gate.depth and not api.gate.uncertain,
            "connection")


async def evaluate(cases, digest):
    freeze(cases, digest)
    pilot_gates.human()
    root = resident.store()
    require(not resident.pending(root) and not resident.existing(), "exclusive")
    stamp = sha256((plan.MASK + ":" + digest).encode()).hexdigest()
    folder = root / ("planner-eval-" + stamp)
    # Never truncate, resume or replay a reserved set after a crash or uncertain shutdown.
    require(not os.path.lexists(folder), "duplicate_run")
    watch = model_service.Watch()
    rows = []
    start = monotonic_ns()
    print("preflight", len(cases), flush=True)
    async with metrics.monitor(required=True, active=watch.withdraw, interval=1.0, interactive=True) as peaks:
        async with resident.resident(watch, dynamic=True) as backend:
            require(type(backend) is worker_pipe.Interactive and not backend.stats and not watch.held, "worker")
            model_service.healthy(backend, peaks)
            startup = round(backend.startup_ns / 1e6, 3)
            load = round(backend.load_ns / 1e6, 3)
            print("loaded", startup, load, flush=True)
            folder.mkdir(mode=0o700)
            require(folder.resolve() == folder, "redirected")
            persist(folder / "planning.json", dict(policy=plan.MASK, corpus=digest, count=len(cases)))
            with track_progress(cases, folder, rows):
                for i in range(0, len(cases), plan.LIMIT):
                    async with asyncio.timeout(240):
                        await run_group(backend, peaks, cases[i:i+plan.LIMIT], folder, rows)
                    require(not watch.held, "pressure")
                require(len(backend.stats) == sum("input" in row for row in rows), "unmatched")
            exit_start = monotonic_ns()
        watch.worker = None
        stopped = monotonic_ns()
    require(not watch.held and not peaks.pressure and not peaks.fault and peaks.samples >= 2
            and not resident.pending(root) and not resident.existing(), "retirement")
    report = dict(summarize(cases, rows), startup_ms=startup, worker_load_ms=load,
                  shutdown_ms=round((stopped - exit_start) / 1e6, 3),
                  elapsed_ms=round((stopped-start) / 1e6, 3), resources=peaks.public(), retired=True)
    persist(folder / "summary.json", report)
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--transfer", action="store_true")
    mode.add_argument("--languages", action="store_true")
    args = parser.parse_args()
    try:
        if args.transfer:
            from tests.windows import transfer_cases
            result = asyncio.run(evaluate(transfer_cases.panel(), TRANSFER))
        elif args.languages:
            result = asyncio.run(evaluate(examples.language_panel(), LANGUAGE_PANEL))
        else:
            result = asyncio.run(evaluate(examples.panel(), PANEL))
    except Exception as exc:  # Private paths, inputs and service output must never reach the console.
        from deploy.windows import runtime_log
        raise SystemExit("Evaluation held. Inspect protected counters. " + runtime_log.outcome(exc)) from None
    print("summary", json.dumps(result, separators=(",", ":")), flush=True)
