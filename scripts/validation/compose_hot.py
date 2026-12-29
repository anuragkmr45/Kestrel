"""Exercise dev Fast Refresh using a temporary copy instead of editing a live checkout."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from scripts.validation.project import ROOT, disposable, loopback


def verify():
    private = ROOT / ".private"
    private.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kestrel-hmr-", dir=private) as temporary:
        work = Path(temporary)
        source = work / "app"
        source.mkdir()
        for name in ("page.tsx", "layout.tsx", "comparison.tsx", "workspace.css"):
            shutil.copyfile(ROOT / "apps/web/app" / name, source / name)
        extra = work / "test.json"
        extra.write_text(
            json.dumps(
                {
                    "services": {
                        "web": {
                            "volumes": [
                                {
                                    "type": "bind",
                                    "source": str(source),
                                    "target": "/app/app",
                                    "read_only": True,
                                    "bind": {"create_host_path": False},
                                }
                            ]
                        }
                    }
                }
            )
        )
        port = loopback()
        with disposable("compose.mac.yaml", str(extra), KESTREL_WEB_PORT=port) as trial:
            trial.compose("up", "-d", "--wait", "web")
            subprocess.run(
                ["node", "scripts/hot.mjs", "http://127.0.0.1:" + port, str(source / "page.tsx")],
                check=True,
                cwd=ROOT / "apps/web",
                timeout=90,
            )


if __name__ == "__main__":
    verify()
