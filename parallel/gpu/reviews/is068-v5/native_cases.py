"""Independent synthetic alias cases; no assessment data or runtime examples."""
from copy import deepcopy

from deploy.windows import dynamic_plan as plan, dynamic_probe, fixture, proposal


def base(domain=0):
    context = dynamic_probe.metadata()
    table, measure, group, metric = (
        ("lab.measurement_log", "reading_extent", "department", "registered_reading"),
        ("care.duration_windows", "eligible_duration", "division", "registered_duration"),
        ("marine.port_calls", "berth_occupancy", "terminal", "registered_occupancy"),
    )[domain]
    context["tables"][0]["name"] = table
    context["columns"][1]["name"] = measure
    context["columns"][2]["name"] = group
    context["metrics"][0]["name"] = metric
    context["metrics"][0]["definition"] = "Approved measurement per authorized observation"
    context["question"] = "Show " + metric.replace("_", " ") + " by " + group
    return context


def column(label="gauge level", key="c2"):
    return {"column": key, "label": label, "provenance": "approved_catalogue_alias"}


def metric(label="calibrated reading", key="m1"):
    return {"metric": key, "label": label, "provenance": "approved_metric_alias"}


def wrap(context, columns=(), metrics=(), *, version=5):
    four = {"version": 4, "context": deepcopy(context), "column_aliases": list(columns)}
    envelope = {"version": 5, "base_v4": four, "metric_aliases": list(metrics)}
    return proposal.request(context if version == 3 else four if version == 4 else envelope)


def answer(ref="m1", operation="metric"):
    return dict(plan.DEFAULTS, source="t1", dimensions=["c3"],
                measures=[{"ref": ref, "aggregate": operation}])


def positive_cases():
    rows = []
    for domain in range(3):
        context = base(domain)
        for version in (3, 4):
            rows.append((f"domain{domain}-canonical-v{version}", wrap(context, version=version), answer()))
        context["question"] = "Show calibrated reading by " + context["columns"][2]["name"]
        rows.append((f"domain{domain}-metric-v5", wrap(context, metrics=[metric()]), answer()))
        context["question"] = "Minimum gauge level by " + context["columns"][2]["name"]
        rows.append((f"domain{domain}-column-v4", wrap(context, [column()], version=4), answer("c2", "min")))
    for label, operation, question in (
            ("averaged-alias", "avg", "Give the averaged standard amplitude by department"),
            ("summed-up-alias", "sum", "Give the summed up standard amplitude by department")):
        context = base()
        context["columns"][1]["aggregates"].append("sum")
        context["question"] = question
        rows.append((label, wrap(context, [column("standard amplitude")], version=4), answer("c2", operation)))
    context = base()
    context["question"] = "Count records with missing gauge level"
    expected = dict(plan.DEFAULTS, source="t1", measures=[{"ref": "t1", "aggregate": "count"}],
                    edit="add", filters=[{"column": "c2", "op": "is_null", "value": ""}])
    rows.append(("null-row-count-alias", wrap(context, [column()], version=4), expected))
    context = base()
    context["columns"][1]["aggregates"].append("count")
    context["question"] = "Count gauge level values by department"
    rows.append(("nonnull-column-count-alias", wrap(context, [column()], version=4), answer("c2", "count")))
    return rows


def collision():
    context = base()
    context["question"] = "Show settled reading by department"
    context["metrics"].append(context["metrics"][0] | {"id": "m2", "name": "alternate_reading"})
    return wrap(context, metrics=[metric("settled reading"), metric("settled reading", "m2")])


def column_collision():
    context = base()
    context["question"] = "Minimum gauge level"
    context["columns"].append(context["columns"][1] | {"id": "c4", "name": "secondary_extent"})
    return wrap(context, [column(), column(key="c4")], version=4)


def maximum(label_style="ordinary"):
    context = base()
    for i in range(4, 19):
        context["columns"].append({"id": f"c{i}", "table": "t1", "name": f"attribute_{i}",
                                   "type": "text", "unit": "", "description": "",
                                   "roles": ["group", "filter"], "aggregates": ["count_distinct"]})
    for i in range(2, 9):
        context["metrics"].append(context["metrics"][0] | {"id": f"m{i}", "name": f"registered_profile_{i}"})
    prefix = {"ordinary": "approved phrase ", "rare": "qzxv nrjk wpsf ", "compact": "cue"}[label_style]
    labels = [prefix + str(i) for i in range(6)]
    context["question"] = "Show " + " and ".join(labels)
    columns = [column(label, f"c{i}") for i in range(3, 19) for label in labels]
    metrics = [metric(label, f"m{i}") for i in range(1, 9) for label in labels]
    return wrap(context, columns, metrics)


def inner(payload):
    return fixture.decode(payload["messages"][0]["content"].encode(), 24000)


def replaced(payload, envelope):
    result = deepcopy(payload)
    result["messages"][0]["content"] = fixture.encode(envelope).decode()
    return result


def body_pressure():
    """Legal inner metadata can exceed the outer cap after JSON string escaping."""
    payload = maximum()
    envelope = inner(payload)
    word = (chr(92) + chr(34)) * 12 + " "
    for size in range(8, 161, 8):
        changed = deepcopy(envelope)
        context = changed["base_v4"]["context"]
        for item in context["columns"]:
            item["description"] = (word * 8)[:size]
        for item in context["metrics"]:
            item["definition"] = (word * 12)[:min(size * 3 // 2, 240)]
        result = replaced(payload, changed)
        if (len(result["messages"][0]["content"].encode()) <= 24000
                and len(fixture.encode(result)) > 32768):
            return result
    raise AssertionError("No independently discriminating byte-boundary witness")
