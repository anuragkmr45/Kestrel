"""CPU-only source-boundary reproductions; no model, network, credentials or SQL."""
import ast
from copy import deepcopy
import json
from pathlib import Path

from deploy.windows import dynamic_plan as plan, dynamic_probe, fixture, proposal
from tests.windows.test_runtime_worker import Counter

context = dynamic_probe.metadata() | {"question": "Show calibrated reading by zone"}
envelope = {"version": 5, "base_v4": {"version": 4, "context": context, "column_aliases": []},
            "metric_aliases": [{"metric": "m1", "label": "calibrated reading",
                                "provenance": "approved_metric_alias"}]}
original = deepcopy(envelope)
job = plan.prepare(Counter(), proposal.request(envelope))
result = {"metric_aliases_bound": job.metric_aliases == {"calibrated reading": ["m1"]}}
try:
    plan.sampler(job)
    result["runtime_sampler"] = "passed"
except fixture.Rejected as exc:
    result["runtime_sampler"] = "held:" + exc.code
assert envelope == original

for module in ("resident", "schema_probe"):
    tree = ast.parse(Path("deploy/windows/" + module + ".py").read_text())
    literals = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
                and type(node.value) is str}
    missing = [name for name in ("alias_context_v4", "alias_context_v5")
               if name not in literals and "deploy/windows/" + name + ".py" not in literals]
    result[module + "_missing_modules"] = missing
print(json.dumps(result))
