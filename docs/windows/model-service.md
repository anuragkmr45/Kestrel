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
