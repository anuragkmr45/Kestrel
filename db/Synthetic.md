# Two-database verification on macOS

Run `python -B checks/isolated_pg.py` from the locked checkout with the PG17 tools in `.private/pg17/bin` or supply `--bin PATH`. The `--app-only` switch runs just the fresh application migrations, smoke and application cases. It does not replace the full suite. See [the build instructions](../parallel/mac/plan.md) and [transaction rules](../docs/03-Database.md).

The test harness creates a new 0700 directory with peer authentication and no network listener. No existing databases, identities or system configuration are used. Only the local Unix user owning the directory can enter the ephemeral logins through this socket. This is a local test harness. Production authentication is out of scope. Never give end users service database connections or access to the socket. Only the trusted service sets transaction-local identity.

| Database or role | Purpose | Restrictions |
|---|---|---|
| kestrel_control | Conversation and operation metadata | Application logins cannot connect to the warehouse |
| k_control_owner | Install migrations, run rollback-only smoke | NOLOGIN, never used in request processing |
| k_api | Admit commands, read the active owner's thread, append events, feedback and audit | No state commits, raw message edits, identity writes or catalogue writes |
| k_worker | Transition leases and receipts, commit state and manifest, append summaries | No identity changes, historical state updates or feedback reads |
| k_catalogue | Scoped catalogue administration | NOLOGIN, no end-user data access |
| kestrel_warehouse | Facts and receipt store | Two simultaneous non-admin connections across roles, no control objects |
| k_warehouse_owner | Install warehouse migrations | NOLOGIN, never used for queries |
| k_reader | Read-only transaction default, certified view grants added at K10 | No receipt access or writes |
| k_executor | Reviewed adapter reads and exact receipt commands | No changes to receipt intent, no business table mutations |

Database CONNECT is explicit. No runtime role can create temporary objects or bypass RLS. SELECT FOR UPDATE in the original admission trigger needs a column grant on branches. A separate trigger prevents actual branch changes by the API. Catalogue and BI grants remain separate from ownership of the underlying tables.

## K06 installation evidence

The synthetic installer accepts only R01 development inputs, uses fresh names, and stores the exact file digest inside each migration transaction in a private `installation.ledger`. Each line below is the sanitized migration log from a fresh PG 17.12 run. The tests compare the ledger to the source, retry identical migrations, reject mismatches and assert no cross-installation.

```text
kestrel_control db/001_core.sql dcf4c1ee7b34da6c7286f646587c53dddfe32fb4fa6931b04a2cf94cd44da839
kestrel_control db/002_recovery.sql 30f851d78d26339c3e8fe1fba1fa57bae0ff4917286c228ec066f45c76908cab
kestrel_control db/003_runtime.sql f292f27a0efd5a00795535c912fad59f9b7c802e426631f293308315f9e8da2d
kestrel_control db/smoke.sql PASS ROLLBACK
kestrel_warehouse warehouse/001_receipts.sql f1152f7c6b6953198d00e160a5998a99aa28c92a77e2c5ed2b144daf220fc25e
kestrel_warehouse warehouse/002_runtime.sql f7c0f2a14cfcf006475ad0fa882da998bc04018ef68f36b3d5c02441b9596324
```

A failed script rolls back with its ledger entry. Stop the private cluster, confirm shutdown and discard only its own synthetic directory. Rebuild a new instance from a compatible reviewed checkout. Never downgrade a live database or remove receipts to retry. The baseline 001 and 002 scripts stay intact. Later additive migrations use new ledger entries.

## K09 history after migration 015

Run the current migration inventory in `checks/install.py`. The change is additive and leaves all imported timestamps and grants in place. PostgreSQL executes the new API admission trigger after `guard_turn` has locked the branch. The timestamp is at least one microsecond after the last admitted row, even if transaction start times overlap or wall time regresses. The existing `turns_history` index supports the lookup and both cursor directions. Apply 015 before deploying newest-first readers. Each cursor fixes a committed admission ceiling while each read still checks current policy and result access. Keep this migration in place on application rollback.
