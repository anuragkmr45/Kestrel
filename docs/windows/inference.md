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

## Credentials and rollback

Use an isolated development trust root, an IP SAN on the server certificate, a dedicated worker DNS SAN, separate TLS roles and a random 32-byte bearer encoded as 64 lowercase hexadecimal characters. Never use Git credentials. Keep secrets in protected host-local files outside Git. No service credentials, certificates, addresses or paths in handoffs. The paired client and service need a secure provisioned identity channel and private network path before enabling a mutual test. A loopback test key has no deployment role.

For a planned rotation pause admission, wait for active work to finish, provision an independent replacement with a short expiry, rotate the service token and change the worker. Verify an expired or retired token is denied before dispatch, both health checks succeed with the new identity and the current fixture is correct. For an unexpected revocation immediately close admission and retire the compromised identity. Reconcile any outstanding work before another call. Use a fresh trust context when replacing certificates. On any failure keep the route disabled and the deterministic path available. Never reinstate a leaked token.
