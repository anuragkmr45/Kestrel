"""Local Chrome and PG17 acceptance for the resident path. No GPU or personal project."""

import os
import re
import subprocess
import time
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from apps.interactive.wire import Context, Proposal
from checks.interactive_browser import local_plan, local_response
from checks.interactive_operator import Pipe
from checks.ordered import require
from scripts.validation.project import ROOT
from src.kestrel.http.contract import encode


def exercise(project, port, issue):
    require(re.fullmatch(r"kestrel-live-check-[0-9a-f]{12}", project) and port not in (3080, 3180, 3195))
    run = str(uuid4())
    with Pipe(project) as worker:
        start = datetime.now(UTC)
        require(
            worker.call(
                "resident",
                runtime=run,
                start=start.isoformat(),
                end=(start + timedelta(hours=6)).isoformat(),
                until=int(time.time()) + 330,
                epoch=2,
                mode="local_test",
            )
            == {"event": "attached"}
        )
        first = issue()
        require(worker.call("drain") == {"event": "drained"})
        require(
            worker.call("renew", epoch=3, runtime=run, until=int(time.time()) + 660)
            == {"event": "renewed"}
        )
        fresh = issue()
        require(first != fresh)
        with subprocess.Popen(
            ["node", "scripts/resident-check.mjs", str(port)],
            stdin=subprocess.PIPE,
            cwd=ROOT / "apps/web",
            env={
                k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "LC_ALL", "HOME", "TMPDIR"}
            },
        ) as test:
            test.stdin.write(encode([first, fresh]))
            test.stdin.close()
            stop = time.monotonic() + 100
            n = 0
            digest = sha256()
            try:
                while time.monotonic() < stop and test.poll() is None:
                    req = worker.call("next")
                    if req == {"event": "idle"}:
                        time.sleep(0.12)
                        continue
                    require(req["event"] == "request" and n < 13)
                    ctx = Context.read(req["payload"].encode())
                    rejected = n in (4, 5, 8)
                    # Failed edits are hard boundaries, even after an earlier
                    # answer. The next request must stand on its own.
                    if n in (5, 6, 7, 9):
                        require(not ctx.state and not ctx.recent and not ctx.summary)
                    if n == 6:
                        # Guess a fresh table count for the fragmentary follow-up.
                        # It must never inherit a stale metric or emit a new count.
                        ref = ctx.tables[0].id
                        proposal = Proposal.model_validate(
                            {
                                "intent": "query",
                                "source": ref,
                                "measures": [{"ref": ref, "aggregate": "count"}],
                                "dimensions": [],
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
                        ).scoped(ctx)
                    else:
                        proposal = local_plan(ctx, 0)
                    if n == 9:
                        require(not proposal.follow_up)
                    if n >= 11:
                        # Full restatement with a missing continuation flag. The final
                        # turn also changes the operation without a user instruction.
                        require(ctx.state and not proposal.follow_up)
                        label = "Cable" if n == 11 else "Panel"
                        op = next(
                            v
                            for v in ctx.values
                            if v.column == proposal.dimensions[0] and v.label == label
                        )
                        data = proposal.model_dump()
                        data.update(
                            edit="add" if n == 11 else "replace",
                            filters=[{"column": op.column, "op": "eq", "value": op.id}],
                        )
                        if n == 12:
                            data["measures"][0]["aggregate"] = "max"
                        proposal = Proposal.model_validate(data).scoped(ctx)
                    key = req["correlation"]
                    require(worker.call("dispatch", correlation=key)["event"] == "reserved")
                    reply = local_response(proposal)
                    if rejected:
                        reply = {"status": "rejected", "reason": "invalid_plan", "usage": reply["usage"]}
                    result = worker.call("commit", correlation=key, elapsed_ms=1, reply=reply)
                    require(
                        result["phase"]
                        == ("rejected" if rejected else "clarify" if n in (6, 12) else "answered")
                    )
                    digest.update((("rejected:" if rejected else "") + key + "\n").encode("ascii"))
                    n += 1
                require(test.wait(timeout=8) == 0 and n == 13)
            finally:
                if test.poll() is None:
                    test.terminate()
                summary = worker.call("retire", reason="withdrawn")
        require(
            summary
            == {
                "event": "retired",
                "reason": "withdrawn",
                "dispatched": n,
                "accounted": n,
                "pairs_sha256": digest.hexdigest(),
            }
        )
        print("PASS reconciled", n, "isolated dispatches and manual withdrawal")
