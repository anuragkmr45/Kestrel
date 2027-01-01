"""Single-model K21 worker. Offline on private container pipes with no listening sockets."""
import asyncio
from contextlib import aclosing
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from importlib.metadata import version
import math
import os
from pathlib import Path
import re
import sys
from time import monotonic_ns

from . import context_limit, fixture, proposal, stage_model, token_budget

MODEL_DIR = Path("/models/selected")
PIN = stage_model.PIN
VERSIONS = {"vllm": "0.33.0", "transformers": "5.20.2", "torch": "2.14.0+cu130",
            "xgrammar": "0.2.8", "tokenizers": "0.23.3", "jsonschema": "4.26.0"}
NO_EXPORT = {"OTEL_SDK_DISABLED": "true", "OTEL_TRACES_EXPORTER": "none", "OTEL_METRICS_EXPORTER": "none",
             "OTEL_LOGS_EXPORTER": "none"}
IDENTIFIER = re.compile(r"[a-f0-9]{32}")
MAX_LINE = fixture.MAX_BODY + 512
OUT_CAP = 20_480
STATS = ("input_tokens", "output_tokens", "first_ns", "total_ns", "prefill_ns", "decode_ns", "engine_queue_ns")

ANNUAL_MASK = "ed2e1b2f24d238366552f79030e566519aeefa17ff0146816a9ad714c10e7dc5"
PERIODS = (("2024-01-01", "2025-01-01"), ("2025-01-01", "2026-01-01"))

# Internal dispositions only. The HTTP response always remains unavailable.
INVALID = frozenset({"invalid_output", "invalid_period_start", "invalid_period_end",
                     "invalid_population", "invalid_comparison", "invalid_shape"})
PLAN_ERRORS = frozenset({"invalid_plan_shape", "invalid_plan_date", "invalid_plan_metric",
                         "invalid_plan_link", "invalid_plan_edit", "invalid_plan_scope"})


def rejected_fields(content):
    """Classify a rejected year-only object. Never return values or a repaired answer."""
    try:
        value = fixture.decode(content.encode(), 8192)
    except (fixture.Rejected, UnicodeError):
        return "invalid_output"
    if set(value) != set(proposal.SPEC["$defs"]["analysis"]["required"]):
        return "invalid_shape"
    period = value["period"]
    if type(period) is not dict or set(period) != {"start", "end_exclusive"}:
        return "invalid_shape"
    if all(period["start"] != start for start, _ in PERIODS):
        return "invalid_period_start"
    if (period["start"], period["end_exclusive"]) not in PERIODS:
        return "invalid_period_end"
    if value["population"] not in ("all_permitted", "inherit") or value["top_n"] is not None:
        return "invalid_population"
    if value["comparison"] not in ("none", "inherit"):
        return "invalid_comparison"
    return "invalid_output"


def require(ok):
    if not ok:
        raise RuntimeError("unavailable")


def args_for(folder, *, dynamic=False):
    """Construction is also tested CPU-only. Missing local paths must not trigger Hub resolution."""
    folder = Path(folder)
    require(folder.is_absolute() and folder == folder.resolve() and (folder / "config.json").is_file()
            and os.environ.get("HF_HUB_OFFLINE") == "1" and os.environ.get("VLLM_NO_USAGE_STATS") == "1")
    require(all(version(name) == pin for name, pin in VERSIONS.items()))
    from vllm.config import StructuredOutputsConfig
    from vllm.engine.arg_utils import AsyncEngineArgs

    return AsyncEngineArgs(
        model=str(folder), tokenizer=str(folder), served_model_name=[proposal.MODEL],
        trust_remote_code=False, dtype="bfloat16", language_model_only=True,
        enable_mm_embeds=False, enable_prompt_embeds=False, mm_processor_cache_gb=0,
        load_format="safetensors", safetensors_load_strategy="lazy",
        max_model_len=8192, max_num_seqs=1, max_num_active_seqs=1, max_num_queued_reqs=1,
        max_num_queued_tokens=6144, enable_chunked_prefill=True, max_num_batched_tokens=2048,
        gpu_memory_utilization=0.80, tensor_parallel_size=1, seed=0, enforce_eager=True,
        enable_prefix_caching=False, enable_log_requests=False, disable_log_stats=False,
        max_logprobs=0, log_level="ERROR", generation_config="vllm", reasoning_parser="qwen3",
        structured_outputs_config=StructuredOutputsConfig(backend="xgrammar", disable_any_whitespace=dynamic))


def check_profile(config, dtype):
    """Enforce effective vLLM settings before allocating model weights and again before readiness."""
    model, schedule = config.model_config, config.scheduler_config
    media = model.multimodal_config
    # The fixed-score device check exercises only this single-row filter path.
    require(config.use_v2_model_runner is True and config.speculative_config is None
            and config.watermark_config is None and not model.logits_processors
            and not model.enable_trace_replay and not model.return_sampling_mask)
    require(config.device_config.device_type == "cuda" and model.dtype == dtype
            and model.hf_config.model_type == "qwen3_5" and model.max_model_len == 8192
            and model.trust_remote_code is False and model.enforce_eager is True
            and config.load_config.load_format == "safetensors"
            and config.parallel_config.tensor_parallel_size == config.parallel_config.world_size == 1
            and config.cache_config.gpu_memory_utilization == 0.80
            and config.cache_config.enable_prefix_caching is False)
    require(model.supports_multimodal_inputs is False and model.enable_prompt_embeds is False
            and media is not None and media.language_model_only is True and media.enable_mm_embeds is False
            and media.mm_processor_cache_gb == 0 and media.get_limit_per_prompt("image") == 0
            and media.get_limit_per_prompt("video") == 0)
    require(schedule.max_num_seqs == schedule.max_num_active_seqs == schedule.max_num_queued_reqs == 1
            and schedule.max_num_queued_tokens == 6144 and schedule.max_num_batched_tokens == 2048
            and schedule.enable_chunked_prefill is True and config.structured_outputs_config.backend == "xgrammar"
            and config.structured_outputs_config.reasoning_parser == "qwen3"
            and config.observability_config.otlp_traces_endpoint is None)


def check_codec(envs):
    require(not envs.VLLM_ALLOW_INSECURE_SERIALIZATION and not envs.VLLM_DISABLE_REQUEST_ID_RANDOMIZATION)


def resolve_profile(args):
    import torch
    from vllm import envs
    from vllm.usage.usage_lib import UsageContext

    check_codec(envs)
    require(args.enable_log_requests is False and args.disable_log_stats is False)
    config = args.create_engine_config(UsageContext.ENGINE_CONTEXT)
    check_profile(config, torch.bfloat16)
    check_telemetry(os.environ, sys.modules)
    return config


def sampler_schema(job):
    """Intersect the reviewed decoder with the legal annual edits, independently of intent.

    Keep both intervals for every eligible input. Never condition on the target,
    text, old year, language, sequence position or previously observed outputs.
    The renderer and final validator continue to use the original job schema.
    """
    spec = deepcopy(job.schema)
    if not proposal.year_only(job.context):
        return spec
    require(fixture.encode(spec) == fixture.encode(proposal.guided(job.context)))
    fields = spec["properties"]
    original = fields["period"]
    fields["period"] = {"anyOf": [
        dict(original, properties={"start": {"const": start}, "end_exclusive": {"const": end}})
        for start, end in PERIODS
    ]}
    fields["population"] = {"enum": ["inherit", "all_permitted"]}
    fields["comparison"] = {"enum": ["none", "inherit"]}
    fields["top_n"] = {"enum": [None]}
    require(sha256(fixture.encode(spec)).hexdigest() == ANNUAL_MASK)
    return spec


def sampling(job, *, dynamic=False):
    from vllm.sampling_params import RequestOutputKind, SamplingParams, StructuredOutputsParams

    # The pinned text config includes padding as an additional stop. Only the
    # chat terminator may finish an answer under token_budget.check_decoding.
    if dynamic:
        from . import dynamic_plan
        spec = dynamic_plan.sampler(job)
    else:
        spec = sampler_schema(job)
    return SamplingParams(n=1, temperature=0, max_tokens=job.output, seed=0,
                          bad_words=[token_budget.PAD],
                          output_kind=RequestOutputKind.CUMULATIVE,
                          structured_outputs=StructuredOutputsParams(json=spec))


def check_exclusion(params, tokenizer):
    """Check processed SDK parameters. Only padding is excluded, never the chat stop."""
    pad, eos = token_budget.check_stops(tokenizer)
    require(params.bad_words_token_ids == [[pad]] and params.all_stop_token_ids == {pad, eos}
            and params.eos_token_id == eos and params.ignore_eos is False)


def engine_input(job):
    """Typed vLLM TokensInput. Keep the independently rendered reference outside engine ownership."""
    return {"type": "token", "prompt_token_ids": list(job.ids)}


def delta_ns(end, start):
    if not all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in (end, start)):
        return None
    return round((end - start) * 1e9) if 0 < end - start < 120 else None


def stats_valid(stats):
    require(type(stats) is dict and set(stats) == set(STATS))
    for key in STATS:
        item = stats[key]
        if key in ("prefill_ns", "decode_ns", "engine_queue_ns") and item is None:
            continue
        require(type(item) is int and 0 < item <= 120 * 10**9)
    require(stats["first_ns"] <= stats["total_ns"])
    token_budget.enforce_count(stats["input_tokens"], stats["output_tokens"])
    return stats


@dataclass(frozen=True, slots=True, repr=False)
class Completion:
    text: str
    token_ids: tuple[int, ...]
    finish_reason: str | None


def engine_times(m, count):
    """Read the final SDK metrics before returning control to the stream."""
    times = dict(engine_queue_ns=None, prefill_ns=None, decode_ns=None)
    if m is not None:
        require(m.is_corrupted is False and type(m.num_preemptions) is int and m.num_preemptions >= 0
                and type(m.num_generation_tokens) is int and m.num_generation_tokens == count)
        if not m.num_preemptions:
            times.update(engine_queue_ns=delta_ns(m.scheduled_ts, m.queued_ts),
                         prefill_ns=delta_ns(m.first_token_ts, m.scheduled_ts),
                         decode_ns=delta_ns(m.last_token_ts, m.first_token_ts))
    return times


async def collect(stream, job, key, start, *, on_first=None):
    """Consume cumulative output privately. No partial text or reasoning crosses this boundary."""
    first = None
    tokens = ()
    final = None
    increments = 0
    async with aclosing(stream):
        async for step in stream:
            increments += 1
            require(increments <= job.output + 4 and final is None and type(step.finished) is bool
                    and step.request_id == key
                    and step.prompt_token_ids == job.ids and len(step.outputs) == 1)
            output = step.outputs[0]
            require(type(output.index) is int and output.index == 0
                    and len(tokens) <= len(output.token_ids) <= job.output
                    and type(output.text) is str and len(output.text) <= 8192)
            # A cumulative output can coalesce steps, but it cannot rewrite an earlier token.
            current = tuple(output.token_ids)
            require(current[:len(tokens)] == tokens
                    and all(type(v) is int and 0 <= v < 2**31 for v in current[len(tokens):]))
            tokens = current
            if first is None and tokens:
                first = monotonic_ns()
                if on_first is not None:
                    require(first > start and all(type(v) is int for v in step.prompt_token_ids))
                    on_first(dict(id=key, status="first_token", input_tokens=len(job.ids), first_ns=first - start))
            if step.finished:
                # The SDK may reuse objects during the final iteration or aclose().
                # Freeze data before either can run. Check the full type sequence once.
                require(all(type(v) is int for v in step.prompt_token_ids)
                        and all(type(v) is int for v in tokens)
                        and (output.finish_reason is None or type(output.finish_reason) is str))
                final = Completion(output.text, tokens, output.finish_reason)
                timing = engine_times(step.metrics, len(tokens))
    end = monotonic_ns()
    require(first is not None and final is not None)
    details = {"input_tokens": len(job.ids), "output_tokens": len(tokens), "first_ns": first - start,
               "total_ns": end - start, **timing}
    return final, stats_valid(details)


class Worker:
    """No pending request queue. The Windows gateway handles admission and cancellation."""
    def __init__(self, engine, tokenizer, budget):
        self.engine = engine
        self.tokenizer = tokenizer
        self.budget = budget
        self.active = False

    async def ready(self):
        require(not self.active and self.engine.is_running and not self.engine.get_num_unfinished_requests())
        async with asyncio.timeout(3):
            await self.engine.check_health()
        memory = self.budget.sample()
        if os.environ.get("KESTREL_HEALTH") == "1":
            from .worker_health import publish
            publish(True)
        return memory

    async def interrupt(self, key, payload):
        """K24 only. Close the actual SDK stream while the exact request is unfinished.

        The pinned AsyncLLM iterator aborts its internal request on GeneratorExit.
        This is evidence of a local cancellation, never independent proof of retirement.
        """
        require(not self.active and type(key) is str and IDENTIFIER.fullmatch(key))
        context_limit.control(payload)
        await self.ready()
        job = proposal.prepare(self.tokenizer, payload)
        require(len(job.ids) == 400 and job.output == 2048)
        params = sampling(job)
        self.active = True
        try:
            start = monotonic_ns()
            stream = self.engine.generate(engine_input(job), params, key, reasoning_ended=True)
            async with aclosing(stream):
                step = await anext(stream)
                require(step.request_id == key and step.finished is False and step.prompt_token_ids == job.ids
                        and all(type(i) is int for i in step.prompt_token_ids) and len(step.outputs) == 1)
                sample = step.outputs[0]
                pending = self.engine.get_num_unfinished_requests()
                require(type(sample.index) is int and sample.index == 0 and sample.finish_reason is None
                        and 0 < len(sample.token_ids) < job.output
                        and all(type(i) is int and 0 <= i < 2**31 for i in sample.token_ids)
                        and self.engine.is_running and type(pending) is int and pending == 1)
                first = monotonic_ns()
        finally:
            self.active = False
        # No text, partial token IDs or inferred completion cross the private pipe.
        await self.ready()
        return dict(id=key, status="interrupted", input_tokens=len(job.ids),
                    first_ns=first - start, settled_ns=monotonic_ns() - start)

    async def generate(self, key, payload, *, boundary=False, dynamic=False, on_first=None):
        require(not self.active and type(key) is str and IDENTIFIER.fullmatch(key))
        require(not (dynamic and boundary) and (on_first is None or dynamic and callable(on_first)))
        await self.ready()
        try:
            if dynamic:
                from . import dynamic_plan
                job = dynamic_plan.prepare(self.tokenizer, payload)
            else:
                proposal.servable(payload)
                if boundary:
                    job, _, _ = context_limit.boundary(self.tokenizer, payload)
                else:
                    job = proposal.prepare(self.tokenizer, payload)
        except fixture.Rejected as error:
            return {"id": key, "status": "unsupported" if error.status == 503 else "invalid_input"}
        params = sampling(job, dynamic=True) if dynamic else sampling(job)
        self.active = True
        try:
            start = monotonic_ns()
            stream = self.engine.generate(engine_input(job), params, key, reasoning_ended=True)
            output, stats = await collect(stream, job, key, start, on_first=on_first)
        except BaseException:
            # Local cancellation acknowledgement is not proof of retirement on the device.
            # The supervisor also withdraws the route and requires process exit.
            async with asyncio.timeout(3):
                await self.engine.abort(key)
            raise
        finally:
            self.active = False
        await self.ready()
        try:
            token_budget.check_decoding(self.tokenizer, output.text, output.token_ids)
            if dynamic:
                value = dynamic_plan.validate_output(job, self.tokenizer, output.text,
                                                     len(output.token_ids), output.finish_reason)
                response = dynamic_plan.completion(key, value, stats)
                dynamic_plan.verify(payload, response, stats)
                return {"id": key, "status": "ok", "stats": stats, "completion": response}
            try:
                value = proposal.validate_output(job, self.tokenizer, output.text,
                                                 len(output.token_ids), output.finish_reason)
            except fixture.Rejected as error:
                if (error.code == "invalid_fields" and output.finish_reason == "stop"
                        and type(output.text) is str and len(output.text) <= 8192):
                    return {"id": key, "status": rejected_fields(output.text), "stats": stats}
                raise
            response = proposal.completion(key, value)
            proposal.require(proposal.approved(payload, response) is True)
        except fixture.Rejected as error:
            # A bounded diagnostic class only. Never send rejected text, aliases or exception details.
            reason = error.code if dynamic and error.code in PLAN_ERRORS else "invalid_output"
            return {"id": key, "status": reason, "stats": stats}
        return {"id": key, "status": "ok", "stats": stats, "completion": response}


def check_telemetry(env, modules):
    require({k: v for k, v in env.items() if k.startswith("OTEL_")} == NO_EXPORT)
    require(not any(k.startswith("opentelemetry.exporter.otlp.common") for k in modules))


def load(budget, *, challenger=False, dynamic=False):
    from . import guest_isolation

    check_telemetry(os.environ, sys.modules)
    guest_isolation.verify()
    require(type(dynamic) is bool and not (dynamic and challenger))
    require(os.name == "posix" and os.geteuid() == 65534 and Path("/dev/dxg").is_char_device())
    budget.sample()
    cache = Path("/run/kestrel-cache")
    require(os.environ.get("TRITON_CACHE_DIR") == str(cache / "triton")
            and os.environ.get("TORCHINDUCTOR_CACHE_DIR") == str(cache / "torch"))
    require({p.name for p in Path("/sys/class/net").iterdir()} == {"lo"})
    if challenger:
        from . import challenger_profile
        files = challenger_profile.expected_files()
    else:
        files = stage_model.expected_files()
    require({p.name for p in MODEL_DIR.iterdir()} == set(files))
    for name, spec in files.items():
        stage_model.verify_file(MODEL_DIR / name, spec)
        budget.sample()
    tokenizer = token_budget.load_local(MODEL_DIR)
    if challenger:
        challenger_profile.validate_snapshot(MODEL_DIR)
    from vllm.v1.engine.async_llm import AsyncLLM
    import torch

    require(torch.cuda.device_count() == 1 and torch.cuda.get_device_capability() == (8, 9)
            and torch.cuda.is_bf16_supported(including_emulation=False))
    free, total = torch.cuda.mem_get_info()
    require(free > total * 0.85)
    budget.sample()
    config = (challenger_profile.resolve(MODEL_DIR) if challenger
              else resolve_profile(args_for(MODEL_DIR, dynamic=dynamic)))
    if dynamic:
        require(config.structured_outputs_config.disable_any_whitespace is True)
    budget.sample()
    engine = AsyncLLM.from_vllm_config(config, enable_log_requests=False, disable_log_stats=False)
    try:
        check_telemetry(os.environ, sys.modules)
        check_profile(engine.vllm_config, torch.bfloat16)
        if dynamic:
            require(engine.vllm_config.structured_outputs_config.disable_any_whitespace is True)
        if challenger:
            challenger_profile.verify_engine(engine.vllm_config)
        live = engine.get_tokenizer()
        require(live.get_vocab() == tokenizer.get_vocab()
                and token_budget.check_stops(live) == token_budget.check_stops(tokenizer))
        return Worker(engine, tokenizer, budget)
    except BaseException:
        engine.shutdown(timeout=15)
        raise


def send(wire, value):
    packet = fixture.encode(value) + b"\n"
    require(len(packet) <= OUT_CAP)
    wire.write(packet)
    wire.flush()


async def loop(worker, reader, wire, *, trial=None, dynamic=False):
    """EOF during generation or a second concurrent command cancels and retires the worker."""
    require(not dynamic or trial is None)
    revision = PIN["revision"] if trial is None else trial.REVISION
    series = None if trial is None else trial.Series()
    incoming = asyncio.create_task(reader.readline())
    job = None
    try:
        while raw := await incoming:
            require(len(raw) <= MAX_LINE and raw.endswith(b"\n"))
            packet = fixture.decode(raw, MAX_LINE)
            incoming = asyncio.create_task(reader.readline())
            key = packet.get("id")
            require(type(key) is str and IDENTIFIER.fullmatch(key))
            if set(packet) == {"op", "id"} and packet["op"] == "health":
                memory = await worker.ready()
                send(wire, {"id": key, "status": "ready", "revision": revision, "memory": memory})
                continue
            require(set(packet) == {"op", "id", "payload"})
            if series is not None:
                series.claim(packet["op"], packet["payload"])
            if dynamic:
                require(packet["op"] in ("plan", "observed_plan"))
                # Only the resident supervisor requests progress on its private pipe.
                kw = {"on_first": lambda event: send(wire, event)} if packet["op"] == "observed_plan" else {}
                job = asyncio.create_task(worker.generate(key, packet["payload"], dynamic=True, **kw))
            elif packet["op"] == "interrupt":
                job = asyncio.create_task(worker.interrupt(key, packet["payload"]))
            else:
                require(packet["op"] in ("generate", "boundary"))
                job = asyncio.create_task(worker.generate(key, packet["payload"], boundary=packet["op"] == "boundary"))
            done, _ = await asyncio.wait((job, incoming), return_when=asyncio.FIRST_COMPLETED)
            if incoming in done:
                return
            reply = job.result()
            if trial is not None and reply["status"] == "ok":
                # The internal benchmark wire must identify the model that produced the proposal.
                reply["completion"]["model"] = trial.NAME
            send(wire, reply)
            job = None
            if packet["op"] == "interrupt":
                # Expire this worker without processing another packet. Let the host
                # withdraw its listener and drain before closing the process.
                require(not await asyncio.wait_for(incoming, 5))
                return
    finally:
        for task in (incoming, job):
            if task and not task.done():
                task.cancel()
        await asyncio.gather(*(task for task in (incoming, job) if task), return_exceptions=True)


async def main(wire):
    from .guest_memory import Budget
    reader = asyncio.StreamReader(limit=MAX_LINE)
    await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader),
                                                        sys.stdin.buffer)
    # The host only sends this after checking the committed prerequisites and the media.
    async with asyncio.timeout(60):
        command = await reader.readline()
    trial = None
    dynamic = command == b'{"op":"dynamic"}\n'
    require(dynamic == Path(__file__).with_name("dynamic_plan.py").is_file())
    if dynamic:
        from . import dynamic_plan
        require(dynamic_plan.policy_digest() == dynamic_plan.MASK)
    elif command == b'{"op":"k26"}\n':
        # Only the gated offline benchmark stages this module and the separate file pins.
        from . import challenger_profile as trial
    else:
        require(command == b'{"op":"start"}\n')
    start = monotonic_ns()
    worker = load(Budget(), challenger=True) if trial else load(Budget(), dynamic=dynamic)
    try:
        await worker.ready()
        send(wire, {**({"mask": dynamic_plan.MASK} if dynamic else {}),
                    "status": "ready", "model": trial.NAME if trial else proposal.MODEL,
                    "revision": trial.REVISION if trial else PIN["revision"],
                    "vllm": version("vllm"), "load_ns": monotonic_ns() - start})
        await worker.budget.supervise(lambda: loop(worker, reader, wire, trial=trial, dynamic=dynamic))
    finally:
        try:
            if os.environ.get("KESTREL_HEALTH") == "1":
                from .worker_health import publish
                publish(False)
        finally:
            worker.engine.shutdown(timeout=15)


if __name__ == "__main__":
    # Reserve the original pipe for allowlisted replies. Drop library output at the host.
    channel = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    try:
        asyncio.run(main(channel))
    except BaseException:
        sys.exit(1)
    finally:
        channel.close()
