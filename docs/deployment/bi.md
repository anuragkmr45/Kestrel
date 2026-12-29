# Private synthetic BI checks

K27 uses the [Apache Superset 6.1.0 release](https://github.com/apache/superset/releases/tag/6.1.0). The native comparison environment is separate from the application and the Linux build. The [upstream dependency pins](https://github.com/apache/superset/blob/6.1.0/requirements/base.txt) supply the compatible Flask-Caching, cachelib and cachetools versions. The distribution's PostgreSQL extra pins psycopg2-binary 2.9.9. Review local license and notice files in each distribution. No external delivery is implied.

## Native comparison on Apple Silicon

Start at the repository root with Python 3.12, uv, OpenSSL, PostgreSQL 17 binaries in the private development directory and the existing root dependency lock. This command uses the connected installation only when staging dependencies. Keep the root application environment intact.

```sh
umask 077
UV_PROJECT_ENVIRONMENT="$PWD/.private/k27/.venv" uv sync --locked --project apps/bi --python .venv/bin/python
uv pip check --offline --python .private/k27/.venv/bin/python
.venv/bin/python -B -m unittest tests.contract.test_bi_visibility
.venv/bin/python -B -m checks.bi_lab
```

The launcher initializes an empty socket-only cluster, installs the existing synthetic warehouse and control migrations, and creates an independent metadata database. Only the BI fixture opts into the two additional private socket mappings. The scoped sales view serves the original 2025 result from the first R06 snapshot. The later snapshot includes a late adjustment. No credentials are passed in command arguments. A private pipe supplies ephemeral login material. The HTTPS server requires a temporary trusted client certificate, blocks IP egress and exposes one login endpoint and six read endpoints. Request data is never used as configuration. The test leaves no running server.

The reviewer uses a separate, read-only metadata transaction for every check. The synthetic account IDs, connector, grant mapping, exact dataset, chart and effective scope must agree. The approved profile is in [MAC-K27-002](../../parallel/mac/handoffs/K27.md). A missing source, ambiguous response, failed login or denied transport is a test failure. The final mutation checks operate only in the generated test cluster. On any incident, stop the fixture and preserve only the fixed verdict. Never reuse development identities in a real deployment.
