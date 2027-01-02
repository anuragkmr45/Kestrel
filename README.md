# Project Kestrel

**Analytics edition** · Open the [offline analytics handbook](Analytics-Handbook.html), [working plan](planning/analytics/README.md), [architecture](docs/11-Analytics.md), [inference assessment](docs/12-LLMPanel.md) and [production gates](planning/analytics/Production.csv). These take precedence for new work. The prior edition below remains available as evidence.

Engineering baseline 0.3 for an on-premises conversational analytics product. Kestrel is a working name. The product name remains open.

**Start here.** Open [the handbook](Handbook.html) in a browser on a disconnected machine, or use the enclosed PDF. The visual diagrams are local files. Keep the folder intact. External references are optional reading on an approved connected workstation. No model weights, package mirrors, production data or credentials are included.

## Follow a live analysis

Start with [one question traced through the code](docs/read-interactive.md). Use the sample rows to predict the answer, then inspect retrieval, validation, SQL and the chart. The [interactive workstream](planning/Interactive.md) links eight acceptance gates and 18 engineering recommendations to the [request flow](diagrams/Interactive.svg), [service diagram](diagrams/Service.svg), [research](docs/interactive-research.md) and [issue register](docs/operations/interactive-issues.csv).

For personal access read [the Mac guide](docs/deployment/human-testing.md). Use the announced session type and cutoff. Live testing needs the supervised Windows GPU service and an authorized sign-in. The deterministic demonstration stays available separately. A QA-only service is reserved for its designated evaluator.

## Integrated development plan

Use [the 60-task workbook](planning/Kestrel-Task-Tracker-Integrated.xlsx) for assignments and evidence. Read [agent instructions](AGENTS.md), [task briefs](planning/Agent-briefs.md) and [the phase map](diagrams/Delivery.png). The [dependency graph](diagrams/Dependencies.svg) shows exact prerequisites. Amber nodes identify R01 through R17. They count toward completion alongside K01 through K43.

## Changes in 0.3

The [pilot diagram](diagrams/Pilot.png) shows the PostgreSQL deployment. The [recovery sequence](diagrams/Warehouse.png) covers a lost response. Read the [engineering decisions](docs/10-Engineering-decisions.md) for research, benchmark results and the future Oracle adapter boundary.

The control upgrade adds one primary query per turn, a recovery guard, bounded checkpoints and private owner policies. The separate [warehouse adapter](warehouse/adapter.py) implements the fixed-group comparison and durable lookup. Current scope is supplied by the trusted service. Use the [migration notes](docs/03-Database.md) before upgrading an existing control database.

## First working demonstration

Use a Mac mini, two disposable PostgreSQL 17 databases and a deterministic adapter. Submit an India sales question, reload the thread, rank five products and compare the very same products a year earlier. Require totals of 400, 350 and 180. An independently reranked result of 270 fails the last step. Add live inference on Windows and private Superset drafts when their gates pass.

1. Leads review [the target repository and service boundaries](docs/01-Blueprint.md) and [the phase exits](docs/08-Delivery-plan.md). Assign K01, K03 and K05 first. These have no predecessors.
2. Database and backend engineers review [persistence](docs/03-Database.md), [the workflow](docs/02-Workflow.md) and [the API](docs/04-API.md). Compare [OpenAPI](contracts/openapi.yaml) to [exchanges](examples/api/cohort.json) and [stream replay](examples/api/cohort-events.sse).
3. Data, ML and BI engineers agree on [metric definitions and retrieval](docs/05-Analytics.md) and [model and Superset adapters](docs/06-Inference-and-BI.md). Inspect [the agent schema](contracts/agent.schema.json) and [budgets](contracts/workflow.json).
4. Platform engineers run the [Windows Codex prompt](Windows-Codex-prompt.md) on that workstation. Use the [commissioning guide](docs/07-Hardware.md) before importing or changing any runtime.
5. QA reviews [the seven-turn journey, negative cases and release criteria](docs/09-Verification.md). Import [the 60-task CSV](planning/Backlog.csv) into the internal tracker. Map dependencies by ID after import.

## Run checks from this folder

Use Python 3.12. The capacity exercise needs only the standard library. The bundled inputs are synthetic. Keep the supplied JSON intact for self-tests. Evaluate a copy with measured values before recommending hardware.

```sh
python3 checks/capacity.py --self-test
python3 checks/capacity.py examples/capacity.json
```

For schema and example checks use the organization's approved wheel directory with pinned packages and transitive dependencies for this OS and Python release. Replace the sample path. The kit records tested top-level versions. The organization's offline release must also lock dependency hashes.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links /approved/wheels -r checks/requirements.txt
.venv/bin/python checks/verify.py
```

### PostgreSQL checks

Use an isolated PostgreSQL 17 test cluster. Check PGHOST, PGPORT and PGUSER before starting.

**Manual smoke tests** require a fresh test database. The last two commands roll back their synthetic data. Use separate control and warehouse databases for integration.

```sh
createdb kestrel_review
psql -X -v ON_ERROR_STOP=1 -d kestrel_review -f db/001_core.sql
psql -X -v ON_ERROR_STOP=1 -d kestrel_review -f db/002_recovery.sql
psql -X -v ON_ERROR_STOP=1 -d kestrel_review -f db/smoke.sql
psql -X -v ON_ERROR_STOP=1 -d kestrel_review -f examples/sales.sql
```

**Automated checks** require a test administrator able to create databases and roles, the default postgres database and trusted local libpq settings. Use restricted roles for runtime services. Discard the isolated cluster after testing.

```sh
.venv/bin/python -m pip install --no-index --find-links /approved/wheels "psycopg[binary]==3.3.11"
.venv/bin/python -B checks/postgres.py
.venv/bin/python -B checks/warehouse.py
```

The control check leaves a scratch database for inspection. The warehouse check creates and removes its own separate disposable database and role. It checks bounded pages, scope, cancellation, a lost reply and restart. The optional million-row comparison below needs an empty disposable database and space for a synthetic table, index and temporary files. Use the isolated cluster settings above.

```sh
createdb kestrel_scale
PGDATABASE=kestrel_scale .venv/bin/python -B checks/scale.py
```

## Scope and handoff

The reference adapter covers the fixed sales comparison. Application integration, live inference, Superset, production load and disconnected recovery still require site evidence.

After changing an interface, update the matching SQL, workflow, API and examples together. Re-run the checks and sign the release record. Use [the case report template](planning/Case-report.csv) for run evidence and [the decision log](planning/Decisions.csv) for unresolved choices.

