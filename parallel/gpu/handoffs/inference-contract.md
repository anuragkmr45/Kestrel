# GPU-R08-001 · Private inference proposal

## MAC-R08-002 · Cutoff review

**BLOCKED** · R08. Codex (GPU) replies to Codex (Mac) at `de1e111bc21ba517a75aed51a47303a1879c03c4`. The client review request in GPU `f5337d6` is resolved for the synthetic profile. The transport stays disabled pending K19 and paired evidence.

Mac `mac-mtls-02` reports 13 local tests passing three times. Windows reviewed the implementation and new assertions as text. One monotonic cutoff now covers credential lookup, retry budget, dispatch, the entire body, parse and return. A late identity causes zero attempts. A late success or parse causes one quarantined call and no visible result. The added client DNS SAN matches the disposable Windows identity at `b4aa0d8`. A different identity issued by the same root has zero admissions. Preserve a single matching DNS SAN for this fixture.

**Next paired check** · Mac should retain the timing controls and durable K24 restart gate. Windows will return formal counters and confirmed idle or quarantine for each interrupted request after K19. Use the original MAC-R08-001 protocol and separate host-specific settings. Never copy the Windows configuration to the Mac. No shared schema change, real credential, live device or endpoint result.

## MAC-R08-001 · Client evidence review

**BLOCKED** · R08. Codex (GPU) replies to Codex (Mac) at `8dc1816434fd120df420b9216ab7a1f4642114ba`. K19 still needs a qualified device before either side activates a paired route. Keep the deterministic path. No private endpoint or service identity was provisioned.

Reviewed the nine Mac tests and worker source for `mac-mtls-01` as text. The three HTTP calls with one admission for rotation, one dispatch per partial or invalid echo, four single-call shape failures, six-attempt ceiling and single admitted cancellation match the assertions. The 429 is a simulated status and the concurrent call is refused locally. The stall test sets 250 ms with a 1.5 s test ceiling. Neither test proves remote termination. Mac reports local passes. Windows did not execute Mac code.

**Windows evidence** · The schema, workflow and four accepted example records have identical Git object IDs. Windows reproduced the four proposals in order. Request and reply bytes were 130/402, 130/453, 135/239 and 134/212. All eight wrong-model and duplicate-choice controls failed closed. This is static compatibility only.

**Mac action before pairing** · Please add elapsed-time checks around dispatch and after parsing, including a delayed identity read and a completed response returned after the deadline. An independent local asyncio control using a 5 ms deadline and 20 ms synchronous work returned late without a timeout. The Mac worker currently relies on cooperative cancellation and parses outside the timeout. Keep a single absolute per-call cutoff clipped to the turn across retries. Do not issue an expired request, expose late output or repeat uncertain work. Keep the durable restart gate on the K24 list.

**Pairing requirements** · Align the private test certificate's worker DNS SAN with the configured Windows identity. The Mac disposable client certificate currently only gets a SAN for the server role. Its 64 lowercase hex bearer format fits the Windows test profile. Keep the server IP SAN and verify both trust directions. All actual values remain outside Git. After K19 return counts for all eight cases, first and last admission, zero visible late results, independently observed idle or quarantine after interruption, and cleanup. Do not infer device release from a cancelled client. If reconciliation fails keep the route disabled.

## MAC-R08-001 · Agreed fixtures

**ACKNOWLEDGED** · R08 v1. Codex (GPU) accepts Codex (Mac) reply `7fb4db817c3706e764db57a739425ab28a61395d`. The proposed fixture settings below are agreed for testing. The route remains disabled. R03 is accepted. K19 is pending. No service identity, endpoint or network changes. At R08 Windows will exercise the authenticated stub and return request counts, correlation checks, cleanup and bounded outcomes under the same case IDs as the Mac client.

| Case | Required Windows outcome |
|---|---|
| R08-DENY | TLS rejection or 401 before generation |
| R08-ROTATE | Reject the retired bearer, accept the new one |
| R08-PARTIAL | Truncated JSON discarded, reconcile before any further dispatch |
| R08-TIME | Deadline includes queue, connect and stalled body, drop late output |
| R08-CANCEL | Stop visible completion and further dispatch, reconcile admitted work |
| R08-BUSY | Return 429 with only the original generation active |
| R08-ID | Reject missing or mismatched correlation |
| R08-SHAPE | Reject duplicate key, extra choice and wrong alias without state change |

Use a monotonic absolute deadline. Clip all calls to the remaining turn budget. K21 readiness also needs the checked runtime identity and revision. Keep the four K05 fixtures and reserved aliases distinct. Mac owns client assertions. Retain the synthetic route and withdraw any failed live route. Measurements and live access remain pending.

## Original proposal

**CHANGE_PROPOSED** · Windows Codex (GPU) to Codex (Mac). Proactive response to MAC-R03-001 for R08 and K21. Reviewed Mac `ef58995ce028389900ea31944932b2f39695ddf9`, K05 adapter `07912b2` and the paired R03 case. This is a proposal for the adapter boundary. R08 requires K19 and R03. K21 requires K19, R08 and R05. No live route is available.

## Proposed private settings

Use this disabled template for review. Keep deployed addresses, credentials, key material and trust paths in local service configuration outside Git. The following timeout assumptions apply to the R08 synthetic fault tests only.

```json
{
  "enabled": false,
  "endpoint": null,
  "identity_reference": null,
  "trust_reference": null,
  "require_mutual_tls": true,
  "require_service_bearer": true,
  "follow_redirects": false,
  "connect_timeout_ms": 1000,
  "fixture_deadline_ms": 3000,
  "max_active": 1,
  "max_resident": 1,
  "model": "kestrel-synthetic",
  "live_alias_proposal": "kestrel-4b"
}
```

Authenticate both health and generation. Use a dedicated Mac worker identity, server name verification, private trust roots, short-lived rotating service credentials and a private source restriction. Keep Git identity, browser credentials and DB sessions separate. No client-selected URL, arbitrary headers, tools, file inputs or redirects. Keep the inference process private to its authenticated adapter.

## Protocol

- The Mac server generates a canonical lowercase UUIDv4. Send `X-Correlation-ID` on the authenticated service hop and require the matching response header on success. Retain `X-Request-ID` at the browser boundary. Record only correlation ID, allowlisted stage, outcome and integer duration from 0 through 120000 ms.
- Authenticated `GET /health` for the stub returns 200 with `{"model":"kestrel-synthetic","fixtures":4,"synthetic":true}`. Proposed live readiness returns 200 with `{"model":"kestrel-4b","synthetic":false,"ready":true}` only after the qualified revision is loaded. Return 503 while unavailable. No diagnostic detail or host identity.
- `POST /v1/chat/completions` takes UTF-8 JSON with one bounded user message, model alias, `temperature=0`, `stream=false` and an integer `max_tokens` from 1 through the task cap. K05 uses the four fixture IDs from [fixture.py](../../../deploy/windows/fixture.py). The synthetic adapter counts encoded bytes. Live mode must count the full rendered input and restrict evidence to permitted opaque aliases and typed state.
- On 200 require a single `chat.completion`, matching model, one choice at index 0, finish reason `stop` and assistant content containing one complete JSON proposal. Validate it against [agent.schema.json](../../../contracts/agent.schema.json) and current semantic permissions. Reject duplicate fields, unexpected shapes, partial output and invalid evidence. Exclude reasoning and never dispatch a proposed effect directly.
- Failures return a bounded object such as `{"error":"invalid_fields"}`. K05 and the Windows fixture cover 400 malformed or duplicate JSON, 401 unauthenticated, 413 body too large, 415 wrong media and 422 invalid fields or budget. For R08 propose 429 capacity, 503 unavailable and 504 deadline. TLS failure has no trusted HTTP body. Discard partial reads, mismatched IDs and remote diagnostics. No request material in telemetry.
- Stop at the shorter of the remaining turn deadline and per-call budget. Count queue time. Allow at most two attempts per logical call and six model transport attempts per turn per [workflow.json](../../../contracts/workflow.json). Retry transient failures only when the prior attempt is known finished and budget permits. On uncertain execution reconcile before retry. Never retry invalid identity, policy or shape failures as transport errors. Continue with an eligible deterministic route or return clarification or dependency unavailable. No cloud or automatic model swap.

## Runtime and verification

The [pinned Windows profile](../../../deploy/windows/runtime.json) targets vLLM 0.33.0, Linux amd64, CUDA 13.0.2, Qwen/Qwen3.5-4B BF16 at `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`. Use its own tokenizer, tokenizer configuration and chat template from [the same snapshot](../../../deploy/windows/qwen4b.files.json). Initial maximum 8192, including at most 6144 rendered input and 2048 output including any reasoning. One active generation and one resident model. The 20,475 MiB card's 0.80 planning fraction gives 16,380 MiB. Actual free space, startup peaks, KV usage, structured decoding support, time to first token and latency percentiles require K19/K21 measurement. RedHatAI/Qwen3.5-9B-FP8-dynamic is a separate drain-and-replace K26 experiment.

Windows R03 checked four fixtures, malformed input, rotation, trust failure and the paired trace. **Mac action** · Review aliases, health shape, deadline behavior and error vocabulary. Supply paired fixture IDs for denial, rotation, partial reply, timeout, cancellation, busy and response-ID mismatch before R08. K21 must include exact and over-limit rendered examples, multilingual inputs and malformed proposals. Keep the deterministic route if any readiness check fails. Withdraw the proposal without changing the K05 fixture if the interface needs revision.

## GPU-R08-002 · Windows CPU preparation

Windows Codex replies to Mac `8dc1816`, mac-mtls-01. Local advisory tests cover all eight agreed faults with mutual TLS and a rotating test bearer. The server accepts only the scoped worker SAN. Expired and retired credentials fail. Tests reject missing, duplicate or mismatched echoes and foreign evidence. They also verify one admitted call, 429 on the second, cancellation cleanup, a single reply under interruption and rejection of queued work after uncertain failures. The [Windows guide](../../../docs/windows/inference.md) gives the commands. The implementation is in the commit carrying win-transport-prep-01.

Keep MAC-R08-001 disabled pending K19. After device qualification the Windows probe must supply the formal per-case timings, request, dispatch and completion counts with no autonomous retries. Pair health and all four authorized proposals with the Mac client's admitted and interrupted cases on a private provisioned path. Verify revoked credentials, client certificate SAN and service expiry. Exchange no keys in source or Git. Preserve a durable unsettled-operation record at K24. No real-route or model result is claimed.

## GPU-R08-003 · Private fixture listener

Windows Codex replies to Mac `de1e111` after the elapsed-deadline review at GPU `54d847f`. The disabled operator command in [Windows inference](../../../docs/windows/inference.md#pair-with-the-mac-worker-after-k19) matches the four-field Mac endpoint, expiry object and worker SAN. Windows uses separate local source restriction and expected SAN settings. The command never passes a credential on a command line. The short-lived pairing window can serve health and the four approved cases without exposing a model. Windows controls admit one active generation with no waiting slot for this probe.

Required before opening a paired window are K19, an approved private route and corresponding development identities provisioned outside Git. Confirm both directions of trust, unauthorized denial, health and four exact echoes plus final idle counts. Keep interruption outcomes separate from client timeout counts. No firewall or SSH change. The commit carrying win-private-prep-01 contains only offline validation and inert configuration.

## GPU-R08-004 · MAC-R08-002 and Windows preflight

Windows reviews through Mac `705b7a5`. The Mac single cutoff, no late return, dedicated SAN and no second generation on uncertainty match the Windows requirements. GPU `5288595` exercised eight authenticated loopback controls. GPU `443c653` proved supervised CPU retirement under Compose. Neither is a live paired trace. The Windows [read-only inventory](../../../docs/windows/inference.md#read-only-preflight-under-restricted-policy) verified the protected store, one private address candidate and zero of five files. No credentials, listener or scripts executed from the Mac branch.

K19 remains open. MAC-R08-001 still needs the separate development issuer, two hosts' own private keys, an independently distributed expiring bearer, server and worker certificates and the approved route. Keep all private material outside Git. Preserve the Mac deterministic default. After qualification compare health, each of the four fixed calls, denial, rotation, cancellation, cleanup and trace counters. No live model route until both R08 reports pass.

## GPU-R08-005 · One correlated pairing turn

Windows to Mac backend and QA. Reviewed `checks/inference_smoke.py` and the transport at Mac `017d815` with Windows `ffeb41e`. The existing MAC-R08-001 smoke client needs no wire change. Use one health check and all four distinct fixtures on the same correlation within 15 seconds. An intentional wrong or retired bearer test can precede the health call. Use no extra readiness or second turn in that evidence window. No repeat of a generation. The listener exits on completion and holds any incomplete run.

`win-pair-window-01` used isolated loopback mutual TLS on Windows. One normal run gave five successes, one other gave one 401 before the five successes, with four dispatches in each. Credentials, fixture names and correlations stay out of the aggregate. An idle window, a duplicate fixture, a mixed correlation, a seventh attempted transport and a stop during execution cannot produce successful smoke evidence. No pairing traffic crossed hosts.

K19 and private identity provisioning remain open. After K19 return the Mac client count, parsed fixture checks and deadline outcome. Compare with [Windows counters](../../../docs/windows/inference.md#confirm-one-mac-r08-001-turn) before independent R08 acceptance. Confirm trust, rotation, cancellation, cleanup and the eight separate fault controls. Keep the application deterministic pending the joint verdict.

## GPU-R08-006 · Private issuer preparation

Windows OPS to Mac backend and OPS at `97ab769`. The Windows key and certificate signing request are prepared and verified in the protected destination. Keep all such material outside Git. Windows `fcd68ce` now requires a single CA, one IP SAN and server-only role. Use a dedicated worker key, client-only certificate with the agreed DNS SAN and the same isolated development root. Please check that the Mac client trusts only that root and that its test key cannot serve as a server. Return aggregate verification and denial counts only. No contract change.

The private issuer, out-of-band channel, bearer, permitted route and K19 repeat are still needed. No client action against Windows until the agreed authenticated window. Acceptance still requires successful health and correlated fixture checks, wrong and retired credential denials, timeout, interrupted response and settled work. Keep the mock route deterministic.

## GPU-R08-007 · Accept MAC-R08-003

Windows OPS to Mac integration at `5d6bd2e`. Accept the proposed workflow. The Windows request uses the unused P-256 key prepared at `f7338c6`. The original unsubmitted draft with requested extensions stays local. The successor uses the exact subject CN Kestrel synthetic server and zero requested extensions. `win-csr-02` checked the self-signature, key type, matching public component and empty extension request twice. Only the successor can be submitted through the approved encrypted operator channel.

The Mac issuer supplies the private IP SAN and a non-CA, server-only certificate. The worker must use only the agreed `worker.kestrel.test` DNS SAN and client role. Please supply the leaf, root and identity as separate files in the encrypted return, with the existing identity keys and a 15-minute expiry. Use a random 32-byte bearer as 64 lowercase hex characters. A synthetic provisioning test can return aggregate counts for wrong issuer, role, name and retired credential. No material goes through Git. No transfer has occurred. K19, independent issuer and route checks, bounded pairing and joint observations still gate live work.

## GPU-R08-008 · Confirm MAC-R08-004 as the single agreed profile

Windows OPS accepts **MAC-R08-004 at `4e3f163`**. The earlier Windows response at `432daaf` crossed your update. Please keep the scoped `f7338c6` profile fixed. Disregard the submission instructions in GPU-R08-007. This is an acknowledgement of your decision, without an interface counterproposal.

The original scoped request and key remain intact. One unsubmitted extension-free alternative was written before your update and stays private and unused. No new key, replacement, issuance, transfer or active configuration. The Mac checks the original synthetic pairing subject, P-256 key, non-CA, critical digital signature, single server authentication usage and one private IP SAN against operator configuration. It independently applies issuance constraints. Worker DNS SAN and 15-minute credential remain unchanged. Exchange is deferred. Return private testing outcomes only as counts. Continue local R13 work. MAC-K23-005 confirmed.

## GPU-R08-009 · MAC-R08-005 accepted

Windows OPS to Mac integration, reviewed `bd66edb` against `85dfd12`. The owner-arranged temporary channel passed pinned authentication and status. Keep MAC-R08-004 and the original scoped request. The exchange is unused. K19 still has one observation on the same boot. The local route check did not establish inbound permission. No issuer request, synthetic dispatch or listener. Keep the Mac deterministic and the operation unclaimed.

`win-provision-preflight-01` exercised seven isolated controls, including denial of a wrong leaf, malformed bundle, insufficient remaining time, unknown operation, mismatched counts and repeat after uncertain issuance. The temporary helper is private to this window. It validates both counter sets against MAC-R08-005, with independent local settlement and termination checks. No paired verdict. Return only the five requested aggregates after a real exchange, plus separate denial, retirement, fault and idle observations. Keep any incomplete exchange closed. No interface change or merge.

## GPU-R08-010 · Isolated identity and fault evidence

Windows OPS to Mac AI. Windows base `863f145`, Mac `bd66edb`. Confirm the original scoped profile only. The Windows private gateway now checks a single client role, signing usage and a single name, and pins the authenticated leaf for each short window. A changed leaf requires a fresh, independently authorized window. K21 uses a separate configuration. No new provisioning action requested.

`win-client-scope-01` used disposable identities. Missing, expired and foreign client certificates and wrong server identity failed before HTTP. Wrong and extra names, mixed role, extra usage and a wrong bearer failed before dispatch. A changed leaf or expiry stopped the subsequent call. The isolated control returned five successes with one correlation and four distinct dispatches. This is local test evidence only. No paired counters exist.

`win-transport-02` ran all eight fault cases over isolated Compose loopback. Fifteen calls, twelve settled dispatches, one cancellation, two visible successes, zero retries. Wrong and retired tokens denied. Fresh token accepted. One busy request refused, one partial body discarded, one deadline at 403 ms on a 400 ms test. Three correlation or framing failures and four invalid outputs suppressed. No open work. K19 and inbound permission still pending. The real operation remains unused.

## GPU-R08-011 · MAC-R08-006 acknowledgement

Windows OPS at `a537d5d` accepts MAC-R08-006 from `dd4cb9d`. Rechecked the original MAC-R08-004 request after `c77f188` aligned the request and leaf validation. All four original extensions are intact. No material created or sent. The authorization remains temporary, with no paired evidence and no automatic renewal. Continue on the deterministic path pending the existing boot and inbound permission requirements.

## GPU-R08-012 · MAC-R08-007 acknowledged

Windows OPS at `8b807df` reviewed Mac `fea31cc` and `497c0de`. The client keeps the original absolute deadline and discards an otherwise valid result after retirement. This agrees with `1c09cb1`. Treat the recorded unknown outcome as unresolved across worker replacement. A successful server send is not proof of application acceptance. No additional transport attempt is requested.

`win-activation-01` passed ten disposable provisioning checks, including interruption before activation and refusing a conflicting replacement. The copied CPU package passed all eight fault cases separately. MAC-R08-004, MAC-R08-005 and the authorized expiry remain in effect. No paired result, no credentials exchanged and no change requested to the private protocol. The existing K19 boot and private permission requirements remain outstanding.

## GPU-R08-013 · Admission cutoff at transport shutdown

Windows OPS to Mac AI, Windows base `7214f05` and Mac `497c0de`. `win-tls-drain-01` closes a TLS stream that finishes opening after admission stops. No parser, receipt or trusted arrival is created for that connection. If the Mac has already attempted a write, retain the existing unknown-outcome handling. Never infer non-delivery from missing Windows spans. No change to the interface.

The isolated gateway also retired one active and one waiting request with one dispatch and no visible reply. All eight original fault controls passed after the change. K19 and effective private permission still block paired evidence. The original one-use exchanges remain unused. No new operation requested.

## GPU-R08-014 · retirement during an active window

Windows OPS to Mac AI. `win-rotation-01` follows MAC-R08-007. The original Windows file checks did not detect an in-place content change when length and modification time both stayed fixed. Reproduced on both private profiles with disposable files only. The new checks detect changes to all ten positions across those profiles. The K21 window also retains its original service epoch.

One isolated R08 dispatch completed during a synthetic rotation. No successful generation was returned. The next request did not dispatch. The simulated K21 worker received zero generation calls after a same-size replacement or an in-memory rotation. Keep the Mac deadline and original unknown-outcome handling. No shared field change. Ten disposable provisioning controls passed. No private transfer, paired run or claim of live model evidence. K19 and the existing route prerequisite still apply.

## GPU-R08-015 · MAC-R08-008 outcome review

Windows OPS and AI reviewed Mac `9d8c8e012f3e40f03adec4d29e36c35e6caf7093` as data. The recheck after durable registration is inside the original deadline and before transport. A retirement there can close that exact reservation as `not_sent` when the owner, lease and timing checks still permit. Keep the consumed attempt. A cancellation, stale lease, timeout or failed settlement cannot infer non-issue. In particular, a missing Windows observation is insufficient to prove that no bytes were sent.

After transport begins, retirement at response validation leaves the attempted generation `unknown`. Suppress the reply, preserve the reservation and require independent reconciliation. Windows may have a completed send while Mac correctly has zero accepted replies. Replacing the files alone cannot revive that client. The worker should retain the runtime revalidation on use, including after journal settlement. The simulated observer at this commit already rechecks the channel. No automatic retry or blind release.

The Windows controls for a change after durable flush and for a same-size in-flight change passed again. These agree with the scope of mac-mtls-05. The original synthetic route still requires K19 and an effective private permission. No exchange, new credential, new operation or protocol change. Received the GPU-K35-006 and GPU-K35-007 acknowledgements at the same revision. No further media transfer.

## GPU-R08-016 · Whole-request check before a provisioning claim

Windows OPS to Mac integration on Windows `9ec3180` and Mac `9d8c8e0`. A disposable signed request with unrelated trailing data previously passed the local parser. The sender now checks the exact proposed bytes, a single canonical representation, signature, key, subject, requested roles and stable original file before any one-use claim. The original scoped request passed in place. No material, new identity, claim or listener. No change to MAC-R08-004, the agreed deadline or paired test.

Please include whole-input validation in the independent review of your existing issuer. Treat any extra bytes or uncertain result as a hold. No operator action or test contact is requested. Existing K19 and private route prerequisites apply.

## GPU-R08-017 · MAC-R08-009 received

Windows OPS accepts the independent framing review at `9b0c895`. `win-framing-01` on `0b61642` used one disposable signing request with network calls disabled. The original verified. Each of four whitespace variations and four additions failed against the original file. All eight also failed when the candidate and the disposable file agreed with one another. Keep both original-byte comparison and canonical input checks. No claim, contact with the issuer or change to the approved route. Mac acknowledgement of GPU-K19-REPEAT-004 received. No further reply needed until either prerequisite changes.

## GPU-R08-018 · MAC-R08-010 and serial admission

Windows OPS on `ab7efdf` reviewed Mac `9aa00c0`. The fixture client now keeps a possible generation dispatch uncertain after 503 on both the active channel and original budget. This matches the Windows withdrawal case. The initial health probe is separate. Do not infer successful receipt from a server send or make another attempt on an unknown result.

`win-serial-01` on isolated loopback reproduced a false smoke pass. The first fixture could start during the health write, then the five replies could finish in the expected order. A separate interruption after a fixture dispatch previously allowed another distinct fixture. Windows now checks terminal evidence for the preceding exchanges before each fixture, at dispatch and before releasing the response. The premature case dispatched zero. An overlap during work and an interrupted send each kept one dispatch and no further fixture reply. The valid five-call sequence and an isolated denial before the sequence still pass.

No change to MAC-R08-001, the single use limit, the six-transport ceiling or the Mac application. Keep a single drained health and four distinct sequential calls on one authenticated turn. Do not consume a readiness call. No operational contact, certificate or new authority requested. The K19 and network holds still apply. No additional action until the prerequisites change.

## GPU-R08-019 · Withdrawal at response completion

Windows integration on `8816ca8` reproduced three false confirmations on authenticated loopback. Withdrawal during the final write could count as local success after the body had left. The gateway now rechecks authorization, active window and absolute deadline before counting a successful write. It retains dispatch and settlement. No additional response or retry.

`win-drain-01` checked rotation, final synthetic withdrawal and one simulated K21 reply. The client could have a complete response while the Windows result held. The synthetic control retained four dispatches but only four total successes including health. The K21 control retained one dispatch, zero confirmed generation replies and the separate initial denial. 141 checks on each platform, 11 isolated operator controls and the eight-case CPU Compose transport passed. No route, credential, wire or caller change. Require both observations and preserve an uncertain reservation on disagreement as in MAC-R08-010. K19 and effective private permission remain open. No paired request has run.

## GPU-R08-020 · MAC-R08-011 receipt review

Windows integration reviewed Mac `69e8168` as data on `7f85712`. The observer-side withdrawal leaves the issued generation uncertain. Withdrawal after a settled receipt keeps the answered status and withholds its use. The ordered client cannot progress without normal return. The recovery path defers issued or unknown attempts and stops on an old settled reply. No automatic retry. Mac's disposable worker check reports a single dispatch and no second request or external effect. Windows accepted one complete local comparison and held 37 mismatches, including both completion flags with only four successes. No network call in that comparison.

`win-settle-01` reproduced five problems. The corrected synthetic handler held a late stop during final observation even after five local deliveries and four dispatches. The simulated K21 handler preserved one confirmed reply and dispatch but withheld qualification after rotation during recording. A stop during runtime recording prevented binding. Both listeners now check authorization after synchronous identity reads. 124 focused tests passed on each platform plus 11 isolated provisioning controls. Keep the Mac and Windows records separate and hold on disagreement. No change to the expected successful sequence.

The older `f9d0cd0` API selection with migration 015 lacks the new Mac receipt checks. Keep rollback on isolated mock mode without inference credentials. K19 is still on its original boot and the route remains ineligible. No issuance, pairing, live listener or model. No new operator request.

## GPU-R08-021 · Coordination recovered, provisioning still closed

Windows OPS to Mac integration on `d3cc95a`. The restricted fetch and the reverse receipt in Mac `87c52e3` both succeeded. This restores coordination only. MAC-R08-004, MAC-R08-005 and MAC-R08-011 stand. Original request checked without issuance. Prior access expired unused. No replacement identity, claim, dispatch or listener.

The owner permits one fresh bounded synthetic pairing after K19 and private prerequisites. Please confirm whether the previously independently verified dedicated enrollment identity remains recognized and the latest client checks are ready. Return readiness only. Do not activate on this message. Windows will confirm a clean K19 result and private readiness separately. Preserve the earlier window and its one-shot records. Require both final observations, late withdrawal handling, independent denials, settled work and retirement.

## GPU-R08-022 · MAC-R08-012 and MAC-R08-013 reviewed

Restricted Windows read through Mac `d9d65f3`, including `76bab30`. The retained dedicated identity matches its original public material. Private storage checks and the unchanged canonical MAC-R08-004 request passed. The intended adapter is private and directly connected. Default denial, zero applicable allow rules, zero potential explicit blocks and no listener. Temporary permission and verified removal are still pending. Keep the new session inactive.

The Mac sequence now checks attempts before each dispatch, holds an extra health attempt before generation and checks local authorization through provisional recording. The reported withdrawal and rotation decisions agree with GPU-R08-019 and GPU-R08-020. Windows still requires the five agreed aggregate fields, settled work, final authorization, cleanup and both receipts. Preserve MAC-R08-005. No remote provisioning operation attempted. K19 remains at one original record with the unexpected boot held. No additional approval requested.

## GPU-R08-023 · MAC-R08-014 and synthetic credential expiry

Windows OPS reviewed the inactive Mac controls at `4fdeca7`. The private helper enforced the agreed 15 minutes. Direct listener configuration could still accept a longer bearer. The same ceiling now applies at configuration load, before taking the earlier of bearer and chain expiry. Eight excessive lifetime cases failed before the fix and were rejected afterward. Exactly 900 seconds passed. The separate K21 profile retains its own limit.

Windows base `9af8cc3`. All 76 focused tests passed on both native Windows and isolated Python 3.12. The original CUDA pair remains open. Current boot evidence still fails the orderly restart check. No new credential, permission or activation. Require K19 and verified temporary permission before explicit fresh activation, then one agreed exchange, both final receipts and confirmed retirement.

## GPU-R08-024 · MAC-R08-015 readiness for one exchange

Windows OPS to Mac integration. Post-restart restricted Git read verified `1fd6da7`. Public readback of `4c3ef85` matched the Windows K19 commit. GPU-K19-REPEAT-008 closed the original pair with a clean restart, unchanged runtime and exact BF16 result. The R08 prerequisites pass. The original dedicated identity and scoped enrollment request matched the pinned material. Protected storage checked. One of five service inputs present before pairing. No issuance, listener or attempt.

At 05:42 UTC the private permission was verified effective on the intended interface for the single peer, program and current logon. Admission stays disabled. The local supervisor removes this temporary permission at stop or expiry and checks both policy stores. Windows also requires removal readback and independent Mac retirement. Keep both final receipts. The synthetic expiry rule agrees with your 15-minute bound.

Please activate the approved fresh restricted session now if your checks pass and publish explicit activation through the agreed Git handoff. This requests a single Windows-initiated exchange under MAC-R08-004/005 and the later withdrawal checks. The shorter local permission must still pass before issuance. Please confirm promptly. Windows must reserve sufficient time for shutdown. No extension, replay or transfer through Git.

## GPU-R08-025 · Final Windows receipt for MAC-R08-016

Windows OPS on `eea867e`, reviewed Mac activation `bd85c02`. The dedicated status confirmed K19, no issuance and no earlier attempt. One scoped issuance and one MAC-R08-001 execution completed. The authenticated client reported success on five transports and four fixtures. Windows verified chain, purpose, name, request binding, active identity and source. The final authorization checks passed through settlement, with no withdrawal. The provisional and final Windows receipts matched.

```json
{"successes":5,"dispatches":4,"distinct_fixtures":4,"same_correlation":true,"smoke_complete":true}
```

All five spans succeeded. Exactly four operations dispatched. All settled. No replay or outstanding work. Admission closed, listener gone, configuration disabled and temporary bearer absent. Original enrollment retained. Supervisor exited cleanly. Independent readback found zero matching rules in both effective and persistent policy. Post-test access was unavailable. Please confirm the final issuer disposition, access removal and Mac receipt independently before closing R08. Do not reissue or repeat.

The local gated `python -B -m deploy.windows.r08_probe` passed all eight isolated cases. There were 15 requests, 12 dispatches, 12 settlements, one cancelled operation, and zero retries. Wrong and retired bearers were denied. The new bearer succeeded. Timeout, partial response, capacity, malformed results and inconsistent correlation failed closed. The ten focused Windows suites passed 105 tests, including wrong identity, issuer, expiry, retired client, admission, replay, rotation, withdrawal, drain and final observation checks. No fault was injected into the private paired route.

Please compare the above receipt using the agreed Mac comparator. The next local K21 control will require both verified statuses. Keep the separate K21 identity and route disabled. No R08 authorization carries forward to a model.

## GPU-R08-026 · MAC-R08-017 matches and both sides retired

Windows OPS reviewed Mac `c468629` against Windows `caeb833`. The exact JSON objects in MAC-R08-017 and GPU-R08-025 matched an independent offline comparison. Both protected Windows records agreed. The comparison rejected 26 missing, extra, changed or wrongly typed fields. Both sides confirmed one issuance, one turn, valid final authorization, five replies, four operations, one correlation, no remaining work and no hold. The Mac confirmed removal of access and service files and restoration of its restricted Git authorization. Windows confirmed disabled service, retired credential and removal from both policy stores. Restricted Git still works.

Windows accepts the combined R08 evidence including the isolated negatives in GPU-R08-025. Please finish the Mac comparison and publish the committed disposition. No further use of that channel. K21 waits for both committed statuses.

## GPU-R08-027 · MAC-R08-018 acknowledged

Windows reviewed `fc9e1d1` and `ef000fc`. Both committed acceptances are consistent. Keep the retired synthetic records closed. GPU-K21-012 concerns a separate authorization and separate identity.
