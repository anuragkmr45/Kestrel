# Synthetic PostgreSQL containers

The Compose data plane uses PostgreSQL 17.12, Linux peer authentication and no database listener. Each cluster has its own data and Unix socket volumes. Each application service receives read-only mounts only for the required sockets. A distinct OS user identifies each role. The setup service has no network. The native environment is independent and continues to support disposable integration tests.

## Installation and upgrades

Check the root deployment inventory and release label first. Build the PostgreSQL and API images from their respective Dockerfiles with the repository root as the context. A fresh application stack must run the migrate service after both stores are healthy. To verify the data plane in isolation on a machine with the images already built, run the following from the root.

```sh
.venv/bin/python -B -m scripts.validation.compose_data
```

The check allocates a fresh QA project, races two installers, checks migrations and the warehouse limit, recreates the database containers and compares stable data. It alters only that temporary project's ledger to exercise a refusal. Cleanup checks the project and volume labels and preserves any unrecognized resources.

The installer takes no endpoint or password arguments. It checks socket ownership, instance type, role powers, PostgreSQL major, data checksums and migration history. The custom entrypoint refuses a mismatched role marker or unrecognized data directory. A missing or wrong ledger entry requires inspection and a verified compatible restore. Never edit the recorded digests to force an upgrade. Preserve the prior images and consistent backups before migration.

## Limits and recovery

A new install grants the HTTP process read-only result access. Only the worker may write scoped warehouse receipts. One short-lived connection per process and the warehouse database limit of two protect the synthetic host. No connection is retained while waiting for an external model. Health checks use the local maintenance database. Stop consumers before planned maintenance and retain all unresolved receipts. Do not reuse a native data directory or remove persistent volumes. An incompatible major version requires logical export to a new, verified project.

## Sales metadata

The control installer applies migration 012 and seeds the synthetic sales v2 catalogue on new projects. Existing pristine sales v1 metadata has a guarded forward upgrade. Withdrawn or unexpected metadata stays untouched and blocks work that lacks a valid current definition. The PostgreSQL major, warehouse schema and model contract are unchanged. Review the [read, recovery and rollback rules](../../parallel/mac/catalogue.md#cpu-operation-binding-and-historical-reads) before starting a previous release. Do not change a ledger digest to install older software.

## Draft issuance

Migration 013 adds one tenant-scoped boolean check to the control database. The private adapter must verify an active synthetic sales release immediately before a new native write. Historical verification may use a previously readable release. Withdrawal prevents both. The API gains no catalogue table access. Deploy the adapter, worker and migration together with consumers stopped. If migration or validation fails, keep writes stopped, inspect unresolved markers and restore the matching verified images and database set in isolation.

## Conversation summaries

Install control migration 014 before starting the new worker. It adds one indexed, owner-scoped work row per pending branch and no API grants. The worker persists a reference alongside successful actions, then rotates through owners when foreground claims find nothing. The delay after an abandoned claim is 15 seconds. Late or repeated work is safe because the summary references a specific branch version and is validated again inside the transaction. The default summary lifetime is one day. The latest three accepted topics and at most eight older citations are considered. Keep typed state and original result checks independent of this optional context.

Run `.venv/bin/python -B -m scripts.validation.compose_memory` with the current local images for the synthetic replacement and revocation test. Do not run fixture mutations against an existing deployment. The prior worker can ignore outstanding hints but must use a matching migration ledger. Use the coordinated image and database restore procedure for rollback.
