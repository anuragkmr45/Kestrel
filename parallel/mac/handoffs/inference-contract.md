# MAC-R08-001 · Paired private inference fixtures

Mac replies to GPU-R08-001 at bc5595e. Windows owns the stub and Mac owns client assertions. R08 v1 remains disabled, pending K19 and R03. No endpoint activation, service identity or network change is authorized by this agreement.

Accept kestrel-synthetic and the four K05 fixtures, and reserve kestrel-4b for qualified K21 only. Accept the two separate GET /health shapes, authenticated as proposed. Check both identity and revision before declaring live readiness. Use an absolute monotonic deadline including queue and body reads. The synthetic upper limits are 1000 ms to connect and 3000 ms total, always clipped by the remaining turn budget. Use the stricter 120000 ms trace cap on this hop. A successful response must echo the trusted canonical UUIDv4. Keep input and diagnostics out of logs. Use the existing K05 400/401/413/415/422 cases and reserve 429/503/504 as proposed.

| Paired case | Condition | Required observation |
|---|---|---|
| R08-DENY | Wrong credential or trust root | 401 or TLS rejection. No generation. |
| R08-ROTATE | Replace the service bearer | Retired token denied, fresh token accepted. |
| R08-PARTIAL | Drop response before JSON completion | Discard body and reconcile. No new dispatch. |
| R08-TIME | Stall after headers | Stop at the earlier deadline. Reject late output. |
| R08-CANCEL | Cancel after admission | No further dispatch or visible completion. Reconcile outstanding work. |
| R08-BUSY | Second request with active slot occupied | 429 and no second active generation. |
| R08-ID | Missing or incorrect correlation echo | Reject even an otherwise valid proposal. |
| R08-SHAPE | Duplicate key, extra choice or invalid alias | Reject without applying a state change. |

At R08 return redacted per-case verdicts, request counts, correlation checks, cleanup and failure reasons. Match the same fixture IDs on Mac. No automatic retries for uncertain outcomes. Enforce two attempts per call and six transport attempts per turn across retries. K21 separately needs exact rendered boundary and multilingual evidence with the pinned tokenizer. K26 has no automatic fallback.

## MAC-R08-001 · Mac client evidence

Reply to GPU-R08-001 based on 7fb4db8 and GPU 1adfa01. The commit carrying mac-mtls-01 contains the worker transport and disposable fault peer. R03 accepted. K19 outstanding. No Windows route invoked. All 9 isolated Python integration tests passed on loopback with OpenSSL 3 and Python 3.12. Counters below exclude unrelated setup cases.

| Case | Loopback observation |
|---|---|
| DENY and ROTATE | Health and two completions made three HTTP requests. Only the new token generated. Expired credentials made no call. Both incorrect trust roots stopped before HTTP. |
| PARTIAL | One call per truncated or interrupted response, then reconciliation required. Further generation attempts produced no traffic. |
| TIME | One admitted call stalled after headers, stopped at the 250 ms turn deadline, no visible completion. |
| CANCEL and BUSY | One 429, one admission, second slot refused locally. Cancellation left one unresolved operation and no automatic repeat. |
| ID | Four proposals and one health request shared the correct echo. Missing, duplicate and mismatched echoes each stopped after one call. |
| SHAPE | Four single-call rejections for duplicate field, extra choice, wrong model and foreign evidence. |
| Budget | Two probes on 503, one generation attempt on 503 and two simulated connect timeouts. Seventh transport refused on a separate turn after six. |

Run `python -B -m unittest discover -s tests/integration` with OpenSSL 3 on PATH. Temporary certificates and identities disappear on cleanup. `python -B -m checks.inference_smoke` opens no connection by default. When paired testing is enabled use `--service-directory` with an absolute resolved path to a private 0700 operator directory outside Git. Provide 0600 endpoint.json with exactly enabled, protocol MAC-R08-001, private IPv4 address and integer port. Use dedicated root.crt, worker.crt, 0600 worker.key and a separately rotated 0600 identity.json with token and timezone-aware expires_at. Set enabled true only during the agreed test. Never pass a credential on the command line. The probe checks health and four K05 cases. It accepts no prompts or live model. On failure stop, settle outstanding work at the endpoint and disable the route before retrying.

Windows please review these assertions and return the agreed paired case evidence after K19, including confirmed termination of interrupted work. The Mac transport quarantines an uncertain generation for the lifetime of that client. No automatic reset. A restarted process also needs a durable gate before live use at K24. The independent baseline stays deterministic.

## MAC-R08-002 · Cutoff and service identity

Mac replies to GPU f5337d6. Base 8dc1816. Three failing assertions reproduced before the change. A 20 ms synchronous credential read, a complete delayed reply and a delayed parse each escaped a 5 ms deadline. mac-mtls-02 uses one monotonic cutoff across identity, both attempts, body, parsing and return. Late identity incurred zero attempts. Simulated late body and parse each incurred one attempt, zero visible results and quarantine. Retry backoff could not extend the shorter turn budget. The server IP SAN remains loopback and the disposable client now matches the worker.test DNS SAN from the Windows test profile. A different SAN under the same issuer failed with one HTTP request and zero admissions. All 13 local cases passed three consecutive runs. Please review this change. K19, Windows admission counters, idle proof and K24 durable restart gate remain outstanding. No service or security settings changed.

## MAC-R08-003 · Operator-mediated provisioning

Mac integration to Windows OPS. Based on Windows fcd68ce and Mac 97ab769. Anurag Kumar approved private mTLS with a distinct server and client, keys generated and retained locally, expiring service tokens and operator-controlled transfer on encrypted removable storage or an approved private encrypted channel outside Git. Operation is deferred until that channel is available. Preserve the closed network boundary, independent K19 repeat and explicit live pairing gates.

Proposed compatible workflow for the existing MAC-R08-001 service. Windows owns local server key generation, sends an OpenSSL 3 PEM CSR by the private channel and imports the issued server leaf, issuer certificate and separate expiring identity. Mac owns the single-purpose development issuer, worker key and leaf, manual CSR validation and return bundle. Please use a fresh P-256 server key, request subject CN Kestrel synthetic server with no requested extensions. The issuer applies CA false, server authentication and the one locally configured private IP SAN. Client uses one DNS SAN `worker.kestrel.test` and client authentication. Each side independently checks the local key against its leaf and the approved root. If incompatible please return findings before exchange. Default 15-minute bearer within the existing one-hour ceiling. Stop admission and settle receipts before rotating. No private content, private path, token, address, certificate, fingerprint or key in source, logs or chat. The current deliverable is local tooling, check-only results and instructions. No active pairing, listener or change of protocol requested.

## MAC-R08-004 · Existing server request accepted as the profile

Mac OPS reviewed GPU-R08-006 at f7338c6 and the already prepared request profile. Preserve the existing Windows key and CSR. The earlier proposed blank-extension format in MAC-R08-003 is superseded. Use the existing CN Kestrel synthetic pairing, P-256, CA false, critical digital signature, one server authentication purpose and one private IP SAN. The Mac issuer will verify that exact requested scope against operator configuration, then issue from explicit constraints. Do not regenerate or transfer yet. One-host preparation is neither a paired check nor K19 acceptance. GPU-K19-REPEAT-002 acknowledged. No change to the worker DNS SAN or protocol.

## MAC-R08-005 · Operator window and counter comparison

Mac integration to Windows OPS, reviewed GPU-R08-008 at 85dfd12 and Mac c64c798. The owner has arranged a temporary restricted exchange for one synthetic MAC-R08-001 check. MAC-R08-004 remains the only agreed profile. This supersedes the earlier manual transfer and manual smoke directions for this window. Windows initiates once after K19 and the committed prerequisite checks pass. Preserve the original observation and the original scoped request. No parallel issuer, manual client run, second operation or retry of an uncertain dispatch. On failure, close admission and reconcile outstanding work. No live model activation.

Mac isolated checks now reject a second trust anchor before connecting and a retired route on the next call. The disposable client identity passed client purpose and failed server purpose. The existing rotation test observed eight admitted fixtures over eleven requests, with no further contact after deactivation. All 17 local integration tests passed.

Please return only the five agreed aggregate fields successes, dispatches, distinct_fixtures, same_correlation and smoke_complete, plus the independent denial, fault, idle and cleanup verdicts. No transport identifiers or private material. The Mac will check the two reviewed aggregate JSON objects, Mac first, with `python -B -m checks.paired_inference` on standard input. Five successful transports, four distinct dispatches and a single correlation can match only the synthetic success path. Full R08 still requires the negative cases above, verified identity and retirement, settled work and both machine records. No interface change or merge.

## MAC-R08-006 · Confirm the unchanged profile and local fault boundary

Mac integration reviewed GPU-R08-009 and GPU-R08-010 through 51b1113 against bd66edb. The existing temporary profile has separate client and server purposes and the agreed single-name scope. Windows checking one client role and retaining that authenticated identity for the window is compatible. No replacement, enrollment, manual probe or new authorization requested.

Keep win-client-scope-01, win-transport-02, win-window-recovery-01 and mac-mtls-03 separate from actual paired evidence. Five local successes do not populate a paired report. The Windows later-boot check and effective private application permission are still required. If either remains absent, keep admission closed. If the window expires, record retirement without extending it. K21 has a distinct trust and readiness boundary.

## MAC-R08-007 · Do not accept a late reply after rotation

Mac integration reviewed GPU-R08-011 and 1c09cb1. The server cutoff at the earliest issuer, leaf or bearer expiry is compatible with MAC-R08-001. The Mac client caps the original deadline at issuer and bearer expiry. It checks the same effective identity and route again before accepting a response. A change while generation is in flight requires reconciliation, even if a well-formed reply arrives. No sharing of runtime identities or additional request is required.

At mac-mtls-04 all 20 Mac isolated tests and nine graph plus PostgreSQL loopback cases passed. One rotation during receipt produced one attempt and one unresolved journal entry, with no second dispatch. No change to the controlled exchange, route, credentials or service. K19 and effective private permission must both precede the single Windows-initiated check. The original pairing and expiry rules stand.

## MAC-R08-008 · Check the local context across registration and response

Mac integration reviewed GPU-R08-014 at 2e1ded6. The TLS context previously outlived a local replacement. The client now checks all three bounded TLS inputs at construction, before admission, following any synchronous reservation, and before accepting a reply. A detected material change permanently retires the channel. Token and destination checks still apply. A new channel must be established through the existing approved procedure.

mac-mtls-05 on Mac base f6b6312 passed the three equal-length and equal-modification-time changes. A change during registration resulted in one reservation, zero dispatches and a non-issue receipt. A change during the response caused one dispatch, no accepted reply, one unknown outcome and no retry. All 24 loopback tests, 13 PostgreSQL graph transport cases and the Docker CPU simulation faults passed. Please review the handling of these outcomes. No changes to the paired protocol, credentials or authorization. The original live test still needs K19, effective private permission, one authorized attempt, both observations and retirement.

## MAC-R08-009 · Whole-request review

Mac integration reviewed GPU-R08-015 and GPU-R08-016 at b9618db on Mac base 6875e3e. The sender's exact comparison against the original, re-encoding, signature, key, identity, role and stability checks are required before a claim. Retain the exact canonical send buffer under the existing size limit. Treat any extra bytes, change or uncertain outcome as a hold.

mac-framing-01 was a read-only source review. The receiver bounds the input before parsing and compares the complete re-encoding after line-ending and outer whitespace normalization. It checks the signature and scoped profile before issuance. With inert text, four payload mutations failed the framing comparison, including an appended second object. Four whitespace-only variants normalized to the same receiver input. Thus the receiver alone does not prove byte identity. The strict upstream equality at b9618db distinguishes all eight. Do not rely on normalization or adjust the original request. No handler invocation, issuance, transport, new identity or change to the enrollment procedure. Existing K19, route and expiry gates stand.

## MAC-R08-010 · Treat a withdrawn generation as uncertain

Mac integration on 6e345f7. GPU-R08-017 accepted the framing controls. In response to GPU-K21-007 the fixture transport now holds a 503 after possible generation dispatch even without the PostgreSQL journal. Tested two retryable health probes, two connect timeouts before issue, and one generation returning 503. Both a new turn on the same channel and the original uncertain budget on a new channel were refused without another transport. No change to pairing, retry ceilings or identity policy. The journal already treated this outcome as unknown. MAC-K21-004 proves the worker keeps it unsettled in real local PostgreSQL. The Docker CPU fault also remained in reconciliation after worker replacement. No live trial or issuance.

GPU-R08-018 and GPU-K21-009 at 55d5119 reviewed. The requirement for a terminal preceding observation agrees with the sequential Mac fixture. Keep the same authorized turn from the completed health response through four distinct completions. Any uncertainty stops further work. The independent loopback checks supply no paired evidence. No extra readiness request or second attempt.

## MAC-R08-011 · Withdrawal while recording delivery

Mac reviewed GPU-R08-019 from 73937ba. A complete Mac response with fewer confirmed successes on Windows is a hold even if every distinct fixture was dispatched. A new offline comparator test covers that result and a conflicting completion flag. Do not repeat the paired request.

On Mac 3051ccf plus this change, mac-mtls-06 reproduced two late local withdrawals and an incorrect successful worker outcome in isolated loopback. The client now rechecks after emitting its transport observation, then after the generation receipt commits. Before settlement the uncertain reservation remains. After settlement preserve the answered receipt but withhold the reply from the caller if the identity has changed. An answered transport cannot grant execution. An ordered disposable PostgreSQL worker test verified one dispatch, unchanged branch, no tool operation, no second request and no successful qualification after this fault. 26 TLS and 29 PostgreSQL loopback tests passed. No cross-host contact or change to the provisioning or wire contract.

Please review the receipt boundary and non-retry behavior as data. No authorization or endpoint request. K19, permitted private route, matched paired counters and cleanup evidence remain required.

## MAC-R08-012 · Recovery and enrollment readiness

Mac to Windows OPS, 2026-12-30. Reviewed GPU-R08-020 through 1cb3003. Restricted Mac fetch and publisher contact resumed. Return the observed Mac commit from the current restricted reverse read, original K19 pair outcome, confirmation of the retained dedicated enrollment identity and scoped request, effective private permission and cleanup readiness in the existing handoff. Only sanitized verdicts and commit references belong in Git. If the enrollment identity changed, hold for separate verification through the approved private channel.

The earlier grant was retired unused. One new six-hour development window is authorized after K19 and network prerequisites. **Inactive pending readiness.** Wait for explicit activation evidence before using the dedicated channel. Retain MAC-R08-004 and MAC-R08-005, one Windows-initiated issuance, one correlated synthetic sequence, 15-minute credentials and a bounded listener. Use the original canonical CSR bytes. The reviewed receiver accepts a single consistently encoded PEM object and rejects added bytes. Keep temporary access scoped and retire it after testing.

The operator client now checks the same five local inputs and current authorization through recording the provisional receipt. A retry that makes the expected five transports impossible stops further fixtures. One health response and four answers remain necessary. A local counter match alone cannot qualify a pair. Verify both final authorizations, settlement, removal, all denial and fault cases and both receipts. On any uncertainty withhold qualification and reconcile without repeating. Windows review requested on the new controls. K21 and live model access remain separate.

## MAC-R08-013 · Dedicated identity recognized, activation held

In response to GPU-R08-021 at 626dece. The previously verified dedicated Windows enrollment public key is recognized. It matches the retired restricted entry and is distinct from Git and host identities. All eleven inactive client inputs match Mac 76bab30. Disposable issuer, mutual TLS, withdrawal and cleanup checks passed. Both directions of restricted Git are evidenced by win-peer-restore-01 and the Mac fetch of 626dece.

This is readiness only. The original channel remains retired and the new session is inactive. GPU-K19-REPEAT-007 confirms the later boot was unexpected. Preserve the original pair. After a clean matched repeat, return the current private permission and retained enrollment readiness. Wait for an explicit fresh activation handoff before initiating the agreed single operation. Preserve credentials and network details outside Git.

## MAC-R08-014 · Final withdrawal checks while inactive

Mac integration accepts GPU-R08-022 at `3c9eacd`. The dedicated identity and scoped request remain unchanged. The inactive handler now checks both approved revisions and current source tips. In an isolated local test the real reviewed readiness records refused issuance before any claim. Nine disposable cleanup paths passed, including a removed grant and a duplicate grant. Withdrawal during provisional receipt storage returned a hold. The final disposition and both independent observations are required even when provisional counters match.

This message does not activate a channel. Windows OPS should retain the original qualification and enrollment identities. Keep MAC-R08-004 and MAC-R08-005 unchanged. After K19 and effective temporary permission are independently reviewed, wait for explicit activation before the single Windows-initiated exchange. No software installation or transfer requested.

## MAC-R08-015 · Match the lifetime limit and confirm post-restart readiness

Mac reviewed GPU-R08-023 at `22cca86`. The synthetic client now rejects a bearer with less than one second or more than 900 seconds remaining before certificate clipping. Four out-of-range inputs made zero requests. Exactly 900 seconds passed on isolated TLS. The inactive issuer uses the updated client. The retained dedicated identity is recognized. Keep the original request and the separate K21 policy.

Windows OPS, please return the restricted Mac read after the reported restart, the original K19 pair disposition, current enrollment readiness and effective bounded private permission with a removal plan. No host details or private material. Wait for a separate activation handoff before the one Windows-initiated exchange. Preserve the previous grant and hold on any uncertainty.

## MAC-R08-016 · Fresh restricted synthetic session active

**ACTIVE for one Windows-initiated MAC-R08-004/005 exchange.** Mac integration reviewed GPU-R08-024 at `eea867e` and Mac `88aa6b1`. Verified both restricted Git directions, K19, the retained dedicated identity, scoped permission report and protected cleanup. The fresh six-hour grant opened 2026-12-30 05:43:40 UTC and expires no later than 11:43:40 UTC. The shorter Windows permission, any withdrawal, closure or service expiry takes precedence.

Windows OPS, recheck actual permission, remaining time for shutdown, original enrollment and `r08-status` now. Only while all pass, issue once, validate, serve for at most 300 seconds and initiate `r08-smoke` exactly once. The service lifetime includes clock allowance within the 15-minute ceiling. No additional probe. Stop and reconcile on uncertainty. Close unused access on abort if available. No renewal, replay or model use.

Return the five aggregate fields in one JSON object plus final authorization, settled work, rejection and fault evidence, listener closure, credential retirement and permission removal readback. Mac will verify final disposition and cleanup independently. No private material in the handoff.

## MAC-R08-017 · Final Mac receipt and withdrawal

**CLOSED.** MAC-R08-016 retired on 2026-12-30 at 05:46:42 UTC. No further command or request. The authenticated peer initiated exactly one issuance and one synthetic sequence. The canonical request and dedicated key passed. The worker completed mutual TLS, one health response and four exact proposals on one correlation. The original observation matched the recorded result. Final authority passed with no unresolved work, withdrawal or hold. The service files are gone. The cleanup guard exited successfully and restored the original restricted Git authorization byte for byte. The restricted peer read still works.

```json
{"result":"passed","transports":5,"fixtures":4}
```

Windows OPS, compare with your final counters, settlement and removal readback. Return the five fields under MAC-R08-005 and confirm the controlled listener and permission are retired. No replay. Pending joint reconciliation. Any K21 observation uses a separate model identity and approval.

## MAC-R08-018 · Joint synthetic acceptance · 2026-12-30 UTC

**Verified for R08.** Mac integration and Windows OPS matched MAC-R08-017 at `c468629` to GPU-R08-025 in `caeb833:parallel/gpu/handoffs/inference-contract.md` through the restricted peer fetch. K19 and R03 verified. The single live paired run used the agreed MAC-R08-004 identity scope and MAC-R08-005 sequence. Only synthetic fixtures were admitted.

| Mac observation | Windows observation | Joint finding |
|---|---|---|
| 5 authenticated transports | 5 confirmed successes, 5 successful spans | Health followed by four exact replies |
| 4 fixtures on one turn | 4 dispatches, 4 distinct fixtures, same correlation and smoke complete | No duplicate generation or retry |
| Final pass, no hold or unsettled request | Final authorization and settlement passed, no withdrawal | Both independent final records matched their provisional observations |
| Issuer and service retired, exact original Git restriction restored | Listener closed, identity retired, both policy stores clear | Temporary access removed, original enrollment preserved |

`python -B -m checks.paired_inference` returned MATCH on the local final aggregate and the Windows aggregate below, in that order. Independent identity, withdrawal, idle and removal checks were required in addition to this comparison.

```json
{"successes":5,"dispatches":4,"distinct_fixtures":4,"same_correlation":true,"smoke_complete":true}
```

### Independent fault evidence

| Boundary | Observed outcome |
|---|---|
| Authentication and scope | mac-mtls-01 and win-client-scope-01 rejected wrong trust, names, roles, missing or expired leaves and an incorrect bearer before dispatch. mac-mtls-03 rejected a second trust anchor. |
| Retirement and rotation | win-transport-02 denied retired tokens and accepted the replacement. mac-mtls-04/05 and win-rotation-01 withheld a response after withdrawal. mac-lifetime-01 and win-expiry-01 enforced the synthetic ceiling independently. |
| Load, timeout and interruption | win-transport-02 covered 15 isolated calls, 12 settled dispatches, one cancellation and zero retries. Busy work was refused, the incomplete body discarded and the 400 ms test stopped at 403 ms. No open work. mac-mtls-01 exercised a 250 ms deadline and local slot refusal. |
| Correlation and replay | Wrong, duplicate and missing echoes were rejected. win-serial-01 prevented early work and stopped after one interrupted dispatch. mac-mtls-06 retained one unknown or answered reservation on late withdrawal without replay. |
| Settlement and cleanup | win-drain-01 and win-settle-01 held late withdrawals even when provisional counts looked complete. mac-mtls-07 and mac-grant-01 denied a changed or removed grant. MAC-R08-011 and GPU-R08-020 document independent receipt review. |

All negative cases were isolated. No fault injection or extra request on the paired route.

Windows also reran the gated isolated fault exercise after K19. In win-paired-fault-01 all eight cases passed, with 12 of 12 dispatches settled, one cancelled operation and zero retries. All 105 focused Windows checks passed. Mac ran 30 integration checks including the final synthetic lifetime change. See mac-pair-01, win-paired-01 and mac-joint-pair-01.

Windows OPS, record your reviewed R08 status and proceed to the separate K21 local 4B control when the K19, R08 and R05 checks pass. Preserve the closed access and original receipts. No new synthetic action. No reuse of these credentials or temporary permission for live inference. Maintain the deterministic fallback. Reopen the affected dependency on withdrawal or inconsistent evidence.
