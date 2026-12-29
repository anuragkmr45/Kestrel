"""R02. Match the routes, clients and independently named HTTP tests to the spec."""

import ast
import csv
import re

from src.kestrel.http.contract import OPERATIONS, ROOT
from src.kestrel.http.generated.client import KestrelClient
from src.kestrel.http.routes import create_api


def verify(rows=None):
    if rows is None:
        with (ROOT / "parallel/mac/operations.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
    tests = ast.parse((ROOT / "tests/contract/test_routes.py").read_text())
    named = {node.name for node in ast.walk(tests) if isinstance(node, ast.AsyncFunctionDef)}
    ts = (ROOT / "apps/web/lib/api/generated/client.ts").read_text()
    api = create_api(None, {})  # Only inspect the local route registry.
    routes = {route.operation_id: route for route in api.routes}
    clients = set(re.findall(r"^  (\w+)\(input:", ts, flags=re.M))
    if (
        len(rows) != 15
        or len(routes) != 15
        or len({r["test"] for r in rows}) != 15
        or {r["operation"] for r in rows} != OPERATIONS.keys()
        or clients != OPERATIONS.keys()
    ):
        raise ValueError("Operation inventory mismatch")
    for row in rows:
        name = row["operation"]
        route = routes[name]
        op = OPERATIONS[name]
        bi = "/dashboards/" in op.path
        owner = "BI+BE+UI" if bi else ("DATA+BE+UI" if name == "getResult" else "BE+UI")
        if (
            route.path != op.path
            or route.methods != {op.method}
            or row["handler"] != route.endpoint.__name__
            or row["client"] != name
            or not callable(getattr(KestrelClient, name, None))
            or row["owner"] != owner
            or row["test"] != "test_" + row["handler"]
            or row["test"] not in named
            or row["acceptance"] != ("K32" if bi else "K18")
            or row["implementation"] not in {"K07", "K08", "K14", "K16", "K29", "K31"}
        ):
            raise ValueError(f"R02 mapping drift: {name}")
    print(
        "PASS R02 15 routes, both clients, owners and named contract tests. K18/K32 evidence separate."
    )


if __name__ == "__main__":
    verify()
