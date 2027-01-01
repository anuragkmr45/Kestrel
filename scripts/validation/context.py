"""Exercise the actual Docker ignore matcher with a sterile source tree, without any host data."""

from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.validation.project import ROOT, docker

ACCEPT = {
    "pyproject.toml",
    "uv.lock",
    "checks/bi_grants.py",
    "src/kestrel/worker/pilot.py",
    "src/kestrel/store.py",
    "contracts/api/openapi.yaml",
    "deploy/docker/api/Dockerfile",
    "apps/web/package-lock.json",
    "apps/web/app/page.tsx",
    "apps/web/lib/api/transport.ts",
    "apps/web/lib/api/generated/validation.d.cts",
    "apps/web/scripts/validators.cjs",
    "db/001_core.sql",
    "apps/bi/fixture.sql",
    "analytics/sales/source.sql",
}
REJECT = {
    "apps/web/.next/trace",
    "apps/web/out/index.html",
    "apps/web/next-env.d.ts",
    "apps/web/.env.local",
    "apps/web/lib/api/generated/validation.cjs",
    "apps/web/node_modules/a.ts",
    "apps/bi/uv.lock",
    "checks/capacity.py",
    "deploy/windows/raw.log",
    "deploy/docker/api/.env",
    ".git/config",
    ".private/record",
    ".venv/bin/python",
    ".env",
    "db/backup.dump",
    "src/kestrel/.private/config.py",
    "apps/web/app/secrets/key.ts",
    "src/kestrel/logs/a.py",
    "warehouse/training.csv",
    "parallel/mac/status.json",
    "scripts/database/identity.pem",
    "apps/web/lib/secret.p12",
    "src/kestrel/__pycache__/a.py",
    "apps/web/app/data/fixture.ts",
}


def verify():
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        source = root / "source"
        target = root / "seen"
        for name in ACCEPT | REJECT:
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"marker")
        (source / ".dockerignore").write_bytes((ROOT / ".dockerignore").read_bytes())
        docker(
            "build",
            "--network=none",
            "-f",
            "-",
            "--output",
            "type=local,dest=" + str(target),
            str(source),
            stdin=b"FROM scratch\nCOPY . /\n",
        )
        actual = {str(p.relative_to(target)) for p in target.rglob("*") if p.is_file()}
        if actual - {".dockerignore"} != ACCEPT:
            raise RuntimeError(f"Unexpected context selection {sorted(actual ^ ACCEPT)}")
    print("PASS Docker context,", len(ACCEPT), "source paths,", len(REJECT), "excluded controls")


if __name__ == "__main__":
    verify()
