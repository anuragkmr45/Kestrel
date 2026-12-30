"""Check actual v3 tokenizer admission on bounded projections. No database or model access."""
from copy import deepcopy
import json
import subprocess
import sys

from . import catalogue_scope, dynamic_plan as plan, fixture, proposal, template_probe, token_budget
from .template_probe import require

# Synthetic ordinal space only. The Mac independently tests real search, withdrawal and query execution.
SIZES = (10, 100, 1000, 10000)
FIELDS = {"samples", "tables", "columns", "links", "min_input", "max_input", "max_metadata",
          "max_state", "max_recent", "over_metadata", "over_history", "below_budget", "state_revoked"}


def projection(n):
    require(type(n) is int and n in SIZES)
    tables, cols, links = [], [], []
    for role, ordinal in enumerate((n, n // 2, n // 4), 1):
        entity = f"t{role}"
        tables.append(dict(id=entity, name=f"group_{ordinal // 100}.relation_{ordinal}",
                           description="synthetic metadata", kind="view" if role == 3 else "table"))
        for offset in range(4):
            index = (role - 1) * 4 + offset + 1
            cols.append(dict(id=f"c{index}", table=entity, name=f"attribute_{ordinal * 50 - offset}",
                             type=("integer", "integer", "date", "number")[offset],
                             description="synthetic metadata", unit="kg" if offset == 3 else "",
                             roles=(["group"], ["filter"], ["date"], [])[offset],
                             aggregates=["sum", "avg"] if offset == 3 else []))
        if role > 1:
            links.append(dict(id=f"j{role-1}", left=f"c{index-6}", right=f"c{index-3}", kind="many_one"))
    state = plan.DEFAULTS | dict(source="t1", measures=[dict(ref="m1", aggregate="metric")],
                                 dimensions=["c9"], links=["j1", "j2"], date="c3", grain="week")
    return dict(version=3, snapshot=f"view-{n}", question="context", today="2028-08-14", locale="en",
                timezone="UTC", summary="", recent=["previous"], state=state,
                budget=dict(input=6144, output=2048, rows=50),
                capabilities=list(catalogue_scope.CAPABILITIES), tables=tables, columns=cols, links=links,
                metrics=[dict(id="m1", table="t1", name="quantity", definition="total per event v2",
                              unit="kg", date="c3", dimensions=["c1", "c5", "c9"])],
                values=[dict(id="v1", column="c2", label="12")])


def measure(tokenizer):
    def prepare(data):
        return plan.prepare(tokenizer, proposal.request(data))

    def rejects(data, code):
        try:
            prepare(data)
        except fixture.Rejected as exc:
            require(exc.code == code)
            return 1
        raise ValueError("expected_rejection")

    jobs = [prepare(projection(n)) for n in SIZES]
    data = projection(SIZES[-1])
    # A larger row limit never compensates for a budget exceeded by one token.
    exact = len(jobs[-1].ids)
    budget = dict(data["budget"], input=exact)
    require(len(prepare(data | dict(budget=budget)).ids) == exact)
    over = deepcopy(data)
    for row in over["columns"]:
        row["description"] = " 岸" * 80
    history = data | dict(summary=" y" * 250, recent=[" z" * 250] * 3, question=" x" * 250)
    return dict(samples=len(jobs), tables=3, columns=12, links=2,
                min_input=min(len(j.ids) for j in jobs), max_input=max(len(j.ids) for j in jobs),
                max_metadata=max(j.sections["schema"] for j in jobs),
                max_recent=max(j.sections["recent_and_summary"] for j in jobs),
                max_state=max(j.sections["instructions_and_state"] for j in jobs),
                over_metadata=rejects(over, "input_budget"), over_history=rejects(history, "input_budget"),
                below_budget=rejects(data | dict(budget=dict(budget, input=exact-1)), "input_budget"),
                state_revoked=rejects(data | dict(metrics=[]), "invalid_fields"))


def report(raw):
    row = fixture.decode(raw, 1024)
    require(set(row) == FIELDS and all(type(n) is int and n > 0 for n in row.values()))
    require([row[k] for k in ("samples", "tables", "columns", "links")] == [len(SIZES), 3, 12, 2])
    require(all(row[k] == 1 for k in ("over_metadata", "over_history", "below_budget", "state_revoked")))
    require(row["min_input"] <= row["max_input"])
    token_budget.enforce_count(row["max_input"], 2048)
    for key, limit in (("max_metadata", "schema"), ("max_recent", "recent_and_summary"),
                       ("max_state", "instructions_and_state")):
        require(row[key] <= fixture.PROFILE["allocations"][limit])
    return dict(row, synthetic=True, live_model=False, retrieval_tested=False)


if __name__ == "__main__":
    if sys.argv[1:] == ["--cpu"]:
        template_probe.check_receiver()
        print(json.dumps(measure(token_budget.load_local("/tokenizer")), sort_keys=True))
    elif not sys.argv[1:]:
        try:
            print(json.dumps(report(template_probe.invoke("dynamic_budget")), sort_keys=True))
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            sys.exit("Dynamic budget check held. Inspect local tokenizer, metadata and token budgets.")
    else:
        sys.exit("No host options accepted")
