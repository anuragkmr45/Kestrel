"""Local Chrome and PG17 acceptance for the resident path. No GPU or personal project."""

import os
import re
import subprocess
import time
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from apps.interactive.wire import Context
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
                    require(req["event"] == "request" and n < 11)
                    ctx = Context.read(req["payload"].encode())
                    proposal = local_plan(ctx, 0)
                    key = req["correlation"]
                    require(worker.call("dispatch", correlation=key)["event"] == "reserved")
                    result = worker.call(
                        "commit", correlation=key, elapsed_ms=1, reply=local_response(proposal)
                    )
                    require(result["phase"] == "answered")
                    n += 1
                    digest.update((key + "\n").encode("ascii"))
                require(test.wait(timeout=8) == 0 and n == 11)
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
