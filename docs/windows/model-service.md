# K21 development worker

## Isolation

The host authenticates requests and applies the admission gate. The model process has no HTTP server. Use a private input and output pipe to a single local Docker container with networking disabled. It should see only the approved read-only source subset and the selected read-only model, never an entire checkout, general artifact directory, database, socket, service identity or secret. No raw request logging, telemetry, host IPC or automatic pulls. The short-lived CPU controls use six tokenizer files without weights or a GPU.

The [MAC-K21-001 interpretation](../../parallel/gpu/handoffs/K21.md) permits the analysis profile for development. Keep lookup, clarification, BI controls and unrepresentable changes unavailable on the model service. Alias IDs must be sorted numerically. History can include only a compact list of at most 11 unique descending source ordinals and the four approved topics. No text instructions in a summary. Worker-side access checks, grant revocation, receipt and state comparisons on the Mac remain mandatory.

## Engine profile

The worker uses the [vLLM 0.33.0 AsyncLLM interface](https://docs.vllm.ai/en/v0.33.0/api/vllm/v1/engine/async_llm/) to decouple engine access from the private API. Load [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) at the [approved revision](../../deploy/windows/runtime.json). Revalidate the full snapshot before use. Disable remote code, downloads, optional encoders, prefix sharing, request logging and template thinking. Forward measured token IDs directly. Check tokenizer vocabulary equality and model limits on the resident engine. The serving process uses the same template and tokenizer for input and output validation.

Use BF16 with one GPU, language model only, 0.80 device memory fraction, 8192 sequence tokens, 6144 input, 2048 maximum generated and one unfinished request including the internal queue. Start with eager execution and chunked prefills of at most 2048 tokens to limit startup memory. Keep Linux guest and host headroom under observation. Change these provisional choices only from measured evidence. Never load the challenger alongside the primary.

[Structured output](https://docs.vllm.ai/en/stable/features/structured_outputs/) uses an action-specific grammar, temperature zero and one sample. No generated text is streamed to clients. Reject partial responses, mismatched identifiers or input tokens, extra sequences, truncation, invalid syntax, invalid bindings and impossible calendar dates. Apply the full canonical schema and semantic permissions independently of the decoding copy. Keep the model unavailable after an unexpected worker exception or timeout until process retirement is verified. Never repeat uncertain work.

## CPU preflight

```powershell
python -B -m unittest discover -s tests/windows -p test_runtime_worker.py
python -B -m unittest discover -s tests/windows -p test_proposal.py
python -B -m deploy.windows.schema_probe
```

The last command uses the actual vLLM engine argument and sampling classes with the pinned local tokenizer path. It compiles the control schemas and matches known response tokens. It does not construct an engine or access GPUs. No standalone worker launch. The authorized host supervisor must enforce K19, R05 and R08 before mounting the snapshot or attaching a device.

Record host launch duration separately from worker initialization. Per generation, report first-token and total time in monotonic nanoseconds. Scheduler queue, prefill and decode intervals come from engine timestamps. Omit missing intervals and preempted timing samples from speed calculations. No speed, accuracy, sustained capacity or fallback claim from the CPU profile.

## Single resident lifecycle

Use `python -B -m deploy.windows.resident status` for a read-only check of the local container name and outstanding receipt. The status command never implies model readiness. `python -B -m deploy.windows.resident check` first checks the committed dependency closure for K21. It then checks the host and guest, two K19 records spanning a restart, current driver and display state, the immutable local image, the 14-file model and both separately sealed manifests. Check takes no model action. Starting a model from a missing or modified kit is prohibited. Retain the original archives for rollback.

The supervisor uses a unique external run record plus one fixed container name. It passes only the approved worker modules, two contracts, example fixtures, metadata and read-only snapshot to the image. The startup response must match the 4B revision, vLLM version and model alias. Engine health uses a fresh private request ID and the revision before readiness. Results must also match the current command ID. Input closure during generation retires the process. A framing, count, schema or identity failure cannot trigger a second generation. No unverified text or credentials belong in process arguments or counters.

For initial resource control, require at least 85% free VRAM, an idle adapter, a Linux engine with 14 GiB total RAM, 6 GiB of available Windows memory and the existing development disk reserve. The container limits CPU to six cores, confines host memory to 12 GiB without additional swap and caps shared memory at 1 GiB. Observe the guest during loading. Keep the Windows process and WSL responsive. Never raise limits solely because initialization fails.

### Stop and reconcile

1. Withdraw the route. A normal exit closes input, waits up to 30 seconds, checks that the container is gone and verifies idle hardware. The external receipt is retired only after independent observation.
2. After an interrupted session use `python -B -m deploy.windows.resident status`. If the exact worker still exists and must be stopped, `python -B -m deploy.windows.resident stop` checks the stored run ID, label, name, pinned image and network mode before stopping that immutable container ID. It never stops an unrecognized container. No host, driver or Docker service restart.
3. If the worker is absent while the receipt is open, `python -B -m deploy.windows.resident reconcile` checks independent device idle and retires the matching local receipt. Keep the service unavailable if state cannot be confirmed. Do not remove the guard file by hand. Reconcile the original operation and permissions on Mac separately. There is no automatic resubmission.
4. Return to the deterministic route on identity drift, stale output, repeated failure or memory pressure. Recheck stored digests, resource headroom and R08 identity before starting another test.

To check lifecycle plumbing alone, run `python -B -m tests.windows.probe_docker_lifecycle`. This launches two isolated CPU processes inside the retained image without device flags, credentials, weights, host mounts or network. It verifies a wrong label cannot stop either process and exercises EOF and bounded termination. It never uses the resident model name or inference entrypoint.

## Exact window control

Use `python -B -m deploy.windows.schema_probe --limits` for the CPU-only test. Supply no arguments, request contents or token estimates beyond the mode flag. Windows verifies the pinned MAC-K21-002 bytes and builds six synthetic sections in the isolated receiver. Inert padding changes neither the authorized state nor the decoder. Count the actual tokenizer section outputs, then measure the complete template including separators and the generation prefix. A one-token overflow must fail before inference even though each individual section remains within its budget. Never offer a padding switch to network clients.

The private supervisor can issue this single, fixed control on an idle worker after the K21 gates. It pins the original request again in the worker and requires a measured 6144 in the returned engine timings. The 2048 reserve is an upper bound. Never request a padded answer or substitute a precomputed model response. Stop on an invalid response, a wrong count, a timeout or pressure. No result from this synthetic window may enter an application session.

## First authorized local run

Once K19 and both R08 reports are verified and both R05 pins are still valid, use the native Windows supervisor.

```powershell
python -B -m deploy.windows.pilot_gates K21
if ($LASTEXITCODE) { throw 'Review outstanding K21 evidence' }
python -B -m deploy.windows.model_service smoke
if ($LASTEXITCODE) { throw 'Hold the route and inspect resident status' }
```

The supervisor checks placement, source, driver, manifests and private device observations before a weight mount. Keep the machine free of other inference work. The process uses disposable loopback mutual TLS and a fresh service bearer. A wrong bearer must get 401 without admission. Both health checks must echo valid request IDs. Excess text must fail on the host. A shorter oversized token section must reach only the worker tokenizer. Neither can generate. A separate authenticated request must produce the period-only MAC-K21-002 proposal. Each of the six exchanges needs one matching span. The worker must report 400 input tokens.

Only after closing this listener does the operator control use the private pipe for the exact 6144-token prompt. It must yield the same approved intent. The timeout is 15 seconds per generation, including queue time for HTTP. Inspect initialization, first-token, queue, service, end-to-end, throughput, observed pressure and shutdown separately. The worker load timer includes in-container integrity checks. The startup timer includes Docker launch. The total timer includes the host preflight and reconciliation. Counter failure or low headroom latches withdrawal. An interrupted or invalid result requires investigation. Never automatically resubmit or claim throughput from a single completion. Record sampled peaks with their sample count and maximum gap.

After K21 and K22 have been accepted for R11, `python -B -m deploy.windows.model_service restart` exercises two sequential starts. It requires a clean exit, device idle, closed receipt and another dependency review before the second launch. This exercise does not restart Windows. The operator must still collect the paired K21 trace and fallback comparison. No Mac exposure, live model qualification or generation is established by the tests in `tests/windows/test_model_service.py`.

## Compose controller

See [supervised lifecycle](containerization.md#supervised-lifecycle). The Windows supervisor starts the Compose GPU job in the foreground and checks the created container again before a load. A second, exclusive private file records the actual ID for that run. Both name and label lookups must agree during admission and recovery. The initial starter, device evidence, model bindings and external operation reservations have independent lifetimes. Never remove them to clear a hold. Only an authenticated operator can reconcile the corresponding Mac request. No option for detached GPU launch.

## One paired K21 request

The production route stays disabled. This synthetic development command enters the existing foreground Compose supervisor only after K19, both R08 reports and R05. Keep the CPU fixture and model identities separate. The [R08 procedure](inference.md#pair-with-the-mac-worker-after-k19) applies to the private adapter, certificate roles, allowed peer, local store, 15-minute maximum credential lifetime, stop marker and rotation. Require exactly one worker DNS SAN.

Use the distinct protected model store. Never point it at a retired synthetic service or copy prior keys. Provision `model-endpoint.json` from [this disabled template](../../deploy/windows/model-endpoint.example.json), `model-identity.json`, `model-root.crt`, `model-server.crt` and `model-server.key`. Use a dedicated model worker and fresh bearer distributed through the approved secret path. Keep the worker private key on Mac. The Windows protocol selector is local, with no header or Mac contract change. Enable it only for the agreed window. Disable it afterward.

These commands were exercised with an empty model identity store. Inventory reads only counts. The check stopped before credentials or loading because dependencies were missing.

```powershell
python -B -m deploy.windows.live_endpoint --inventory
python -B -m deploy.windows.pilot_gates K21
if ($LASTEXITCODE) { throw 'Review K19, R08 and R05' }
python -B -m deploy.windows.live_endpoint --check
```

Only when those checks pass, the approved operators are paired and the host is idle, use `python -B -m deploy.windows.live_endpoint --serve-seconds 300`. The live invocation remains untested. This command repeats the local smoke controls in the same monitored worker. Do not start a concurrent smoke job. A temporary local listener closes and the full-window job finishes before the private route opens. An identity change, expired credential, missed engine check, memory pressure, partial result or failed retirement holds the exercise.

The confirmed private source must first send a well-formed but incorrect bearer with its valid worker certificate, then probe authenticated `GET /health` and send the exact 474-byte MAC-K21-002 object without a trailing newline. Use the same client certificate throughout. Wait for each response before proceeding. `GET /ready`, missing authorization, a replacement leaf and additional attempts cannot establish the three-step `control_sequence`. The denial establishes no trusted turn or identity. Only an authenticated call can pin the worker. MAC-K21-003 requires one application turn for health and generation. The first authenticated health result fixes the turn in memory. The paired listener checks the two earlier controls and turn before reading a generation body, before dispatch and before reply. A mismatch withdraws the trial. Reconcile any possible dispatch with Mac even when no reply is visible. K24 uses its own dedicated reservation. The service reports one boolean for the ordered comparison. Both operators must still verify actual receipt and retirement. A failed comparison must preserve the observations of any dispatch. Preserve the Mac cutoff and current grants. The service polls the idle worker every five seconds. There is one dispatch, no waiting slot and no automated retry. The service closes after the call or the selected window, at most 300 seconds. Use the `stop` marker for withdrawal. Follow [retirement and reconciliation](#stop-and-reconcile) on any uncertainty.

The protected local runtime file contains the current run, revision, engine, tokenizer and template pins and a bounded UTC expiry. Independently verify actual deployment identity, freshness and authority. Never use this unsigned observation to issue trust. Only a successful matched generation can result in a separate four-field R03 span there. The two operators compare that UUID privately with Mac admission and echo. Neither file is a K24 receipt. Preserve any incomplete observations. Share only redacted counts, verified matches and aggregate metrics. No request body, correlation ID, key, local address or generated text in Git or counters.

## Separate interruption rehearsal

Run `python -B -m unittest discover -s tests/windows -p test_interruption.py` for the isolated rehearsal. It uses ephemeral local mutual TLS, an actual CPU child process with a simulated engine protocol and an empty temporary store. Keep the paired qualification worker separate. It has already executed local controls.

The Windows adapter in `interruption.py` has no public entrypoint or remote reservation API. Construction is restricted to a separate exercise with a fresh run. The normal private endpoint never selects it. Only the eventual independent operator can supply the Mac reservation. Before actual use verify K19, R08, K21, R11, K23, R09 and the Mac workflow gates. Confirm the operator channel, synchronized clocks, private ACLs, current authority, container binding and fresh runtime independently. This operator integration remains pending.

1. Mac reserves the attempt and retains lease and turn. Windows binds the exact original run, revision, correlation and Mac physical ordinal to one locally generated command. Probes count toward the ordinal. Confirm the flushed reservation through the independent channel before sending. The challenge is an identifier only.
2. The registered run cannot perform ordinary generations or boundary jobs. Refuse any different input or correlation. After independent authentication and admission recheck the binding under the pipe lock. Write and flush a second exclusive dispatch record before sending. After the flush compare the open files with both original reservations and the dispatch content. Refuse a replaced reservation even when the bytes match. Recheck credential epoch, cutoff, health and projection before the send. A dispatch record means the request **might** have been sent. On any uncertainty preserve all records. Never reconstruct or issue it again.
3. Withdraw on interruption. Require independent process exit, container absence, no surviving work, queue drain, sender fencing and idle device evidence before a replacement. A fresh distinct worker for the probe accepts only health. Compare all identifiers and time order privately. An active socket, a successful probe or these files cannot settle the request.
4. Only the Mac operator can consume an independently verified receipt under the agreed freshness and authority checks. Preserve a committed operation key. No automatic generation, turn advancement or publication after settlement. On failure keep the Mac reservation in quarantine, retain the incident files and leave the route disabled.

## Development replay inputs

`python -B -m deploy.windows.schema_probe --history` runs in the network-disabled Linux AMD64 image with six verified tokenizer files. It reads only the pinned adapter and decoder from the reviewed Mac commit. The model, database and network are absent. Use [the input freeze](../../parallel/gpu/handoffs/K23.md#gpu-k23-004--windows-development-family) for comparison. Inputs, translations and intermediate outputs remain local.

The initial exclusion comes from a trusted fixture. Positions 2 through 100 alternate calendar years with a separately constructed base at every step. The second turn matches MAC-K21-002 byte for byte. Recent cues use only the earlier source positions and the annual topic. Nothing from a previous generation can enter a later request. Ten language variants of the second turn form a separate development slice. They do not increase the family count. A correct answer must match the requested period even when the schema permits either year. Source, changes, dimensions, comparison, population and rank remain protected. No label is supplied to the decoder.

Both the chat template and vLLM renderer must yield the same token IDs. Feed each reference through the real parser and validators. Check the input and count digests before comparing service results. On any change investigate the source, renderer, model revision and contract before regenerating an input set. Keep frozen materials immutable and use a different version for a revised family. Only the application owner can compare actual saved state, branch, scope, authorizations and business results.

## Gated local follow-ups

Run `python -B -m unittest discover -s tests/windows -p test_model_replay.py` for the loopback mutual TLS controls with a simulated private pipe. They check the 109 frozen projections, rejection of a constant year despite valid JSON, token drift, invalid output, prerequisite withdrawal, shutdown and pin reporting. No stored state or business calculation participates.

The original live replay held at turn three. Preserve it and the [diagnostic](../../parallel/gpu/handoffs/K23.md#gpu-k23-010--annual-edit-sampler-and-independent-diagnostic). The private sampler restricts annual edits to the two complete intervals. It cannot select which year is requested. The original renderer and independent validators still apply. After `python -B -m deploy.windows.pilot_gates K23` clears all prerequisites including K21 and joint R11, confirm a clean reviewed checkout, no outstanding receipt, no resident worker and an idle device. Run `python -B -m deploy.windows.model_replay --local-history` on Windows. It verifies the frozen renderer first, uses a fresh supervised Compose worker and sends one request at a time over authenticated loopback. It has no remote listener. The per-request deadline is 15 seconds with zero waiting slots. Compare the reporter's digests with the [freeze](../../parallel/gpu/handoffs/K23.md#gpu-k23-004--windows-development-family).

The report distinguishes outcomes at each side of the loopback connection. `observed` counts attempted positions. `arrivals` excludes the readiness check and counts only authenticated execution attempts. `dispatches` includes failed worker calls. `end_to_end_ms` measures the client through reply or transport failure. `queue_ms` covers time spent waiting, `service_ms` covers completed and failed dispatches to the gateway cutoff, and `settlement_ms` covers the work itself through local cleanup. A request refused before admission contributes no queue or service interval. Missing timing, unexpected identities or unequal terminal statuses invalidate the report.

On a lost or discarded reply, stop sending. `lost_replies` and `reconciliation_required` stay set even when the worker finished and the server sent a success. Check the separate retirement evidence. Never count the lost result as a correct answer or automatically resubmit it.

Compare missed positions, field errors and omitted cases against all planned inputs. A wrong but valid projection is counted and cannot influence any subsequent input. An invalid output, denial, timeout or input token drift stops dispatch. Never credit omitted inputs. An infrastructure failure may terminate the run without a report. In that case keep the whole run unresolved. Check retirement and the local guard before recovery. Keep the deterministic route on any discrepancy. Only aggregate the local development evidence after clean shutdown. No saved-state, multilingual population, holdout or business accuracy claim follows from this run.

## Verify the pinned SDK without weights

Use `python -B -m deploy.windows.schema_probe --stream` in the reviewed checkout. This offline probe mounts the approved tokenizer subset, the frozen synthetic control and a small allowlist of source files. It supplies no device, model weights, external network or listener. The host accepts only the nine reviewed integer counters. It discards container diagnostics.

The production worker sends a copy of the rendered IDs as [vLLM 0.33.0 token input](https://docs.vllm.ai/en/v0.33.0/api/vllm/inputs/#vllm.inputs.tokens_input). The probe compares it to the installed SDK constructor. It exercises the [asynchronous iterator](https://docs.vllm.ai/en/v0.33.0/api/vllm/v1/engine/async_llm/) with a synthetic queue in place of the engine. The collector, completion class, request class and timing record are from the actual image. There is no AsyncLLM instance. Split and coalesced cumulative outputs must preserve the entire rendered prompt, correct completion, token count and timing units. A later output cannot rewrite earlier token IDs. Truncation and malformed JSON produce no completion. A changed input, altered prefix or corruption flag aborts the job. Cancellation must close the iterator, request abort and leave no active synthetic job.

Three of the thirteen inputs exercise the installed OutputProcessor. Supply a split EngineCoreOutput stream, map the internal request back to its external ID, detokenize and drain the SDK queue. The complete reference has 65 visible tokens and a terminal EOS counted as token 66. A truncated object and an extra hidden padding token must fail even when the stream reports a normal stop. Compare the exact decoded text with the worker result before validating a proposal. Reject hidden controls, unknown IDs and any conflicting generation count. Equivalent segmentations of the same text remain valid.

The two input sizes are 400 and 6144 with a 2048 output cap. Expect three valid outputs, five invalid outputs, four protocol failures and one cancellation. Timings in this control are synthetic. Do not use them to estimate a model's speed. A failed control holds the worker for review. Keep the previous image and deterministic application route. K19, joint R08, actual model loading and live cancellation evidence remain separate.

## Resolve CUDA settings without an engine

`python -B -m deploy.windows.engine_probe --device` exercises the installed vLLM input path. Run this offline diagnostic on an idle approved device after K19 prerequisites and the first passthrough test. Keep the existing boot pair intact. The tool refuses an outstanding model receipt, active worker, mismatched driver, missing Git control, invalid hardware or insufficient free resources. It is separate from the required K19 repeat.

The 5 GiB Linux container gets the six verified tokenizer and configuration files plus allowlisted code and one checked synthetic control. No model shard, service credential, socket, network or persistent cache is mounted. The [resolved multipurpose model configuration](https://docs.vllm.ai/en/v0.33.0/api/vllm/config/multimodal/) must disable multimodal inputs, embeddings and the media cache. The architecture alone does not determine these effective limits.

The [SDK input processor](https://docs.vllm.ai/en/v0.33.0/api/vllm/v1/engine/input_processor/) must preserve the exact 400 and 6,144 token sequences, structured schema, 2,048 output reserve and one requested completion. The profile test binds the [constructor signature](https://docs.vllm.ai/en/v0.33.0/api/vllm/v1/engine/async_llm/) without calling the constructor. At actual gated startup the worker passes this checked configuration to `AsyncLLM.from_vllm_config` and rechecks it before readiness. A changed limit, backend, media mode, export destination or loader stops startup.

`win-engine-profile-01` measured 15.595 s for resolution and SDK input checks, 40.193 s wall time including host preflight. The allocator reported zero peak tensor bytes. These figures exclude model loading, generation, CUDA driver memory and serving latency. Keep K19, R08 and K21 open until their own acceptance checks pass.

## Misleading topics and required review

Run `python -B -m tests.windows.probe_worker_pipe --review` in the reviewed checkout. The CPU control uses the pinned tokenizer and vLLM output processor in a disposable container. It loads no weights, claims no GPU and sends no data to another machine. The separate test-only handshake cannot activate a resident model. Use `--from-kit` only with a verified release that contains this test and the original synthetic inputs. `--deadline` exercises a separate failure mode.

Twelve independent positions derive from the frozen K23 development family. Preserve the approved year edit, prior scope and exclusion. Three positions deliberately replace only the newest synthetic topic with monthly, ranking or retained-group context. These controls deliberately disagree with typed state. They are never saved to a conversation. Hidden edit permissions, a duplicate source, an unavailable alias, attached rows, extra tools and additional edit rights must fail before worker dispatch. A separate required reviewer withholds one validated reply. The gateway must return only a bounded denial, then accept a distinct authorized position without retrying the withheld one.

The live command is untested and gated. After `python -B -m deploy.windows.pilot_gates K34` succeeds, use `python -B -m deploy.windows.guard_replay --local-review` from an idle qualified host with the reviewed baseline. The supervisor checks the gate before starting, after loading and after retirement. It also checks all six measured input counts against the CPU rendering. A wrong edit, missing review observation, unexpected generation, loss or accounting mismatch stops the sequence. Verify retirement and reconcile any uncertainty. This test covers the local validator and a simulated reviewer absence. Mac authorization, durable state, real tool effects and full K34 acceptance require separate paired evidence.

## Delayed and withdrawn summary controls

Run `python -B -m deploy.windows.schema_probe --schedule` at the reviewed checkout. For a verified offline **CPU** kit use `python -B -m deploy.windows.schema_probe --from-kit --schedule`. Each row reports cited topic count, serialized request bytes, tokens in the recent section, and total input tokens after rendering. The section includes the current request even with no topics. Use packet bytes to check transport size and rendered tokens for the context limit. These values answer different questions.

The check varies only optional annual topic citations on the fixed adapter control. A late summary uses the earlier saved ordinal. A failed citation check omits both optional windows. Every row must preserve the original exclusion, period-only edit, schema and 2,048-token output reserve. The largest measured row in this set was 507 input tokens. This CPU check has no warehouse, live authorization, model generation or GPU. It cannot decide whether a receipt is valid. If a counter or protected field disagrees, hold the case, keep the original control and rerun the original `--history` check. No service change is needed.

## K25 validation input check

Run `python -B -m deploy.windows.schema_probe --positive` from a reviewed Windows checkout containing the MAC-K25-002 peer history. Requires the existing verified Linux AMD64 vLLM image and tokenizer files. This is an offline CPU check. The Mac input is read as pinned data. Only the ten derived request bodies enter a disposable read-only mount. No Git directory, expected answers, setup text, GPU or service. The portable K21-only control cannot substitute for this family.

The tool checks [the ordered requests and measured counts](../../parallel/gpu/handoffs/K25.md#gpu-k25-004--positive-membership-at-mac-k25-002). Treat a mismatch as a hold. Check the reviewed input commit, applied summary, decoder, template and runtime. Never adjust the pins to fit a different answer. For live work the application must advance from the last authorized successful state. This check cannot advance a branch or supply missing results.

### Account for the ten dependent turns

`python -B -m tests.windows.probe_positive` requires the reviewed checkout, the existing image and an idle worker slot. A disposable CPU Compose child uses the real tokenizer and vLLM output iterator with simulated events. It echoes the single year in each current request. There is no model, network on the child, database, setup command, stored result or answer key in this test. The host uses a temporary authenticated loopback gateway and sends one health call then one generation per position. It checks each received period before advancing. Each gateway observation remembers the latest request that had already arrived when its HTTP exchange ended. In this dependent series the value must equal the exchange's own arrival number. Two successful replies cannot credit overlapping turns. Caller receipt, local service completion and engine cleanup remain separate. The probe terminates on the first unexpected response. Do not retry an uncertain attempt.

Run `python -B -m tests.windows.probe_positive --interrupt` separately for the MAC-K25-003 failure path. The same CPU fixture accepts the first frozen request. After the disposable guest enters the stalled SDK stream the client disconnects. The test requires the actual cancellation, one settled dispatch, both abort notifications and the worker's clean exit. One unknown caller result and nine omitted positions leave zero answered and no p95. Never use this switch on a shared or live endpoint. A cancelled worker cannot resolve a missing caller receipt.

`positive_review.compare` consumes only an in-memory caller ledger and settled local observations for one bounded session. It checks the paired health and generation records in order. A health journal entry alone cannot prove a successful probe. Unknown, missing, duplicated, reordered or conflicting records prevent completion. Keep failed service, waiting time, local cleanup and client receipt separate. The aggregate has no individual identities. A transport match cannot establish business accuracy, live model speed or authority to resume a failed branch. Cross-host use still needs independent private reconciliation.

## Worker review and terminal output

The worker owns the original decoder and sends a separate schema copy to the SDK. At the terminal event it checks the complete token types and copies text, token IDs and timings before the iterator resumes. Later stream cleanup cannot change those samples. The stream must still end normally with exactly one final event. The decoded text, output budget, schemas, scope and stop reason remain mandatory.

Before a frame leaves the worker and again when the host receives it, the verified decision must equal the encoded content. Review can reject a result. It cannot replace the response or change the request. Invalid output exposes no completion. A host-side mismatch withdraws that worker and requires reconciliation. Preserve observed costs independently of whether a reply was accepted. Check with `python -B -m unittest tests.windows.test_runtime_worker tests.windows.test_guard_boundary` and `python -B -m deploy.windows.schema_probe --stream`.

## Inspect one-sequence cache requirements

Run `python -B -m deploy.windows.engine_probe --device-cache` only when the same idle-device checks as `--device` pass. This diagnostic is for a change of engine, snapshot, profile or hardware. Keep the paired restart test and service startup separate. Use the digest-pinned runtime and verified snapshot. The host checks the index digest and tensor layout of the two shards. Full-file verification still belongs to the artifact and startup checks. Only approved code and six tokenizer and configuration files enter the network-isolated Linux AMD64 container. The same 150-second process limit applies. No tensor shard is mounted.

The diagnostic passes the resolved CUDA settings and layer descriptions to the pinned vLLM 0.33.0 [hybrid cache planner](https://docs.vllm.ai/en/v0.33.0/design/hybrid_kv_cache_manager/) using its [cache specifications](https://docs.vllm.ai/en/v0.33.0/api/vllm/v1/kv_cache_interface/). Its private planning functions are version-specific and confined to the diagnostic. Require both backends to agree on a layout. An SDK change, unsupported geometry, inconsistent result or missing low-memory rejection holds the diagnostic for review. Do not set a block-count override from this calculation.

| Quantity | BF16 text control |
|---|---:|
| Recurrent and convolution state per linear layer | 2,146,304 bytes |
| Aligned full-attention page, 528 tokens at 4,096 bytes each | 2,162,688 bytes |
| Shared block across groups of eight layers | 17,301,504 bytes |
| Blocks for one 8,192-token request | 16 attention, 3 state, 1 reserved |
| Minimum hypothetical pool | 346,030,080 bytes (330 MiB) |

`win-cache-plan-01` accepted the table above and rejected a pool one byte smaller. The 80% device budget was 16,380 MiB. Subtracting all 9,319,737,856 stored tensor bytes including optional heads and the minimum pool left 7,509,906,944 bytes **unprofiled**. This estimate does not measure usable headroom. A future authorized engine run must measure actual weight residency, context and allocator costs, activations, the allocated pool and concurrent host use. Keep one active generation, one resident model and the existing overload controls.

## Qwen terminal handling

Treat padding and the chat stop as separate identities. Verify that both are special tokens, their IDs differ and padding encodes as a single token. The worker uses a fixed vLLM `bad_words` entry for padding. No request controls this list. The [device control](compatibility.md#k19-device-check-for-structured-output) verifies the effective exclusions with the actual vLLM input path. A terminal padding ID, an internal special token or a second chat stop must still return invalid output even if the displayed JSON looks correct.

Run `python -B -m deploy.windows.schema_probe --stream` for isolated CPU delivery checks. The current report includes four SDK detokenization cases, with hidden and terminal padding both denied. The two older sources in `tests.windows.probe_release_rollback` retain their frozen three-case report. Each suite rejects the other report. Never use historical rollback evidence as certification of the new exclusion.

## Windows startup monitoring

On startup and during generation the supervisor compares CPU counter time to the elapsed host interval. A monotonic sample beyond 50 ms skew can trigger up to three additional local counter reads within the same poll, still measured from the last accepted sample. Keep the same device reading, lowest free host memory, five-second deadline and original 50 ms tolerance. Reject a reset, impossible counters, changed hardware, unresolved skew or crossed memory limit. A worker exit during withdrawal preserves the first fixed monitor code. Never infer a specific cause from an older generic exit. Review the receipt and worker state before starting a distinct test.

## First supervised local result

Windows AI ran `python -B -m deploy.windows.model_service smoke` via the gated foreground supervisor at `c694c26`, with bounded stderr classification and no retained runtime output. The R05 preflight rehashed the sealed image archive and all 14 model files. Both manifest pins in `resident.py` remained unchanged. The worker checked the snapshot again inside the network-disabled AMD64 container. Qwen3.5-4B BF16 on vLLM 0.33.0 used one sequence, a 6,144-token input cap and 2,048-token output reservation.

| Measurement in win-local-4b-01 | Authenticated loopback | Full-window private pipe |
|---|---:|---:|
| Input / output tokens | 400 / 64 | 6,144 / 64 |
| Valid structured period proposal | 1 of 1 | 1 of 1 |
| First token (ms) | 1,931.165 | 859.520 |
| Prefill (ms) | 1,358.903 | 851.593 |
| Prefill tokens/s | 294.355 | 7,214.715 |
| Decode tokens/s | 27.305 | 28.823 |
| Engine queue (ms) | 8.991 | 2.178 |
| Engine total (ms) | 4,237.633 | 3,044.315 |
| End to end (ms) | 4,267.810 | 3,074.841 |

The first route included 0.007 ms admission wait and 4,265.300 ms service. Six HTTP controls included one identity denial and two budget refusals. The tokenized refusal is the single expected failed service admission. Correlation matched. Zero timeout, cancellation, overflow or timing loss. The full-window control followed warmup and used a different transport. Single samples cannot establish percentiles, comparative speed, sustained throughput or business accuracy.

Startup 161,745.731 ms including 158,795.991 ms worker load. Shutdown 13,529.186 ms. Total including preflight 227,447.325 ms. Across 758 host samples the maximum gap was 517.568 ms. GPU peaked at 100% utilization and 17,031 MiB used with 3,444 MiB remaining by the same host counter. CPU peaked at 38.36% and RAM at 20,730 MiB used. Guest peak working set was 4,616 MiB and peak charge was 6,690 MiB under the 12,288 MiB limit. No monitor fault or pressure. The supervisor reconciled the worker exit. No live model left resident. Keep the private configuration disabled until separate pairing. Roll back by withdrawing and returning the Mac to its deterministic adapter. Preserve both operator records.

## Separate one-turn enrollment

MAC-K21-007 narrows this development trial to one approved pairing. Keep the retired R08 files and disabled configuration intact. From a clean reviewed checkout, use `python -B -m deploy.windows.pilot_gates K21` and `python -B -m deploy.windows.live_endpoint --inventory`. On the first authorized preparation only, use `python -B -m deploy.windows.enrollment --model --prepare`. Use `python -B -m deploy.windows.enrollment --model --check` for subsequent read-only checks. Both require a protected store, a single private candidate, a distinct server key and a self-verified scoped request. An interrupted file, occupied destination, active synthetic identity or stale address holds enrollment. Preserve the files for review.

These commands issue nothing. Only a separately authorized operator session may submit the verified request over the pinned channel. Keep the temporary permission limited to that service and source. Certificate validity including clock allowance and bearer lifetime must each fit 900 seconds. Check the current source, remaining lifetime and withdrawal through settlement. The model listener lasts at most 300 seconds. `private_record.envelope` checks the independent resident ID, four runtime pins, remaining window and final span before protected comparison. Match the span on the application side as well. Use a single attempt, then disable the route, retire the bearer, verify both sides and preserve the closed evidence. Hold any uncertainty. Do not rerun the caller or send operator data through Git.

### Readiness and withdrawal

For an approved new deployment, Windows OPS creates the protected model directory with the model option of `Test-KestrelIdentityStore.ps1` where local policy permits. Never change policy to run it. The default synthetic store and its retirement markers remain separate. The model switch selects a fixed sibling without accepting an arbitrary path. Inventory, enrollment and service verification agree on that store. A previously aborted profile must have no bearer and must retain the disabled configuration and exact stop marker. Compare the public keys to both prior identities.

Run `python -B -m tests.windows.probe_model_startup` to rehearse the launcher using the checked files, an isolated simulated worker and disposable loopback TLS. The host library verifies files silently. The staging CLI still reports progress. During serving, stdout carries exactly one post-bind readiness line and then one settled aggregate. A missing, late, extra or different first line is a hold. The operator independently checks the owning process and the immutable resident binding before the turn. Use the withdrawal marker in this session's own protected store. The supervisor checks authority through media verification, worker startup, generation and shutdown. Preserve the operator journal and reconcile locally on failure. A pre-turn close cannot certify a worker restart.

## K21 private application observation on 2026-12-30

Windows AI and OPS on `87a28b1` with MAC-K21-016 at `bc1b88f`. One fresh issue and one protected comparison. Three arrivals in order. Bad bearer denied before admission, authenticated health, then one validated 400-token request with 64 output tokens. Same authorized turn and final span. One dispatch and one answer. No retry, timeout, cancellation, overflow or missing timing.

Gateway queue 0.008 ms and service 2683.079 ms. Worker first token 242.928 ms, prefill 237.081 ms, decode 2433.733 ms, engine queue 1.836 ms and engine total 2675.497 ms. Windows timings exclude the Mac application. Single samples support no percentile claim.

Second clean load after independent preflight and R05 verification of the pinned vLLM and 4B sets. Local controls before pairing validated 400 to 64 tokens in 4185.849 ms and 6,144 to 64 in 2871.642 ms with 2,048 reserved. Both preserved the authorized period proposal. One local identity and two invalid inputs refused. The earlier aborted startup carries no credit.

Startup 162600.742 ms including worker load 159612.763 ms. Shutdown 14657.276 ms. Whole run 251479.796 ms. 839 samples, maximum gap 453.992 ms. Peak GPU 100%, VRAM 17031 MiB with 3444 MiB left by the host counter, CPU 35.52%, RAM 20923 MiB and guest working set 4592 MiB. No pressure or sensor fault. Worker retired, no pending reservation on Windows, listener closed, service disabled, bearer retired and temporary permission absent from both stores. Keep both prior sessions closed.

For rollback keep the model service off and use the deterministic Mac adapter. Any new private test needs a distinct authorization. Preserve the protected receipts outside source control.

### K23 hidden-instruction supplement

The `model_replay --local-history` command checks two independent freezes. Only after all 109 period positions match, a fresh loopback mutual TLS session uses the existing worker to check six additional controls. Three untrusted instruction fields in citation metadata must fail before queueing. Three quoted data variants in the user field must retain the original nine-field answer. The worker sees no expected values. Preserve the first report if the supplement fails, hold the run for review and never blindly replay it. The supplement has its own denominator and does not qualify K34, check persisted state, contact a peer or score holdout data.

### Application token counts for the positive family

Use `python -B -m deploy.windows.positive_meter` on a reviewed Windows checkout to reproduce [the offline counts](../../parallel/gpu/handoffs/K25.md#gpu-k25-008--offline-counts-for-mac-k25-004). The tool checks the original template, projected packets, 70 ordered positions and four compact answers. It uses the pinned tokenizer with no network, accelerator or weights and returns counts only. A changed pin, count, token budget or render disagreement stops the check. Do not supply reconstructed state or reference answers to an inference engine.

### Local delayed delivery for R09

Only after `python -B -m deploy.windows.pilot_gates R09` succeeds, use `python -B -m deploy.windows.delayed_history --local-delay` with the 4B worker idle. Keep the external route off. This synthetic recipient uses a loopback TLS gateway. It pauses after real output validation and before delivery, then changes the recipient's version or grant. The original branch may receive a still-current answer across a fork. A regrant, superseding version or lost receipt must hold a stale answer. An independent fresh control has no optional history. Two invalid metadata controls must fail before dispatch. On error stop, reconcile and preserve receipts. This does not exercise PostgreSQL or confer live application authority. Compare separately to MAC-R09-004.

### Probe-first interruption control

The MAC-K24-007 test must use `interruption.ProbeFirst` when the caller reserves the generation after health. The older `OneCommand` covers prebound unit cases only. See [the ordered control](../../parallel/gpu/handoffs/K24.md#gpu-k24-008--probe-before-reservation-for-mac-k24-006007). `prebind` and `confirm` are operator methods without any listener or transport of their own. The cutoff must already account for the lease, deadline and clock uncertainty. No HTTP input can bind or acknowledge. Do not infer settlement from an idle GPU or marker. An uncertain exchange must retain the original claims and must never be automatically repeated.

## Supervised interruption support

Inspect `python -B -m deploy.windows.pilot_gates K24` before any operator preparation. The task belongs to Mac. Checking the dependency tree grants no access. The Windows path in `interruption.py` is separate from the normal K21 service. It requires one drained health probe and a committed MAC-K24-010 operator exchange before it can submit the single permitted request. There is no operator HTTP route.

The guest requires a first unfinished SDK output matching the committed command, then closes its generator. The pinned SDK aborts the internal request on generator exit. Empty work, no application answer, listener withdrawal, ordered process retirement, independent device idle and an independently observed replacement health check are separate requirements. A terminal output, uncertain write, timeout, new binding, changed clock, failed probe or missing observation holds the original operation. Keep the slot reserved on the Mac. Never initiate another admission to replace an uncertain observation. The private record format is in `termination_record.py`. Do not copy operator frames or service evidence to Git or application logs.

For the CPU-only regression use `python -B -m unittest tests.windows.test_interruption tests.windows.test_termination_record tests.windows.test_runtime_worker` and `python -B -m deploy.windows.schema_probe --stream`. The latter uses installed SDK code with an isolated synthetic output queue. These tests cannot settle a real interruption.

### Separate trial stores

The optional `-Trial K24` or `-Trial K25` on the Windows identity store check requires `-Model`. The matching enrollment options are `--model --trial K24` or `--model --trial K25`. Use the same selected trial for every check and service. Each trial requires its own committed prerequisite evidence, authorization and unused store. The enrollment code checks earlier retirement and key separation. Never move a prior identity, clear a stop or claim, point one task at another task's directory or issue twice. A successful local check alone cannot activate a trial.

## Supervised ten-position comparison

Use `python -B -m deploy.windows.pilot_gates K25` after joint K24. Preserve each earlier claim and check retirement first. Use a separate approved operator, issuer, identity store, temporary rule and service. The private supervisor is outside Git. The service has no unauthenticated mode or command-line launcher. The endpoint and the worker never receive PostgreSQL credentials.

1. Read only the frozen validation input previously reviewed in MAC-K25-002. The reconstructed bytes are an allowlist. Only the Mac application can advance the actual state. It supplies its own current input at each position. The setup turn stays on the deterministic route.
2. Bind one observed 4B runtime and the approved annual sampler. Verify the active client leaf with the first mutual TLS authentication. Require one distinct correlation per position, one successful health response first and the exact ordered body before admission. No repair, retry or second generation. A measured input mismatch withholds the answer. An incorrect but legal year counts against accuracy. Never apply it as a prior state for another position.
3. Compare actual ordered arrivals, worker timings and Mac receipts inside the private session. Preserve issues, omitted cases and unknown outcomes. A lost frame gives no credit. Do not invent a successful transport or a zero time. An independent match covers delivery only. Mac scores returned values, protected fields and retrieved evidence against its own deterministic branch. Keep the separate abstention and authorization controls outside this positive-only denominator.
4. Require an idle service, confirmed close, worker retirement, disabled configuration and verified permission removal before accepting the run. Preserve the private records on a hold. Do not reuse any session. The operator must check final authorization even after a provisional match.

Run `python -B -m unittest tests.windows.test_positive_endpoint tests.windows.test_positive_review tests.windows.test_positive_cases` for isolated controls. Measure the full committed run with the approved operator only. Report per-position model input, output and timing without payloads or identifiers. Ten observations support a median. Keep the larger K36 and R14 workloads separate.

## K32 browser turn

After `python -B -m deploy.windows.pilot_gates K32` succeeds, use the separate operator and `python -B -m deploy.windows.enrollment --model --trial K32 --check` for the pending request. This checks the previous retirements without contacting the issuer. No service session or authority survives from K25. The operator must verify all readiness and permission conditions before using fresh limited authority.

The approved K32 projection is a single year edit on the F-exclusion thread. The active receiver admits one health request followed by one original proposal under the same correlation and worker. It verifies the input bytes, 400 rendered tokens, annual sampler, typed response, final authority and exactly two receipts. The Mac verifies scoped INR 350 and 180, visibility, the separate T1–T7 replay and all fifteen operations. The browser and database stay on the Mac. Stop and hold on an unknown outcome. Do not infer a successful comparison from a single worker observation or run it twice.
