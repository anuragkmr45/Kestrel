#!/bin/sh
# A source checkout and pre-staged package caches are required. No bootstrap downloads.
set -eu
cd "$(dirname "$0")/.."
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never NEXT_TELEMETRY_DISABLED=1
export npm_config_offline=true npm_config_audit=false npm_config_fund=false
export PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
unset PYTHONPATH PYTHONHOME PYTHONOPTIMIZE VIRTUAL_ENV UV_PROJECT_ENVIRONMENT
test "$(node -p 'process.versions.node.split(".")[0]')" = 24
uv sync --offline --locked --no-build --inexact
PATH="$PWD/.venv/bin:$PATH"
export PATH
python -B -c 'import sys; assert sys.version_info[:2] == (3, 12) and __debug__'
python -B checks/verify.py
python -B checks/capacity.py --self-test
python -B checks/scope.py
python -B checks/journey.py
python -B -m checks.sales_scope --dataset synthetic_only --environment synthetic_pilot
python -B -m checks.generate --check
python -B -m checks.api_map
python -B -m unittest discover -s tests/contract
(
  cd apps/web
  npm ci --offline --ignore-scripts --no-audit --no-fund
  npm run typecheck
  npm test -- tests/contract.spec.ts --workers=1
  npm run build
)
if [ -n "${KESTREL_PG17_BIN:-}" ]; then
  python -B checks/isolated_pg.py --bin "$KESTREL_PG17_BIN"
fi
