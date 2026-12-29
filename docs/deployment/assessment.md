# Docker deployment baseline

Observed at development revision 936b5da on 2026-12-29. This is the starting inventory for the synthetic environment. The tracked 0.3 engineering plan and workbook remain unchanged. The project owner authorized Docker-first development and Mac CPU dashboard qualification.

| Area | Initial condition | Required demonstration |
| --- | --- | --- |
| Host | Apple Silicon, 10 cores, 16 GiB, 45 GiB free with no swap in use. Docker Desktop was stopped. After launch the Linux ARM64 daemon reported 10 CPUs and 7.75 GiB. Docker 29.5.3, Compose 5.1.4. | Keep 20 GiB free and budget separately for disposable data. Inspect available memory before optional services. |
| Inventory | Zero listed images, containers and volumes. An existing build cache and non-project host processes were present. No existing Kestrel TCP listener. | Preserve unrelated state. Bind only a development web entry on loopback. Keep all databases and inference internal. |
| Core | Native Python 3.12, PostgreSQL 17 scratch databases, in-process API and worker, Next.js static export, Chrome. | Separate API, worker and web processes. Reopen committed state after restart. Keep short scoped transactions, per-request authorization and two warehouse connections across the deployment. |
| Data | Synthetic cluster from checks.install and immutable migration digests. Implicit private socket, test-only superuser bootstrap. | Separate persistent control and warehouse data, minimal roles, integrity-checked repeatable migrations, bounded backups and isolated restore. Never mount native data. |
| BI | Native Superset 6.1.0 comparison environment with PostgreSQL connector. Existing application journey uses a temporary dashboard fixture. | Confirm the native ARM64 image and connector, metadata isolation, viewer denial and independent grants. Prove private writes only with disposable drafts and lost-reply reconciliation. |
| Inference | Local mock, typed transport and graph with loopback integration tests. Windows owns NVIDIA qualification. | Use an explicit mock or remote selection, preserve the trusted gateway and one generation limit. No assumption of a network shared by both Compose projects. |
| Operations | Native offline kit, redacted test telemetry and queue reports. | Container health, bounded logging, resource measurements, artifact inventory, verified transfer, recovery and release rollback. |

## Migration policy

Keep independent Compose projects per host. Mac maintains the application stack and Linux image lock. Windows maintains GPU definitions and the authenticated gateway. Prefer native target manifests. Compare each pulled image against the expected platform before running it. The [image lock](../../deploy/docker/images.lock.json) records the upstream index and separate child digests. Registry resolution alone establishes neither runtime compatibility nor qualification.

Keep native environments intact during the migration. Use an isolated synthetic project for each destructive failure drill. A rollback stops the affected component, retains its state and unresolved operation receipts, and restores the last compatible tested release. Never prune the host or remove an existing development volume as a recovery shortcut. No production datasets, public endpoints, purchased resources or GPU downloads are part of this work.
