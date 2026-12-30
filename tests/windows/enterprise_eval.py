"""E04/E05/E08/E13/E15 isolated, serial proposal evaluation. No application or SQL claims."""
import asyncio
from collections import Counter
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
COLUMNS = ("intent", "table", "measures", "groups", "links", "filters", "period", "ranking",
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
    return {**parts, "correct": accepted, "literal": case.reference == actual}


def summarize(cases, rows):
    """Missing or held observations remain in denominators. Do not infer unobserved stages."""
    require(len(rows) <= len(cases) <= 30, "series_size")
    counts = Counter()
    elapsed = []
    for i, case in enumerate(cases):
        query = case.reference["intent"] == "query"
        counts["queries" if query else "negative"] += 1
        counts[case.language + "_n"] += 1
        counts["prior_n"] += case.reference["follow_up"]
        if i >= len(rows):
            continue
        row = rows[i]
        require(row["position"] == i + 1 and row["family"] == case.family, "position_changed")
        counts["input"] += row.get("input", 0)
        counts["output"] += row.get("output", 0)
        if row["outcome"] != "validated":
            counts["held"] += 1
            continue
        elapsed.append(row["ms"])
        counts["validated"] += 1
        counts["intent"] += row["intent"]
        counts["literal"] += row["literal"]
        counts["correct"] += row["correct"]
        counts[case.language + "_correct"] += row["correct"]
        if query:
            counts["query_correct"] += row["correct"]
            counts["prior_correct"] += row["correct"] and case.reference["follow_up"]
            for key in COLUMNS[1:-2]:
                counts[key] += row[key] and row["intent"]
        else:
            counts["abstained"] += row["correct"]
    return dict(total=len(cases), omitted=len(cases) - len(rows), counts=dict(counts),
                validated_ms=metrics.quantiles(elapsed))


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
    args = parser.parse_args()
    try:
        if args.transfer:
            from tests.windows import transfer_cases
            result = asyncio.run(evaluate(transfer_cases.panel(), TRANSFER))
        else:
            result = asyncio.run(evaluate(examples.panel(), PANEL))
    except Exception as exc:  # Private paths, inputs and service output must never reach the console.
        from deploy.windows import runtime_log
        raise SystemExit("Evaluation held. Inspect protected counters. " + runtime_log.outcome(exc)) from None
    print("summary", json.dumps(result, separators=(",", ":")), flush=True)
