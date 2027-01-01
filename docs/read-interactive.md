# Read Kestrel by following one answer

Use the browser result as the starting point. Keep [the request flow](../diagrams/Interactive.svg) open beside the source. Stop at each checkpoint and try to answer the question in bold before looking at the explanation. This walk is read-only. It needs no GPU grant, credentials or database changes.

## 1. Find the two paths through the repository

Start with [the blueprint](01-Blueprint.md) and [the 60-task plan](08-Delivery-plan.md). Read one row in [Backlog.csv](../planning/Backlog.csv), look up the same ID in [the briefs](../planning/Agent-briefs.md), then find the corresponding evidence under [Mac handoffs](../parallel/mac/handoffs/). The workbook's **Tasks** tab holds the working assignments. **Review** mirrors status.

**Why are there fixed sales questions and a dynamic catalogue in the same repository?** The original workflow has reproducible qualification fixtures. The interactive application has its own [eight acceptance gates](../planning/Interactive.md) and [18 engineering checks](../planning/Interactive-Engineering.csv). A change to interactive planning must leave historical evidence reproducible. The production and real-data decisions stay separate.

## 2. Predict an answer by hand

Open [the late source](../apps/interactive/fixtures/arrival.sql). Cover everything below the six inserted rows. For each basin, find the smallest number of samples recorded in one visit. Now read the column grant and the approved field metadata.

**Which value should be shown for Reed, and can you see the station note?** Reed has visits with 25 and 14 samples, so the minimum is 14. The other minima are 7 for Aspen and 9 for Meridian. The analyst has no grant for the note. Missing minutes on an Aspen visit are unrelated to missing samples.

An independent reference for the first result is shown below. This is a reading exercise on the synthetic fixture. The application produces its own parameterized SQL from a validated plan.

```sql
SELECT basin, MIN(samples) AS smallest_visit
FROM fieldwork.surveys
GROUP BY basin
ORDER BY basin;
```

**What changes if the analyst keeps only Reed?** A predicate on the authorized basin column must restrict the same measure before aggregation. Filtering the already drawn chart would leave the underlying analysis unchanged. Compare the generated parameter and its operator with the previous accepted plan.

## 3. Trace the question to PostgreSQL

| Stop | Open and search for | What to check |
|---|---|---|
| Browser | [workspace.js](../apps/web/interactive/_next/static/workspace.js) · `checkStatus`, `api`, `history` | Does this operation browse definitions, ask a new question, or display an earlier result? Check the user, service state and cutoff. |
| API | [api.py](../apps/interactive/api.py) · `build`, `Workspace.handle`, `ask` | Locate the action permission, thread version, command identity and duplicate check. Find where a lost response can be inspected safely. |
| Durable state | [store.sql](../apps/interactive/store.sql) and [context.py](../apps/interactive/context.py) · `memory` | Separate original messages, older summary, the last accepted analysis and current schema memory. See which revisions can invalidate a previous answer. |
| Retrieval | [catalogue.py](../apps/interactive/catalogue.py), [entities.py](../apps/interactive/entities.py) and [context.py](../apps/interactive/context.py) · `select_tables`, `project` | Look for the permitted relation, group field, measure, typed candidate value and any required path. Find the point where limits apply. |
| Generation | [wire.py](../apps/interactive/wire.py) · `Context`, `Proposal`, `Completion` and [the resident operator](../checks/resident_operator.py) | Match request-local references with the projection. The GPU has no database grant. Check the measured response receipt separately from its interpretation. |
| Meaning | [planning.py](../apps/interactive/planning.py) · `answer`, `validated_plan`, `semantic_check` | Determine whether the proposal kept the measure, predicate, period, grouping, unit and prior context. Missing information should lead to a clarification. |
| Query | [query.py](../apps/interactive/query.py) · `Compiler`, `check_sql`, `inspect`, `execute` | Follow the identifier binding and separate parameter values. Inspect the SQLGlot checks, planner estimates, read-only identity, result cap and cancellation. |
| Display | [planning.py](../apps/interactive/planning.py) · `present`, [view.js](../apps/web/interactive/_next/static/view.js), [the card routes](../apps/interactive/api.py) | Compare returned rows to the manual calculation. Trace chart eligibility, result expiry, card revision and ownership. A user must save explicitly. |

**What proves a live answer?** Look for the same settled exchange at both ends, a validated plan, permitted PostgreSQL execution, the rendered answer and an independent comparison. A measured rejection can account for tokens without yielding any SQL. A lost operation stays read-only. See [the service sequence](../diagrams/Service.svg) and [response contract](deployment/interactive-contract.md).

## 4. Try to disprove the answer

Read the [independent distributions](../checks/interactive_distributions.py) and [follow-up checks](../checks/interactive_followups.py). Pick one incorrect alternative. Predict the first population where it differs, then examine the assertion. Compare a duplicate monetary value with duplicate row membership. Summing distinct amounts would discard legitimate equal orders.

Ask what happens to a NULL when a category is excluded. SQL inequality leaves unknown values out unless the operation explicitly asks for missing values. Check whether one currency was requested as a filter or as a dimension. Both SQL statements can succeed and still answer different questions.

For each finding, record the version, expected rows, actual outcome, owner and the evidence that would disprove it. Use [the canonical issue register](operations/interactive-issues.csv) to distinguish a confirmed incident from a test case or hypothetical risk. Never copy credentials, personal prompts or private identifiers into a report.

### Trace a real failure from the register to the code

Find IS-052 and read QA-RELIABILITY-019 and 020 in the [handoff log](../parallel/mac/handoffs/K36.md). First, predict where a missing predicate could disappear. Then read [the inspection branch](../apps/interactive/planning.py) and its [subject check](../apps/interactive/inspection.py). Work out whether a new SQL statement would have run at all. Check the difference between a request to display a result and one that changes the selected members in [these contract cases](../tests/contract/test_presentation_intent.py).

Use the [two-panel comparison](operations/interactive-evaluation.md#second-assessment-of-the-same-70-questions) to explain how five more exact answers overall can coexist with three fewer exact answers on the additional questions. Identify the denominator for each number before looking at latency. Finally, name the evidence needed to claim the fix works with a live planner.

## 5. Finish the handbook in context

- Read [workflow and recovery](02-Workflow.md), [database](03-Database.md) and [HTTP](04-API.md) together. Explain how the system distinguishes an identical receipt from a new command.
- Read [analytics](05-Analytics.md) with [inference and BI](06-Inference-and-BI.md). Trace why a valid foreign key does not prove an additive measure can cross that edge.
- Read [hardware](07-Hardware.md), [delivery](08-Delivery-plan.md) and [verification](09-Verification.md). Identify which claims need hardware evidence and which can be checked with a rollback-only transaction.
- Finish with [engineering decisions](10-Engineering-decisions.md) and [the interactive research notes](interactive-research.md). Pick an open trade-off, name the measurement that would settle it and check the current [dependency graph](../diagrams/InteractiveDependencies.svg).
