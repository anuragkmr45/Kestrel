"""Static shell only. No identity, API, data, credentials or live route."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

from scripts.validation.compose_core import require
from scripts.validation.project import ROOT, disposable, loopback

# Linux reports TCP 3080 as port 0C08. Count sockets inside this one
# disposable gateway. Never export addresses or socket identities.
SAMPLE = """
const fs = require('node:fs')
let peak=0, samples=0
const timer=setInterval(()=>{
  const n=fs.readFileSync('/proc/net/tcp','utf8').split('\\n')
      .filter(row=>row.trim().split(/\\s+/)[1]?.endsWith(':0C08') &&
        row.trim().split(/\\s+/)[3]==='01').length
  peak=Math.max(n,peak)
  if (++samples===300) {clearInterval(timer);console.log(peak)}
}, 30)
"""


def main():
    port = loopback()
    with (
        disposable("compose.test.yaml", KESTREL_WEB_PORT=port) as trial,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        run = trial.compose
        run("up", "-d", "--no-build", "--pull", "never", "--no-deps", "--wait", "web")
        require(len(run("ps", "-q").stdout.splitlines()) == 1, "isolated static shell")
        peak = pool.submit(run, "exec", "-T", "web", "node", "-e", SAMPLE, timeout=25)
        test = subprocess.run(
            ["node", "scripts/entry.mjs", "http://127.0.0.1:" + port],
            cwd=ROOT / "apps/web",
            capture_output=True,
            timeout=70,
        )
        high = int(peak.result().stdout)
        require(len(test.stdout) < 512, "bounded measurements")
        counts = json.loads(test.stdout)
        require(
            set(counts)
            == {"guarded", "ready", "external", "failures", "brokenScripts", "resets", "errors"}
            and all(type(n) is int and 0 <= n <= 1000 for n in counts.values()),
            "anonymous counts",
        )
        print("OBS entry peak connections", high, counts, flush=True)
        require(
            test.returncode == 0
            and counts["guarded"] == counts["ready"] == 20
            and high <= 96
            and all(n == 0 for k, n in counts.items() if k not in ("guarded", "ready")),
            "all pages active",
        )
    print("PASS 20 isolated signed-out contexts, empty native form data, no API")


if __name__ == "__main__":
    main()
