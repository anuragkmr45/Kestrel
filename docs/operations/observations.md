# Local pilot diagnostics

The optional Compose overlay adds an on-demand observer inside the API and worker. It starts no extra service. It exports nothing to HTTP, a third-party collector or disk. Only use it on the synthetic CPU profile. Keep access to Docker restricted to the development operator. The service and its reader check the same Linux user on a private socket inside that container. There is no Docker socket mount.

Build the [core images](../deployment/core.md) including the current API image. Use a new project or include the overlay when starting the intended project and use the same project and file list for every command. Do not attach the test overlay to development data. The following checks configuration for the optional simulated model.

```sh
docker compose -f compose.yaml -f compose.monitoring.yaml --profile core --profile mock config --quiet
```

On an already started project with this overlay, use these read-only commands. The trial wrapper uses a generated project name and the same service commands.

```sh
docker compose -f compose.yaml -f compose.monitoring.yaml --profile core exec -T api python -B -m apps.monitor summary
docker compose -f compose.yaml -f compose.monitoring.yaml --profile core exec -T worker python -B -m apps.monitor summary
```

To follow one admitted command, use `match` instead of `summary`, supplying its canonical server-assigned UUIDv4, one newline and EOF via a private standard input stream. Keep it out of command arguments, logs, case records and handoffs. The reader never echoes the ID. Do not confuse a later status request or a retry's HTTP ID with the originally admitted turn. Resolve those through the authorized ledger.

## Reading a report

- `events` describes the current process only. Each keeps at most 512 recent observations. A restart clears them. Cross-check retained, evicted and dropped against the requested sample before using it. Zero selected observations cannot establish that an operation never ran.
- `http` counts requests by the fixed application operation and status class. `outcomes` counts observations, including authorization separately. The histogram summary gives the sample count, nearest-rank p95 and maximum in milliseconds. Stage timings can overlap. Do not sum them, or average p95s. Measure the user journey separately.
- `authorize` includes validation against active identity. The queue interval ends at claim and starts again after clarification. `graph`, `checkpoint`, `warehouse`, `simulation` and `bi` disambiguate nested worker operations. A successful stage can lead to a denied or deferred turn. Check the terminal record separately. R03 export still has exactly four fields.
- `work` is an independent sample from the control database under each of the three synthetic worker identities. Each transaction uses the existing pool and access checks. The queue cap is 20. Reads stop after 21 rows per class per actor and two possible generation rows. The one-generation constraint is authoritative. Counts from the two roles can cover the same rows. Do not add them. A transition can occur between reads.
- `mock` identifies a configured CPU simulation, not a health check. `remote-unavailable` means the live route is closed. Do not use either as GPU evidence.

## Incident response

| Alert or observation | Operator action |
| --- | --- |
| `queue_pressure` | At 16 active turns or a wait of five seconds, check worker health and admission. A turn awaiting human input occupies capacity but does not add that human delay to queue time. Keep the session limits. |
| `lease_expired` | Check worker replacement and the original operation receipt. Re-enter through reconciliation. |
| `reconcile` | A turn is reconciling or a visible operation or generation is unknown. A sender may have exited with an issued attempt. The API can report the turn while only the worker can inspect model attempts. Keep the slot fenced, match the original key and obtain authoritative evidence. Follow [dashboard recovery](dashboard-recovery.md) for private drafts. Never blindly resend. |
| `operator_required` | An uncertain or outstanding effect is at least two minutes old. Escalate to the operation owner. Confirm the native effect or independent termination before settlement. Restarting a process does not clear this warning. |
| `partial_scope`, `snapshot_unavailable` or reader failure | Treat missing data as unknown. Check the grants, process health, pool and lock pressure. Do not broaden permissions, clear tables or retry writes. |
| Missing observations, redaction failure or incorrect totals | Hold the affected gate. Preserve the last verified answer and restrict new actions. Replay the changed fixture in isolation after correction. |

For rollback, stop the affected services gracefully and recreate without the monitoring overlay. Retain all database volumes. Traces never authorize settlement. Operator alerts are point-in-time checks, not a paging service.

## Reproduce on disposable data

The first command requires the core and simulation images. The second requires Chrome and the [private receiver prerequisites](../deployment/compose-drafts.md). Run sequentially.

```sh
python -B -m scripts.validation.compose_monitor
python -B -m scripts.validation.compose_monitor --boards
```

The checks cover queue pressure, forgery rejection, a private multi-stage trace, interrupted generation, worker replacement, deterministic service with no live route, real local BI drafts and redaction. The GPU trace and joint outage checks remain separate. No model, private host identifier or credential is needed to read a summary.
