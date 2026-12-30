# Dynamic development contract

The [separate acceptance record](../../planning/Interactive.md) tracks I01 through I08. The original qualification contracts, fixed inputs and 60-task tracker are independent. The [personal testing guide](human-testing.md) covers the browser and credentials.

## What can cross each boundary

| Caller | Receiver | Contract |
|---|---|---|
| Same-origin browser | [Interactive API](../../apps/interactive/api.py) | Short-lived analyst, permitted action, private no-store response. A thread version and command identify an admission. |
| API | [PostgreSQL control store](../../apps/interactive/store.sql) | Owner, tenant, current entitlement, catalogue and authorization revisions, bounded input, pending state and terminal observation. |
| [Worker bridge](../../apps/interactive/bridge.py) | [Catalogue](../../apps/interactive/catalogue.py) | Rebind the current subject and retrieve only relevant approved documents, relationships and capabilities. |
| [Private Mac operator](../../checks/interactive_operator.py) | Windows GPU | One mTLS probe and one original generation for a fresh correlation. The model receives a bounded structured projection. No login data, credentials, database connection, query text, unrestricted result rows or full schema. |
| Windows | [Typed reader](../../apps/interactive/wire.py) | One measured structured proposal, or explicit refusal. Unknown fields or references fail closed. |
| [Planner](../../apps/interactive/planning.py) | [Read-only executor](../../apps/interactive/query.py) | Resolve edits, check meaning, compile parameters, inspect the SQLGlot tree, enforce permissions, inspect PostgreSQL cost and bound the read. Recheck current authority before publishing. |
| API | [Workspace](../../apps/web/interactive/_next/static/workspace.js) | Return checked rows, measurement and plan details under current permissions. Show SQL only with inspection authority. Stored results and charts remain private. |

## Application actions

Send a JSON object to a permitted `POST /v1/interactive/{action}`. The existing thread service owns thread creation and listing. The interactive service uses a dedicated synthetic database pair for a single approved analyst. A viewer cannot enter this workspace. A missing identity fails with 401 and a denied identity with 403.

| Action | Fields | Behavior |
|---|---|---|
| `status` | Empty object | Returns the mode, current service availability, model, catalogue revision, domains, display permissions and cutoff. This read never starts inference. |
| `browse` | query, domain, after, table, category | Keyset pages. Categories are `table`, `column`, `metric` and `guidance`. Table zero lists tables or the full authorized metric directory. A selected table can reveal columns, measures or [reviewed notes](analytical-guidance.md). The selector carries no authority. |
| `ask` | thread, command, version, question, optional focus and parent | At most 500 characters. An optional parent refers to a prior eligible result on a new branch. A stale version or changed command content conflicts. Identical admission resolves to the existing position. |
| `history` | thread, before | At most 12 bounded records per page. A changed authorization or catalogue can withdraw previous results. |
| `cancel` | command | Signal withdrawal. Close admission and account for any dispatch that might have occurred. |
| `cards` | offset | Reauthorize the card and underlying result. Only eligible cards can be read. |
| `pin`, `revise` | board, card, command, chart, optional measure, revision on edit | Check ownership, dashboard permission, live result, chart compatibility and edit version. No publication. |
| `feedback` | command, feedback, categories, comment | Authorized report on one eligible response. Match the ID and body for duplicate recognition. Review and rollback follow the [correction contract](private-feedback.md). |

The application allows eight concurrent HTTP handlers. A generation has separate admission under the operator. A new analysis requires a current source, an eligible session with more than 25 seconds left and an idle admission slot. The operation deadline is bounded by 55 seconds, the user and warehouse permissions and the service cutoff. The default visibility of a result ends within seven days or sooner on expiry or revocation. Inspect history after response loss. A busy response or unavailable model cannot start a simulated query.

For a browser trace, follow [the workspace](../../apps/web/interactive/_next/static/workspace.js) into `Workspace.handle`. The entry point authenticates before parsing a request. Unknown action or query parameters yield 404. Malformed fields yield 422. A stale history or conflicting save returns 409. Check the error code before changing state. The `readyz` probe reports application and database readiness only.

## Model scope and state

The [service sequence](../../diagrams/Service.svg) covers authorization, settlement and rotation. The authoritative definitions are [Context, Proposal and Completion](../../apps/interactive/wire.py). Version 3 uses consecutive local references for tables, columns, approved edges, measures and candidate values. The allowlist comes from the current projection. A model answer cannot supply SQL, database identifiers outside that list or arbitrary filter literals. A query can select up to three measures, four dimensions, five links and six predicates. It names an exclusive end for time ranges. Reference prefixes `t`, `c`, `j`, `m` and `v` are local to this context and consecutive from one. Never persist a short identifier alone across calls. The receiver checks data types, grouping, date ranges, order, ranking, dimensions, approved joins, ambiguity and clarification. Current and prior filters bind by physical identity when context references change. A catalogue change invalidates old bindings.

[Context construction](../../apps/interactive/context.py) defaults to four tables, 18 columns, six links, five metrics, twelve values and 4,400 bytes of schema. The protocol ceilings are six tables, 32 columns, eight links, eight metrics, twenty values, 6,500 bytes of schema, three recent questions, 6,144 input and 2,048 output tokens. The Windows tokenizer checks actual token use. The model does not see every transactional row. SQL performs aggregation at the warehouse, with an analysis budget of 100 rows and one extra row to detect truncation. The browser shows the truncation notice. Narrow the request before drawing broader conclusions.

If the service goes offline the workspace still permits eligible catalogue, history and dashboard reads. There is no simulated fallback. A lost response stays unresolved until separate evidence is reconciled. Never turn a partial receipt prefix or an empty interval into a successful comparison. An independent query result is necessary to evaluate numerical correctness.

## Delivered rejection and uncertain delivery

Only the supervised personal service after both mandatory proofs may interpret a negative terminal receipt. It accepts the existing authenticated HTTP 200 and exactly the status `rejected`, reason `invalid_plan`, and measured `usage` counts. Prompt and completion counts are positive and within the request budget. The total must equal their sum. No plan, content, result or alternative fields may accompany it. The worker has settled, the listener has verified authorization after draining the response and the gateway has recorded its engine and final events. An authenticated idle reply on the separate control stream must match the same epoch, serial position and cumulative digest before commitment.

For valid completions hash the canonical correlation followed by LF, in order. Prefix only confirmed rejections with `rejected:` before hashing. The control field `successes` counts terminal responses. Report accepted plans, rejected plans, clarification, executed SQL, displayed rows and independently correct answers separately. The [resident reader](../../checks/resident_audit.py) preserves an incomplete prefix without opening the service.

The database records the rejected response as an accounted failure with a protected marker. History shows `rejected`. It supplies no result, SQL or new analytical state. An uncertain response keeps its original `unknown` record. History reports `locked` even if the last row is withdrawn. The database and API deny another turn in that conversation, branching from it, and writing cards derived from it. A matching duplicate command can retrieve its prior position without dispatch. Only a narrow, append-only operator review after both retirements can isolate one confirmed invalid final dispatch for unrelated future work. The review confers no access and never changes an unknown to a success or rejection.

## Private card series

On releases with [cardmeasure.sql](../../apps/interactive/cardmeasure.sql), a saved plot has a zero-based integer `measure` after the grouping columns. Omission means zero. Values run from zero through eight within the actual output width. A comparison can contribute a current, prior and percentage-change field for each of three measures. Grouping fields cannot be selected this way. Use the eligible chart types from the authorized result's `series` for the selected field. Tables, KPI cards and single-measure histograms use zero. Reject missing, nonnumeric or mixed-currency axes. Save a different measure as an explicit revision. The same card, command, board, view and measure can acknowledge an identical write. A stale revision with a different series conflicts. Both old and new source results must be authorized and current. Older saved cards had no choice recorded and retain their first measure. Keep cards using secondary measures away from older clients on rollback.

## Decision codes and resolved edits

An authorized `history` item can include `hold_code` on a settled `clarify` or `unsupported` outcome. The [database constraint](../../apps/interactive/holds.sql) and [answer mapper](../../apps/interactive/planning.py) define the vocabulary. `model_clarify` and `model_unsupported` identify model decisions. For example, `metric_extra` means the proposed list contained a calculation the application could not justify. The value is optional. Older work has no derived attribution. Never expose model output, internal exceptions, credentials or a withheld result through a code.

A failed or unresolved change stops implicit inheritance. A self-contained request must bind an independently permitted source, operation and subject. The analyst can also branch from an earlier confirmed result. **Undo last change** rechecks the conversation version and opens a separate branch from the immediately preceding verified analysis on the latest page. It preserves the original conversation. No generation occurs until the analyst submits a question.

The [catalogue index](../../apps/interactive/members.sql) covers approved labels and aliases on published text filters. For a complete saved result the application can bind a uniquely named prior group if the current permissions and field rules permit it. It must withhold ambiguous, withdrawn and partial selections. The model never receives private lookup keys. The server checks the aggregate operand independently of the filter. Counting rows with missing values differs from counting the values themselves.

## Verify analytical changes before inspecting a result

1. [Resolve projected values](../../apps/interactive/entities.py) under current grants. A word can name an operation or an entity. Check each occurrence in context. Keep field qualifiers with the operand even if they follow the label. The display name sent to the planner is separate from the internal key.
2. [Check the edit](../../apps/interactive/changes.py) against the last confirmed state. Retaining and adding a grouping requires evidence for the existing dimension. Replacing one must drop only the requested group. A filter and a date change must each bind completely. A missing operand or partial period is a reason to clarify.
3. [Check every measure](../../apps/interactive/measure_check.py), including lists with shared arithmetic, before composing SQL. A valid second operand cannot supply a missing business definition for the first. Explicit filters need the correct target, polarity and threshold. Apply inclusive negation before matching the shorter positive form.
4. [Verify units and exclusions](../../apps/interactive/constraints.py) independently. A request combining amounts in two denominations requires a certified conversion rule. Excluding an unrelated department cannot remove that requirement. A supported grouping can keep values in separate units. The SQL compiler rechecks unit safety.
5. [Validate presentation intent](../../apps/interactive/inspection.py) even when the proposal has no analytical fields. SQL, explanation, dashboard and chart requests can reuse an eligible result only if the request is confined to presenting it. If a projected entity collides with the saved-result subject, ask for clarification. A visualization must never hide a requested edit.

These checks run on the Mac. The planner separately limits its output to the projected scope. An accepted prompt, measured generation or syntactically valid proposal does not authorize a database read. The API keeps its existing receipt shape and never returns the hidden identifier to resolve ambiguity.
