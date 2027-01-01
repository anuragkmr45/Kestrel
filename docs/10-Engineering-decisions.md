# Evidence and engineering decisions

## Why these boundaries matter

Kestrel serves a disconnected organization. A local assistant has to resolve intent, prove which data it may use and reproduce a result after a restart. The design adopts specific practices from published systems. Each practice below has a test or a decision point for this pilot.

| Published design | Decision for Kestrel | Evidence to collect |
|---|---|---|
| [Uber QueryGPT](https://www.uber.com/us/en/blog/query-gpt/) narrows requests to domain workspaces. | Resolve the prior group and business domain before searching. Rank only visible metadata. | Duplicate plausible table names in other domains. Count missing approved joins at fixed token cost. |
| [OpenAI’s data agent](https://openai.com/index/inside-our-in-house-data-agent/) combines curated descriptions, code context and evaluation. | Keep the exact metric version and business grain in a registry. Check intent and computed values separately. | A correct total with the wrong date, metric or member order must fail. |
| [Snowflake verified queries](https://docs.snowflake.com/en/user-guide/views-semantic/verified-query-repository) pair reviewed questions and SQL. [Databricks Genie](https://docs.databricks.com/aws/en/genie-agents/monitor) uses repeatable benchmarks. | Associate each reviewed question with a typed plan, approved query and independent expected rows. Freeze a separate holdout. | Run “same five” and “fresh five” against one snapshot. Require 180 and 270 respectively. |
| [Amazon Builders’ Library](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) describes stable request IDs and changed intent. | The application reserves one primary per turn. A separate warehouse receipt binds the operation to its original inputs. | Drop the reply, change the step key and restart. Returning the old result must do zero warehouse recomputation. |
| [Google SRE](https://sre.google/sre-book/handling-overload/) describes overload control. [vLLM benchmarking](https://docs.vllm.ai/en/stable/cli/bench/serve/) distinguishes offered rate from maximum concurrency. | Cap warehouse and model work independently. Reject excess demand at admission when the wait would exceed the budget. | Record offered, started, completed, rejected and timed-out requests. Report queue time separately from execution. |
| [PostgreSQL row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html) and [Superset permissions](https://superset.apache.org/admin-docs/security/) cover distinct execution paths. | Use a restricted runtime and verify warehouse, application and native BI access separately. | Repeat a read as a second employee, after a revocation, and through a reused connection and native chart link. |

## PostgreSQL today, Oracle as a future warehouse

The control database stays on PostgreSQL 17. One typed request carries metric revision, ordered membership reference, time boundaries, snapshot, units, scope revision and deadline. Resolve an approved engine from the release manifest. An unsupported capability stops the request. Keep dialect-specific SQL and native job handles inside the adapter.

| Capability | PostgreSQL 17 pilot | Oracle qualification |
|---|---|---|
| Binding | Use psycopg parameters, explicit types and approved relations. | Use [named binds](https://python-oracledb.readthedocs.io/en/latest/user_guide/bind.html), native date and decimal types. Verify collations, nulls, empty strings, ordered tie breaks and session time zone. |
| Plan and cost | Use [EXPLAIN](https://www.postgresql.org/docs/17/using-explain.html) without execution for admission. Calibrate thresholds on the actual workload. | Qualify EXPLAIN PLAN in an isolated planning account. Compare observed cursor plans under controlled privileges using [DBMS_XPLAN](https://docs.oracle.com/en/database/oracle/oracle-database/26/arpls/DBMS_XPLAN.html). Set independent budgets. |
| Deadline and cancellation | Limit lock waits, statements, transactions and active sessions. Cancel the driver call and validate the connection before reuse. | Enforce an absolute application deadline and test [driver cancellation](https://python-oracledb.readthedocs.io/en/latest/api_manual/connection.html) plus site resource policy. Require a proven terminal outcome. |
| Stable history | Pin a durable snapshot ID and retain ordered members. Keep bounded receipts outside the thread. | Qualify [Flashback Query](https://docs.oracle.com/en/database/oracle/oracle-database/26/adfns/flashback.html) at a retained SCN only when the site can prove coverage. Otherwise materialize the permitted result with expiry. |
| Recovery | A unique key serializes a result commit and a stop request. | Demonstrate equivalent durable lookup, fencing, scope and expiry with a site-approved materializer. Hold uncertain writes. |
| Engine switch | Pin the chosen engine through all retries. | Release only after the same T1–T7 answers, cancellation, loss of response, access isolation, dashboard refresh and workload gates pass. |

An engine switch is a release decision. A warehouse outage cannot silently change the source of a calculation. The kit includes the PostgreSQL fixed-group implementation. Oracle remains a design target.

## What the reference run established

The control and warehouse checks ran on isolated PostgreSQL 17.12 with Python 3.12.12. An upgrade preserved a queued 0.2 turn and its time budget. Groups of 1, 5, 10 and 20 simulated readers shared two connections. Only the owner could recover the receipt. This exercise measured isolation during lookup. End-to-end capacity still needs a deployed system. The scale probe used one million synthetic facts for 100,000 product IDs, ten business days, four matching members and one absent member. Each query ran once to check ordered results, then five alternating measured times with parallel query disabled and 4 MiB work memory. The same statement file drives the adapter and the benchmark.

| Sales access path | Aggregate all products first | Join requested products first |
|---|---|---|
| Heap scan | 474.657 ms median, 5,068 temporary blocks written | 169.867 ms median, zero temporary blocks written |
| Composite index available | 359.608 ms median, zero temporary blocks written | 0.102 ms median, zero temporary blocks written |

These are local execution timings for a warm synthetic workload. The indexed case selects 40 sales rows out of a million. The warehouse fixture checks exact output, including missing versus zero. The experiment excludes API latency, production policies, GPU work and dashboard requests. A site benchmark should record plans, data skew and cache state. Execution time is a measurement, never a fixed test assertion.

## Deployment decisions still requiring evidence

- **Data engineering.** Keep the current synthetic metric separate from TPC-DS views. Have the data owner approve the grain, allocation of returns, dates, currency and retention before connecting business data.
- **Application team.** Exercise the same scope through authentication, replay, history, a dashboard refresh and the result service. Require no values from a disabled owner. Test cancellation during a blocked call and after a remote commit.
- **Platform team.** Run a cold install from approved media on clean hosts. Verify the Windows driver and model image, measure peak memory with Superset active, then time restore and rollback. Preserve ledger evidence across the recovery point.
- **Release owner.** Record p95 at an agreed peak under loss of the largest independent serving domain. The current single-GPU setup supports development tests only. Keep Q7 and Q8 open pending measured evidence.

## Development checks

R17 records a PostgreSQL-only decision or requires Oracle parity on authorization, plans, cancellation, recovery and T1–T7. A second domain in K42 does not establish database compatibility. K43 must reflect the signed scope.

## Interactive decisions

The [enterprise Text-to-SQL decision record](interactive-research.md) links the research to the engineering register. Review the measured search baseline, additional embedding requirements, evaluation separation and private corrections policy before changing a dependency or a business rule.
