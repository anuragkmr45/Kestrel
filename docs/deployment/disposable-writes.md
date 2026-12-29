# Test one missing Superset response

R12 uses the [ARM64 Docker comparison](compose-drafts.md) and a fourth read-only configuration file. The normal profile and comparison profile decline chart creation. This experiment creates just one private synthetic chart in a temporary metadata database. Keep the operator script, the working directory and the engine on the same trusted development machine. Do not apply either test overlay to a running deployment.

After loading the verified receiver and building the application images, run from the Mac checkout.

```sh
.venv/bin/python -B -m unittest tests.contract.test_superset tests.contract.test_qa_tiles
.venv/bin/python -B -m scripts.validation.compose_writes
```

1. Create new synthetic T3 and T4 receipts. Check the service image, user, temporary metadata mount, private transport and restricted connector. Complete the ordinary two-identity K27 check first.
2. The test operator grants chart creation and CSRF token retrieval to the owner alone in the temporary store. The secure session cookie and CSRF token stay in memory. A single-use permit binds the project, authenticated owner, native UUID, data source, exact chart request and reviewed grants. Its lifetime is three minutes. The service consumes it before calling the native chart endpoint. Invalid grants, SQL, unrelated charts, other owners and publication requests are refused.
3. Discard the successful response without decoding its ID or body. Keep the intent unknown. Start a separate observer with fresh logins. Compare the unique external UUID lookup with the original owner, dataset, saved chart fields and two checked series. Check excluded discovery, direct and chart data paths. A display title alone proves nothing.
4. A missing, ambiguous, expired or changed observation stays unresolved. The lab never issues another create or promotes an observed match to a persistent operation. Disabling the owner must also close the observation path. Even the operator cannot reuse a consumed permit through the gate.

Only the disposable runner manages the lifecycle. The database is in memory. Its operator permit, new chart and temporary role end when the generated project stops. The runner checks project labels before removing only its own test volumes. Keep the normal read-only service in use on any mismatch. Do not retry a write or change an unknown outcome by hand. K29 governs the durable ledger, escalation and independently verified revisions.
