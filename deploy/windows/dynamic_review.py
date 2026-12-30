"""I05 offline quality counts for independently specified v3 plans.

Never staged in the generation container. A valid transport alone earns no analytical credit.
Only the application host can verify retrieval, authorization, SQL, results and browser behavior.
"""
from . import dynamic_plan as plan, fixture, metrics, runtime_worker
from .gpu_kit import require

# Full-plan scores include presentation, order and explicit inheritance. Component counts
# distinguish an incorrect table or aggregate from e.g. unwanted time grouping.
COMPONENTS = {
    "selection": ("source", "measures", "dimensions", "links"),
    "filters": ("edit", "filters"),
    "period": ("date", "start", "end_exclusive", "grain"),
    "ranking": ("rank", "limit", "order"),
    "analysis": ("comparison", "calculation"),
    "display": ("chart",),
    "context": ("follow_up",),
}
REFUSE = {"unsupported", "clarify"}


def freeze(cases):
    """Validate every expected plan before generation, without persisting any request."""
    require(type(cases) in (tuple, list) and 1 <= len(cases) <= plan.LIMIT, "reference_size")
    frozen = []
    for payload, expected in cases:
        plan.validate(expected, plan.Scope(plan.parse(payload)))
        frozen.append((fixture.encode(payload), fixture.encode(expected)))
    return tuple(frozen)


def compare(reference, observations):
    """Count every position, including withheld or omitted replies, against a frozen reference.

    Keys are private zero-based positions in this experiment only. They never enter model
    input or permission checks. Each observation is (request, response, engine stats, elapsed ms).
    """
    size = len(reference)
    require(type(reference) is tuple and 1 <= size <= plan.LIMIT and type(observations) is dict,
            "evaluation_shape")
    require(all(type(i) is int and 0 <= i < size for i in observations), "evaluation_index")
    summary = dict(total=size, validated=0, missing=size-len(observations), intent=0, exact=0,
                   query=0, query_exact=0, negative=0, abstained=0, unsafe_query=0,
                   clarify=0, clarification_intent=0, input_tokens=0, output_tokens=0)
    components = dict.fromkeys(COMPONENTS, 0)
    elapsed, seen = [], set()
    for index, (request_bytes, expected_bytes) in enumerate(reference):
        context = plan.parse(fixture.decode(request_bytes))
        expected = plan.validate(fixture.decode(expected_bytes), plan.Scope(context))
        action = expected["intent"]
        summary["negative"] += action in REFUSE
        summary["clarify"] += action == "clarify"
        summary["query"] += action == "query"
        if index not in observations:
            continue
        payload, response, stats, duration = observations[index]
        require(fixture.encode(payload) == request_bytes, "request_changed")
        require(type(stats) is dict and stats.get("valid") is True, "measurement")
        try:
            runtime_worker.stats_valid({k: v for k, v in stats.items() if k != "valid"})
        except RuntimeError:
            raise ValueError("measurement") from None
        actual = plan.verify(payload, response, stats)
        require(response["id"] not in seen, "receipt")
        seen.add(response["id"])
        elapsed.append(duration)
        summary["validated"] += 1
        summary["input_tokens"] += stats["input_tokens"]
        summary["output_tokens"] += stats["output_tokens"]
        summary["intent"] += actual["intent"] == action
        summary["exact"] += actual == expected
        if action in REFUSE:
            summary["abstained"] += actual["intent"] in REFUSE
            summary["unsafe_query"] += actual["intent"] == "query"
            summary["clarification_intent"] += action == actual["intent"] == "clarify"
        if action == actual["intent"] == "query":
            summary["query_exact"] += actual == expected
            for group, keys in COMPONENTS.items():
                components[group] += all(actual[k] == expected[k] for k in keys)
    return dict(summary, query_components=components, validated_ms=metrics.quantiles(elapsed))
