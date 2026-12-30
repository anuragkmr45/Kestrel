# Authenticated development inference

## Run the isolated Windows tests

Use the [offline CPU checks image](README.md). To run just the transport cases on Windows use Python with a reviewed OpenSSL 3 executable. The tests create disposable identities outside the repository and listen only on ephemeral IPv4 loopback ports. They use no model, database or other service.

```powershell
python -B -m unittest discover -s tests/windows -p test_admission.py
python -B -m unittest discover -s tests/windows -p test_gateway.py
python -B -m unittest discover -s tests/windows -p test_loopback.py
```

To produce the formal Windows stub report after K19 and R03 have passed, run the following. The command checks the reviewed Git dependencies. The Mac reports its client assertions separately. A loopback run cannot establish reachability from another machine.

```powershell
python -B -m deploy.windows.pilot_gates R08
if ($LASTEXITCODE) { throw 'R08 prerequisites are outstanding' }
python -B -m deploy.windows.r08_probe
```

Check [the eight case IDs](../../parallel/gpu/handoffs/inference-contract.md) against the agreed Mac protocol. Keep counts, failure classes, timing and idle evidence. Discard test credentials with the private temporary directory. The fault generator runs in the probe only. No request header or body can select a test fault. It edits the outbound wire after server validation to probe the receiver. A truncated body, expired request, invalid proposal or mismatched echo must produce no visible result.

## Admission and wire checks

The service requires TLS 1.2 or higher, a valid worker certificate with the authorized DNS subject alternative name and an independent bearer. Check the current credential epoch before reading, at dispatch and before sending the response. Reject malformed fields and ambiguous framing. Process one HTTP/1.1 request per connection with 8 KiB of headers, up to 32 header fields, a 64 KiB request and 16 KiB completion or 1 KiB health and failure replies. Use a fresh canonical UUIDv4 issued by the worker. Only successful responses with the matching echo may be used. Client budgets include connection, queue, read and validation. Mac owns the maximum two transport attempts per call and six per turn. Windows makes no automatic retries.

All routes require both credentials. `GET /health` and `GET /ready` report the selected backend only when ready. `POST /v1/chat/completions` uses the [agreed request and reply](../../parallel/gpu/handoffs/inference-contract.md). Denial is 401 or TLS rejection. Malformed inputs receive 400, 413, 415 or 422. Never disclose diagnostics, URLs, prompts, reasoning or credentials. The bounded trace retains the four R03 fields. The client discards remote error bodies.

A single generation slot serves a finite FIFO. The paired stub has no waiting slots and returns 429 under contention. Load tests may allow up to 19 waiters under the same single generation limit. Reject overload before dispatch and enforce an absolute monotonic deadline. Send 504 before starting a reply or close a partial response. On disconnect cancel the job. Release the slot only after the generation coroutine finishes cleanup. The model adapter must raise `Uncertain` if it cannot prove retirement. Memory pressure, unknown failures and incomplete shutdown keep readiness closed. Stop dispatch, verify absence of active work independently and reconcile with Mac before a fresh attempt. Replace a failed process only after the previous one has stopped. No cloud fallback.

At shutdown the listener closes admission before cancelling established requests. A TLS handshake already in progress can finish after the TCP listener closes. Its callback must close the stream before parsing a request, assigning a turn or emitting a trace. Existing requests and TLS closure share a three-second transport deadline. Worker retirement is checked separately even on timeout. If either drain fails, hold the run and reconcile before reuse. A clean transport exit cannot certify worker retirement or Mac receipt.

### Required reply validation

The gateway and worker pipe require an explicit successful validation for the current input. The gateway records a bounded in-memory copy before preparation. If the action changes, the service refuses the changed work. It also checks the validated reply against its encoded snapshot and returns a separate copy. A delayed mutation of a provider object cannot change the response. All intermediate data stays inside the operation.

An adapter that fails or withholds required review returns only HTTP 503 with the bounded reason `unavailable`. A failed final review suppresses that reply. Untrusted worker frames still retire the pipe. Reconcile a lost or uncertain attempt before considering a new request. Keep the independent Mac policy and effect checks in place even when the local validator approves a reply. The Windows host never grants execution, publication or access.

## Credentials and rollback

Use an isolated development trust root, an IP SAN on the server certificate, a dedicated worker DNS SAN, separate TLS roles and a random 32-byte bearer encoded as 64 lowercase hexadecimal characters. Never use Git credentials. Keep secrets in protected host-local files outside Git. No service credentials, certificates, addresses or paths in handoffs. The paired client and service need a secure provisioned identity channel and private network path before enabling a mutual test. A loopback test key has no deployment role.

For a planned rotation pause admission, wait for active work to finish, provision an independent replacement with a short expiry, rotate the service token and change the worker. Verify an expired or retired token is denied before dispatch, both health checks succeed with the new identity and the current fixture is correct. For an unexpected revocation immediately close admission and retire the compromised identity. Reconcile any outstanding work before another call. Use a fresh trust context when replacing certificates. On any failure keep the route disabled and the deterministic path available. Never reinstate a leaked token.

For an active private window, both services compare all five files with the material observed at activation. Bounded reads check the directory entry against the open handle and compare contents even when the file size and timestamp are preserved. Both JSON documents must match their observed bytes before parsing. These comparisons stay in process memory. Do not record fingerprints or credential bytes in telemetry. An in-memory token rotation also retires the K21 window. A new token cannot inherit an earlier reservation.

Use `python -B -m unittest tests.windows.test_endpoint tests.windows.test_pairing tests.windows.test_live_endpoint` with the documented local prerequisites to rehearse same-length rotation. These controls use disposable files and loopback mutual TLS. A change during execution must suppress the reply and block subsequent dispatches. Do not edit active credentials to run a test. After a real withdrawal, close the listener and reconcile admission, dispatch and caller outcomes before any fresh authorization.

## Pair with the Mac worker after K19

[The Windows template](../../deploy/windows/endpoint.example.json) is disabled. The production and development identities must remain separate. The default command never opens a listener.

```powershell
python -B -m deploy.windows.private_endpoint --inventory
python -B -m deploy.windows.private_endpoint
```

The inventory command is read-only. It verifies the directory owner and effective grants, counts expected filenames and preferred private adapter candidates, and prints no addresses. It reads no identity data and binds no port. On hosts that allow PowerShell files, `Test-KestrelIdentityStore.ps1 -Create` uses a restricted security descriptor when creating a new `service` directory inside the external Windows development store. It never changes an existing access list. Only the operator, local system and administrators may access this directory and its files. Stop if the access check fails. Do not copy credentials into the general artifact or handoff directory.

**Temporary MAC-R08-005 window.** Use only the owner-provided one-use workflow after both K19 checks, inbound permission and protected storage pass. Do not manually invoke an additional client, issuer or listener. The manual commands below describe the component checks performed by the controller. If a response is lost, close admission, preserve the claim and reconcile both hosts. Never reuse a consumed window.

Provision `root.crt`, `server.crt` and `server.key` in this directory with an approved synthetic issuer. The server certificate needs the exact private IP SAN and server authentication purpose. Provision the Mac worker certificate for client authentication with only the synthetic `worker.kestrel.test` DNS SAN and a separate key retained only by that worker. Provision matching `identity.json` files locally with only `token` and timezone-aware `expires_at`. The MAC-R08-001 synthetic listener rejects a bearer with more than 900 seconds remaining, even if a certificate expires sooner. The separate MAC-K21-002 model profile retains its one-hour ceiling. Neither operator should transfer a private key to the other machine. Use an approved secret distribution channel independent of Git. Never commit credentials or addresses.

Create Windows `endpoint.json` from the template. Set `address` to a single local private IPv4 address, `source` to the one Mac worker address, `worker` to its approved DNS SAN and `port` to an available nonprivileged port. Mac uses the four-field client configuration specified in MAC-R08-001. Set `enabled` to true only for the agreed test. Keep existing network policy. A blocked connection is a reason to stop and review the route. No firewall rule changes.

```powershell
python -B -m deploy.windows.private_endpoint --check
if ($LASTEXITCODE) { throw 'Keep pairing disabled' }
python -B -m deploy.windows.private_endpoint --serve-seconds 300
```

[OpenSSL verification](https://docs.openssl.org/3.0/man1/openssl-verify/) checks the local chain, server purpose and IP SAN. The [TLS context](https://docs.python.org/3.12/library/ssl.html) requires mutual authentication. [Windows network inspection](https://learn.microsoft.com/en-us/powershell/module/netconnection/get-netconnectionprofile) checks the selected adapter before bind. The listener checks the exact peer before processing HTTP, then the worker SAN, bearer, expiry and UUID. It serves the four fixed K05 fixtures and authenticated health only. No URL, proxy, model or test fault switches are accepted on the wire.

Use non-CA leaves with digital signature usage only, the single intended purpose and one SAN. In addition to normal TLS verification, both private gateways inspect the [authenticated peer certificate](https://docs.python.org/3.12/library/ssl.html#ssl.SSLSocket.getpeercert) with [OpenSSL x509](https://docs.openssl.org/3.5/man1/openssl-x509/). A single client leaf is accepted for the window. The listener checks the exact name and bearer on each request, checks the profile before the first authorized dispatch and rejects a changed leaf or expiry. The cached public certificate lives only in that process. On rotation, stop and reconcile before provisioning a new window with separate credentials. Test against disposable authorities with `python -B -m unittest discover -s tests/windows -p test_worker_scope.py`.

Both routes use exactly one direct server certificate and one trust root. Before binding, compare the full files with the parsed certificates and [verify the direct chain](https://docs.openssl.org/3.5/man1/openssl-verification-options/) including the root signature. Parse both [notAfter times in UTC](https://docs.python.org/3.12/library/ssl.html#ssl.cert_time_to_seconds). Limit the absolute and monotonic service lifetimes to the earliest certificate or bearer expiry. The existing client deadline, operator stop and shorter request deadlines still apply. Replacement files withdraw the active window. Never continue a request under a replacement identity.

Limit the window to 900 seconds or less. The server closes after one complete fixture turn, on expiry, a settings file change, Ctrl+C or an operator-created `stop` file in the private directory. A stop marker also prevents startup. Retire it only after reviewing interrupted work and intentionally preparing another session. Confirm no remaining work, compare the worker's echoes with server dispatch and completion counts, then set `enabled` to false and retire the test identity. Never assume successful cleanup from an interrupted process. If a new credential or key is provisioned after rotation, rerun both checks with the old credential denied first.

### Confirm one MAC-R08-001 turn

Use the Mac operator's reviewed smoke client once per window. Any deliberate credential denial must precede the successful sequence. Use one fresh canonical correlation for `GET /health` and the four distinct K05 calls. The Windows window allows at most 15 seconds from health with a maximum of six accepted transports for that turn. Each call still has a three-second maximum. A duplicate fixture or missing health is refused before dispatch. Wait for the entire health response before sending the first fixture. Wait for each complete reply before the next. Windows verifies this ordering at admission, dispatch and response time. A pending or failed write, an extra readiness probe or a second health check cannot authorize a fixture. Ordered final responses alone cannot prove a valid run. Preserve all prior dispatches for reconciliation if the window closes. A correlation change withdraws the window. The stop marker, expiry and protected file stamps are checked during requests and before returning a successful response.

Compare the counts with the Mac side. `clean` records only the absence of remaining work. `smoke_complete` requires the four distinct dispatches, a successful health response and four successful executions on one correlation. An incomplete smoke exits unsuccessfully, including an idle window. A prior denied credential is counted separately. Keep the route closed until an interrupted call has been reconciled. Run fault controls separately with the local probe. Successful smoke counters alone cannot qualify rotation, client receipt, fault behavior or independent operator trust. See [GPU-R08-005](../../parallel/gpu/handoffs/inference-contract.md#gpu-r08-005--one-correlated-pairing-turn).

## Typed proposal check without model weights

```powershell
python -B -m unittest discover -s tests/windows -p test_proposal.py
python -B -m deploy.windows.schema_probe
```

The [Windows input proposal](../../parallel/gpu/handoffs/K21.md) is an isolated development adapter pending Mac alignment. The current command loads the verified tokenizer without mounting the model directory. Each case builds one action-specific [structured output](https://docs.vllm.ai/en/stable/features/structured_outputs/) constraint, invokes the installed vLLM validation and feeds the known response tokens through XGrammar. It separately revalidates the entire [authoritative schema](../../contracts/agent.schema.json) with formats and enforces role, date, grouping, exclusion and retained-cohort controls. It rejects tools, arbitrary instructions in place of typed fields, extra fields, credentials, missing evidence and truncated output. No proposal grants access or authorizes effects. The Mac retains explicit intent, scope, branch, lease, revision, warehouse policy and publication controls.

Only measured sections are rendered. This development path has no document, example or result input. The schema and selected evidence share the schema allocation. The request and summary share the recent history cap. Reject a required section that cannot fit. Count all final template tokens. Client estimates are forbidden. Invalid model output is unavailable to the client. Keep the [K05 route](../../parallel/gpu/handoffs/inference-contract.md) as the isolated fixture baseline. Stop an incompatible candidate and retain the previous schema and runtime for comparison.

## Read-only preflight under Restricted policy

Keep the [execution policy](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies?view=powershell-5.1) in effect. The native controller uses fixed read-only cmdlets and the current process account. It validates the existing protected directory and every required file before reading credentials. Only the current account, local SYSTEM and the local Administrators group may have access. Unrecognized [security descriptors](https://learn.microsoft.com/en-us/windows/win32/secauthz/security-descriptor-string-format), complex [access rules](https://learn.microsoft.com/en-us/windows/win32/secauthz/ace-strings), redirected paths and linked files fail closed. Only a unique preferred IPv4 bind on one [private or domain authenticated connection](https://learn.microsoft.com/en-us/windows/win32/api/netlistmgr/ne-netlistmgr-nlm_network_category) is accepted. Check identity and route again before each session. No exception to script or application control is needed.

The protected directory and one inherited disposable file passed on Windows. The unprovisioned inventory reported one private address candidate and zero of five required files. `--check` refused the empty directory. No network bind, published port or trusted service identity was created. Stop on a failed permission, route or issuer check. Keep the authenticated loopback fixtures available for development.

## Admission status

The existing authenticated `GET /ready` also checks free admission capacity. A full queue, a busy zero-wait service or an already-used one-request model window returns 503. `GET /health` checks the service and backend independently of spare slots. Both require the same identity and retain the same successful response shape. Queue alerts, Linux memory and service timings stay inside local operator reports. [Failure measurements](benchmarks.md#queue-alerts-and-failed-attempts) describe the local development thresholds.

## Development issuer scope

The server accepts one isolated development CA. Issue a non-CA server certificate with only the bound IPv4 SAN and only the server authentication extended key usage. Keep the Mac client key separate and use its single approved DNS SAN and client role. Both Windows configurations apply strict X.509 checks. Replacement requires a stopped window and a freshly verified issuer, without overlap in the trust file.

[OpenSSL verification](https://docs.openssl.org/3.5/man1/openssl-verification-options/) checks trust, permitted purpose and the address. The Windows preflight additionally checks the [displayed extensions](https://docs.openssl.org/3.5/man1/openssl-x509/) and [loaded trust store](https://docs.python.org/3.12/library/ssl.html#ssl.SSLContext.cert_store_stats). An unexpected issuer count, extension format, additional identity or role stops startup before binding. Inspect provisioning on the protected host. Do not log certificate text or relax verification.

## Prepare the synthetic server signing request offline

This is an optional operator step for an empty, protected R08 store on Windows, independent of any listener. The same machine must retain the key. Use the already reviewed Git for Windows OpenSSL 3 installation. The adapter must have a single eligible private IPv4 address. MAC-R08-004 supersedes MAC-R08-003. The agreed profile uses the original EC P-256 key and scoped request. The issuer checks the scope against independent operator configuration.

```powershell
python -B -m deploy.windows.private_endpoint --inventory
if ($LASTEXITCODE) { throw 'Review protected store' }
python -B -m deploy.windows.enrollment --prepare
if ($LASTEXITCODE) { throw 'Keep existing material intact and review provisioning' }
python -B -m deploy.windows.enrollment --check
if ($LASTEXITCODE) { throw 'Do not submit this request' }
```

The tool checks the owner's access list before writing to each new file. [OpenSSL](https://docs.openssl.org/3.5/man1/openssl-req/) signs the certificate request with the local development key. The preflight checks the selected network locally. It verifies the signed request, exact synthetic subject, one private address, non-CA, digital signature, server-only usage, key type and [matching public component](https://docs.openssl.org/3.5/man1/openssl-pkey/). It never prints an address or key. The enrollment checks apply before issuer provisioning. A repeat with the same two files is read-only. Unexpected material, an interrupted write, a changed interface or any extra file stops this procedure.

The verifier takes one bounded in-memory copy of the original request. It requires byte-for-byte equality with a single PEM serialization and an affirmative self-signature result. Added text, a second request, file replacement during verification or disagreement with the buffer selected for transport all stop before a claim. The private sender passes its exact immutable bytes to `request(expected_request=...)` and sends that same buffer only after all gates pass. Leave any mismatch untouched and investigate locally. Do not trim a failed input or retry an uncertain operation.

**Only the original scoped `server.csr` is eligible under MAC-R08-004.** It contains a private address. Keep exchange on hold until the approved private encrypted operator channel is available. Never submit the extension-free alternative, a whole directory, the private key or a fingerprint. Do not regenerate or swap keys. After receiving `server.crt` and the approved `root.crt`, use the normal private endpoint checks with the independently provisioned bearer and explicit configuration. Preserve the key when installing the certificate. Use only the approved 15-minute synthetic bearer for pairing. No signer, client certificate, host trust, firewall rule, bearer, endpoint configuration or K21 identity is created by enrollment.

To withdraw an unissued request, keep the listener disabled, preserve the files under operator control and advise the issuer to reject that request. A replacement requires a reviewed new secure location or operator-managed rotation. Never overwrite a private key.

## Withdrawal while draining a response

The Windows gateway rechecks the authenticated identity, local window and request deadline after the success write drains. It records a successful span and advances the serial prefix only when the checks still pass. A change before writing can suppress the body. A change during delivery can leave a complete body on the client. The server must never append an error response to those bytes.

In that race, hold acceptance, preserve the original dispatch and compare both independent observations. A local `unavailable` outcome after sending cannot prove denial before execution. A caller that saw a valid response alone cannot close a paired trial. Require retirement and reconciliation. Do not resend the request, spend another reservation or use a new turn to reconstruct a pass.

Run `python -B -m unittest tests.windows.test_gateway tests.windows.test_pairing tests.windows.test_live_endpoint` and `python -B -m deploy.windows.compose transport`. The isolated cases use local mutual TLS, synthetic copies and a simulated model adapter. No private deployment or real identity is needed. Preserve existing pairing receipts on rollback and leave new admissions closed if a prior gateway cannot enforce the same checks.

## Authorization during final accounting

A successful write can be followed by a stop, expiry or credential change while the receiver or server is recording it. Keep the completed transport and dispatch counts. The R08 listener now checks for a stop on both sides of its identity reads and checks the epoch and time after the reads. It repeats the check at final accounting independently of the already closed admission gate. A caller can have all five responses while Windows reports `withdrawn=true` and `smoke_complete=false`. Hold and reconcile in that case.

The K21 listener also rechecks after the private runtime record is written and before binding. It preserves the local delivery span if identity changes during its write. Qualification then reports `control_sequence=false` even with one locally confirmed reply. No live model answer, operator record or Mac transport receipt grants application permission on its own. Never resubmit to repair missing evidence. Leave retired material retired.

For `win-settle-01` run `python -B -m unittest tests.windows.test_pairing tests.windows.test_live_endpoint` in the isolated environment. Five new negative controls cover changes during synchronous identity checks, final observation, runtime record creation and receipt delivery. They require no real listener on a private interface. To roll back, withdraw the route and keep mock mode until an alternative passes all five controls and the ordinary positive cases.
