# Recovering a synthetic Kestrel snapshot

This rehearsal creates its own private Compose projects on one development host. It never selects an existing deployment by name. PostgreSQL 17 runs without TCP and the Superset draft store lives on tmpfs. The control and warehouse stores have different named volumes. Only the source's project-owned synthetic Superset identity volume stays available to the recovery receiver, and only while the original Superset service is stopped. No certificate, account secret, native database directory or Docker socket is copied.

## Prerequisites

Use a verified ARM64 Docker engine, the [core stack](../deployment/core.md), the pinned [private Superset receiver](../deployment/compose-drafts.md), Python 3.12 with the locked development dependencies, and over 20 GiB free beyond the bounded temporary exports. Reserve capacity for six PostgreSQL containers and one running application stack. Start no additional trials concurrently. Keep the main workspace, other databases and any pending operations intact.

The drill checks migration order and file digests in both images. The supported prior API starts at f9d0cd0 and includes the installer, control migration 015, the committed admission cutoff in the history reader and the late withdrawal check in the private transport. These four backports are also verified inside each running image probe before data access. The local tag is `kestrel-local/api:rollback-f9d0cd0-safe`. It retains the earlier API and its rejection of the new order option. Use isolated mock mode with no inference credentials.

Retain historical images for reference only. In particular, the older migration-only rebuild can admit an unfinished transaction partway through a listing and omit committed turns during clock overlap. Do not place those readers in service. Verify both immutable IDs before an upgrade. The installer in the new API image prepares empty roles without seeding application objects. Runtime services and the prior image are never given archive paths. A different ledger requires a separate database recovery procedure, even if the application binary can start.

## Rehearsal

Run these commands from the matching checkout after preparing both local releases. Each run owns a new synthetic deployment. The first checks both a partially prepared and a populated destination. The last command drops a response after the native layout transaction. Use it only in the disposable harness.

```sh
.venv/bin/python -B -m scripts.validation.compose_restore --preflight
.venv/bin/python -B -m scripts.validation.compose_restore
.venv/bin/python -B -m scripts.validation.compose_restore --interrupt
```

1. Commit the synthetic T1–T4 journey, create a private comparison and edit its chart. Stop the consumers. Require the three known healthy database services, zero other application sessions, local sockets, data checksums, correct server major and matching migration history.
2. Export each database with its own PG17 client. Stream custom archives in chunks of at most 64 KiB into an owner-only temporary directory outside the checkout. Refuse databases at or above 192 MiB or archives larger than 96 MiB in this pilot. Preserve ACLs. Never use a globals dump. Store the manifest SHA-256 independently in memory. It protects the trusted local drill and does not establish an external publisher signature.
3. Verify all files, lengths, individual hashes, the manifest pin, the PostgreSQL image and the target architecture before any import. Require freshly created, separately labelled volumes and no user database or roles on any destination. Recreate restricted roles through the installer. Restore each database in one transaction, fail on the first error and keep consumers off until all three stores pass the consistency checks. There is no overwrite option.
4. Recheck the original warehouse operation IDs against the control ledger and the private write markers against the Superset witnesses. Reopen the comparison, verify both ordered cohorts and the original expiries, check current and prior revisions as owner and excluded viewer, then present the original request keys. One native witness can settle a lost response. A missing or contradictory witness requires investigation. Never issue another chart or dashboard to compensate for uncertainty.
5. With no new work, switch the API, worker and BI adapter to the retained compatible image. Recheck every receipt and access rule and verify the source still matches its snapshot. Stop the temporary projects. Cleanup is restricted to resources created and labelled by that trial. Do not drop persistent volumes or modify the migration ledger.

The recovery interval begins before the client drain and ends after the verified readback and replay. The rollback interval includes image replacement and repeat verification. Compare the restored data with the exact committed cut. A quiescent snapshot can demonstrate zero lost fixture transactions. It cannot demonstrate a continuous five-minute recovery point under writes, an independent failure domain or clean-site recovery. Keep production access closed until separate restore, egress, retention, identity custody and operational approvals are met.
