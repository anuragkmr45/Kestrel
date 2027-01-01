"""K21 pipe rehearsal with the staged manifest, disposable TLS, loopback and a simulated worker."""
from contextlib import redirect_stdout
import io
import json
import os
import subprocess
import sys
from unittest.mock import patch

from deploy.windows import gpu_kit, live_endpoint, resident
from deploy.windows.gpu_kit import require
from tests.windows import test_live_endpoint


async def rehearsal(seconds, *, ready):
    require(seconds == 300 and os.name == "nt", "windows_only")
    root = resident.store()
    require(not resident.existing() and not resident.pending(root), "busy")
    output = io.StringIO()
    with redirect_stdout(output):
        rows = gpu_kit.verify(root, "4b", resident.MODEL_PIN)
    require(len(rows) == 14 and not output.getvalue(), "unexpected_progress")
    # Even a future dependency printing a lookalike marker cannot signal readiness.
    print(live_endpoint.READY)
    test_live_endpoint.LiveControls.setUpClass()
    case = test_live_endpoint.LiveControls()
    try:
        await case.asyncSetUp()
        report = await case.run_trial(publish=ready)
        require(report["control_sequence"] and case.backend.retired, "sequence")
    finally:
        case.doCleanups()
    return {"verified_files": len(rows), "loopback": True, "simulated": True, "resident": False}


def run():
    child = subprocess.run([sys.executable, "-B", "-E", "-S", "-m", "tests.windows.probe_model_startup", "--child"],
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=150, shell=False)
    require(not child.returncode and not child.stderr and len(child.stdout) <= 512, "child")
    lines = child.stdout.splitlines()
    require(len(lines) == 2 and lines[0] == live_endpoint.READY.encode("ascii"), "protocol")
    require(json.loads(lines[1]) == {"verified_files": 14, "loopback": True, "simulated": True, "resident": False},
            "disposition")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--child"]:
            with patch.object(live_endpoint, "serve", rehearsal):
                print(json.dumps(live_endpoint.supervised(300)))
        else:
            require(len(sys.argv) == 1, "unexpected_argument")
            run()
            print("PASS 14 checked files, first-line readiness, simulated loopback and retirement")
    except Exception:
        sys.exit("Rehearsal held. No private route or model requested.")
