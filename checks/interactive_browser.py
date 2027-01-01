"""Local QA only. A controlled proposal is never evidence of GPU inference."""

import os
import re
import subprocess
import time
from uuid import uuid4

from apps.interactive.wire import Context, Proposal
from checks.interactive_operator import Pipe
from scripts.validation.project import ROOT
from src.kestrel.http.contract import encode


def local_plan(ctx, case):
    src = next(t.id for t in ctx.tables if t.name == "logistics.movements")
    columns = {c.name: c.id for c in ctx.columns if c.table == src}
    doc = {
        "intent": "query",
        "source": src,
        "measures": [{"ref": columns["units"], "aggregate": "sum"}],
        "dimensions": [columns["sku"]],
        "links": [],
        "date": "",
        "grain": "none",
        "start": "",
        "end_exclusive": "",
        "edit": "inherit",
        "filters": [],
        "rank": "none",
        "limit": 0,
        "order": "auto",
        "comparison": "none",
        "calculation": "none",
        "chart": "auto",
        "follow_up": False,
        "reason": "none",
    }
    if case:
        assert ctx.state and ctx.state.source == src
        doc.update(source="", dimensions=[], measures=[], follow_up=True)
        if case == 1:
            option = next(v for v in ctx.values if v.column == columns["sku"] and v.label == "Valve")
            doc.update(edit="add", filters=[{"column": columns["sku"], "op": "eq", "value": option.id}])
        if case == 2:
            doc.update(intent="unsupported", reason="unavailable")
        if case == 3:
            assert len(ctx.state.filters) == 1
            doc.update(measures=[{"ref": src, "aggregate": "count"}])
    return Proposal.model_validate(doc).scoped(ctx)


def local_response(plan):
    return {
        "id": "chatcmpl-" + uuid4().hex,
        "object": "chat.completion",
        "model": "kestrel-4b",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": encode(plan.model_dump()).decode()},
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


def exercise(project, port, session):
    if not re.fullmatch(r"kestrel-live-check-[0-9a-f]{12}", project) or port in (3080, 3180):
        raise ValueError("Isolated browser contract required")
    with Pipe(project) as worker:
        worker.attach(uuid4(), int(time.time()) + 150, 4)
        with subprocess.Popen(
            ["node", "scripts/interactive-check.mjs", str(port)],
            stdin=subprocess.PIPE,
            cwd=ROOT / "apps/web",
            env={
                k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "LC_ALL", "HOME", "TMPDIR"}
            },
        ) as test:
            test.stdin.write(session)
            test.stdin.close()
            stop = time.monotonic() + 100
            n = 0
            try:
                while time.monotonic() < stop and test.poll() is None and n < 4:
                    frame = worker.call("next")
                    if frame == {"event": "idle"}:
                        time.sleep(0.12)
                        continue
                    assert frame["event"] == "request"
                    ctx = Context.read(frame["payload"].encode())
                    plan = local_plan(ctx, n)
                    key = frame["correlation"]
                    assert worker.call("dispatch", correlation=key)["event"] == "reserved"
                    assert worker.call("status", correlation=key)["event"] == "active"
                    result = worker.call(
                        "commit", correlation=key, elapsed_ms=1, reply=local_response(plan)
                    )
                    print("Simulated position", n + 1, result["phase"], flush=True)
                    assert result["phase"] == ("unsupported" if n == 2 else "answered")
                    n += 1
                summary = worker.call("close")
                assert test.wait(timeout=20) == 0 and n == len(summary["receipts"]) == 4
            finally:
                if test.poll() is None:
                    test.terminate()
