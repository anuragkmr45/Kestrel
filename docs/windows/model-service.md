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
