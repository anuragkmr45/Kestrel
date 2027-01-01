# Kestrel development

Read [the task instructions](AGENTS.md), the [parallel workflow](parallel/README.md) and [current owner decisions](parallel/mac/decisions/development.md) first. Keep main unchanged. Work on the assigned local branch and commit by stable K or R ID. A local commit makes a handoff fetchable by the peer. It does not authorize a push. Both push URLs must stay disabled. GitHub, pull requests, merges and production are on hold.

## Docker development

Use the [CPU stack and test profiles](docs/deployment/core.md) for synthetic application development. The [deployment assessment](docs/deployment/assessment.md) records the initial inventory. Keep the native setup below for independent checks.

## Reproduce the Mac checks

Use arm64 macOS, Python 3.12.12, uv 0.9.18, Node 24.12.0 and npm 11.6.2. The source workspace runs from the repository root. Packages use the reviewed public distribution names. The active versions and artifact integrity values are in uv.lock and apps/web/package-lock.json. Use approved mirrors or approved pre-staged caches for the actual host. No browser downloads or package lifecycle scripts are required.

On an approved connected development machine populate both caches in a fresh disposable checkout. An existing virtual environment may hide missing wheels. Select a fresh, private path for the seed environment. Keep it out of Git.

```sh
export UV_PYTHON_DOWNLOADS=never NEXT_TELEMETRY_DISABLED=1
UV_PROJECT_ENVIRONMENT="$PWD/.private/seed-python" uv sync --locked --no-build
(cd apps/web && npm ci --ignore-scripts --no-audit --no-fund)
```

In a separate clean checkout, with the matching Python and Node binaries on PATH and the approved caches available, run the local CI job below. The optional absolute path enables the separate PostgreSQL test run. See [Mac setup](parallel/mac/plan.md) for the private PG17 build. The job fails on a missing locked dependency. Package offline mode does not attest to a disconnected host. K12, R05 and K35 require separate evidence.

```sh
sh checks/offline.sh
KESTREL_PG17_BIN="$PWD/.private/pg17/bin" sh checks/offline.sh
```

The job creates a local virtual environment, installs web dependencies in apps/web, runs the baseline, cap, semantic and negative tests, checks both generated clients against OpenAPI and performs a production-mode Next.js compilation. Run in a clean worktree because npm ci replaces node_modules. The following commands give a smaller feedback loop after setup.

```sh
. .venv/bin/activate
python -B checks/verify.py
python -B checks/capacity.py --self-test
python -B -m unittest discover -s tests/contract -v
python -B -m checks.generate --check
(cd apps/web && npm run typecheck && npm test -- tests/contract.spec.ts --workers=1)
```

## Repository boundaries

- Use src/kestrel/domain for pure domain code and src/kestrel/http for the wire contract. Adapters live under src/kestrel/adapters. Entrypoints are under apps/. Keep internal service identity out of browser configuration.
- Preserve the reviewed OpenAPI, workflow and agent contracts. Propose shared changes under parallel/mac/handoffs before adoption. After an approved change run `python -B -m checks.generate`. Review the diff in both generated directories. Ajv validators compile locally during web commands. The Python transport uses the checked-in contract, which must accompany the source.
- Use isolated, synthetic fixtures only. PG17 checks create a fresh socket-only cluster and reject an unsupported version. Do not point any test at a shared service. Check two roles, failure and recovery cases and relevant resource caps.
- Update machine-owned status, case reports and the log after verification. Record the implementation commit in the following log entry. Keep the working Excel register private. Do not include credentials, local environment files, build artifacts, raw traces, user data, weights, caches or browser state in Git.

## Loopback inference fixture

The fixture implements one text-only chat-completions subset. Use an ephemeral token in the process environment. The service has no warehouse connection. Start it from the root and stop with Ctrl-C. No token is written to disk by these commands.

```sh
. .venv/bin/activate
export KESTREL_MOCK_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python -B -m apps.mock_inference
unset KESTREL_MOCK_TOKEN
```

The origin is `http://127.0.0.1:8711`. Use a bearer header for GET /health and POST /v1/chat/completions. Send JSON such as `{"model":"kestrel-synthetic","messages":[{"role":"user","content":"fixture:t4"}],"max_tokens":2048}`. Select fixture:t4, fixture:t5, fixture:clarify or fixture:lookup. UTF-8 byte limits conservatively bound this fixture. Real token counts and serving health await Windows qualification. To test without listening on any port run `python -B -m unittest discover -s tests/contract -p test_mock_inference.py`.

## Before a local handoff

Stage only the intended paths. Run `git diff --cached --check`, review the patch, then run `python -B checks/source_guard.py --history`. The guard checks indexed paths, file size, common secret patterns and reachable file versions. It cannot certify binary documents, Git metadata or absence of sensitive business content. Inspect those separately. Request independent review for state, access, metrics and publication. Expose only the machine-owned handoff record with the relevant commit. Review actual peer changes and evidence before using their status.

For an approved future central repository, require review of generated files and lock diffs, passing isolated CI and separate approval of security-sensitive changes before integrating into main. No hosting rules or remote workflows are enabled here. Public release needs a fresh history, identity, license, document and credential review plus explicit owner authorization.

## Run a real local chat

Use the pinned workspace and PostgreSQL 17 tools above. The synthetic launcher serves an exported Next.js client and FastAPI on the same random IPv4 loopback port. Use the installed Chrome channel for browser acceptance. No GPU, remote model, organization login or production database is used.

```sh
(cd apps/web && NEXT_TELEMETRY_DISABLED=1 KESTREL_WEB_EXPORT=1 npm run build)
.venv/bin/python -B -m apps.pilot --scenario t1
.venv/bin/python -B -m apps.pilot --scenario interactive
```

The first run checks an actual HTTP conversation, sign-out and reload in Chrome. The second starts a new temporary deployment. Open the printed local origin. Use the temporary synthetic session from the printed private file on this Mac. Do not log or share it. Start a thread and ask “Show India revenue in 2025.” The expected answer is INR 400.00. The token lasts 15 minutes. Ctrl+C stops the interactive server. Each invocation has its own empty PostgreSQL directory and removes it after shutdown. Reloading within a session retains the database. A new run deliberately starts fresh. Rerun the export after client changes. For the mocked Next server browser suite run a normal build first, without KESTREL_WEB_EXPORT.

The static export is ignored by Git. The application sets a local CSP using hashes for the initial inline scripts. Its HTTP server, database and session key are private development resources. The API never accepts a path to another deployment.
