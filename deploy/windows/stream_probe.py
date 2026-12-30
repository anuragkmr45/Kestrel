"""CPU-only SDK contract check. No AsyncLLM instance, model weights, network, GPU or performance claims."""
import asyncio
from pathlib import Path
from time import monotonic

from . import context_limit, fixture, proposal, qualification_case, runtime_worker
from .gpu_kit import require


def report(row):
    expected = dict(fixture_tokens=400, boundary_tokens=6144, completion_tokens=65,
                    valid=3, invalid=6, protocol_failures=4, cancelled=1,
                    processed=4, stopped_tokens=66, interrupted=1)
    require(type(row) is dict and all(type(v) is int for v in row.values()) and row == expected,
            "stream_report")
    return row


def process(tokenizer, key, prompt, sampling, collector, ids):
    """Feed deterministic token events through the pinned SDK. No engine instance or logits."""
    from vllm.v1.engine import (EngineCoreEvent, EngineCoreEventType, EngineCoreOutput,
                                EngineCoreRequest, FinishReason)
    from vllm.v1.engine.output_processor import OutputProcessor
    from vllm.v1.metrics.stats import IterationStats

    core = EngineCoreRequest(request_id=key + "-internal", external_req_id=key,
                             prompt_token_ids=prompt["prompt_token_ids"], mm_features=None,
                             sampling_params=sampling, pooling_params=None, arrival_time=monotonic(),
                             lora_request=None, cache_salt=None, data_parallel_rank=None, reasoning_ended=True)
    processor = OutputProcessor(tokenizer, log_stats=True)
    processor.add_request(core, None, queue=collector)
    require(processor.get_num_unfinished_requests() == 1, "missing_core_request")
    events = [EngineCoreEvent(EngineCoreEventType.QUEUED, 1.0),
              EngineCoreEvent(EngineCoreEventType.SCHEDULED, 1.25)]
    for index, tokens in enumerate((ids[:1], ids[1:])):
        packet = EngineCoreOutput(request_id=core.request_id, new_token_ids=tokens,
                                  events=None if index else events,
                                  finish_reason=FinishReason.STOP if index else None)
        result = processor.process_outputs([packet], 1.5 + index * 0.25, IterationStats())
        require(not result.reqs_to_abort and not result.request_outputs, "unexpected_core_output")
    require(not processor.get_num_unfinished_requests() and not processor.get_num_queued_tokens(),
            "unsettled_core_output")


async def measure(tokenizer, control):
    from vllm.inputs import tokens_input
    from vllm.outputs import CompletionOutput, RequestOutput
    from vllm.sampling_params import RequestOutputKind
    from vllm.v1.engine.async_llm import AsyncLLM
    from vllm.v1.engine.output_processor import RequestOutputCollector
    from vllm.v1.metrics.stats import RequestStateStats

    require(not Path("/models/selected").exists(), "unexpected_model")
    short = proposal.prepare(tokenizer, control)
    full, _, _ = context_limit.boundary(tokenizer, control)
    reference = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], source=None, population="all_permitted")
    text = fixture.encode(reference).decode()
    ids = tokenizer.encode(text, add_special_tokens=False)
    eos = [tokenizer.eos_token_id]
    processed = {"sdk_stop": ids + eos, "sdk_malformed": ids[:-1] + eos,
                 "sdk_pad": ids + [tokenizer.pad_token_id],
                 "sdk_hidden": ids[:3] + [tokenizer.pad_token_id] + ids[3:] + eos}
    key = "b" * 32

    class Synthetic:
        # Exercise the installed SDK's real async iterator against a fixed in-memory queue.
        # Never construct an engine or connect to a generation backend.
        generate = AsyncLLM.generate
        is_running = True
        log_requests = False

        def __init__(self, mode):
            self.mode = mode
            self.calls = 0
            self.aborted = []
            self.started = asyncio.Event()

        def sample(self):
            return {}

        def get_num_unfinished_requests(self):
            return int(self.mode == "interrupt" and self.started.is_set() and not self.aborted)

        async def check_health(self):
            pass

        async def abort(self, request_id, internal=False):
            require(request_id == key, "unexpected_abort")
            self.aborted.append(internal)

        async def add_request(self, request_id, prompt, sampling, **options):
            self.calls += 1
            job = full if self.mode in ("combined", "sdk_stop") else short
            require(request_id == key and prompt == tokens_input(job.ids) and prompt["prompt_token_ids"] is not job.ids
                    and options["reasoning_ended"] is True and sampling.n == 1
                    and sampling.output_kind == RequestOutputKind.CUMULATIVE
                    and sampling.bad_words == [tokenizer.pad_token]
                    and sampling.max_tokens == job.output and sampling.structured_outputs.json == runtime_worker.sampler_schema(job),
                    "sdk_input")
            collector = RequestOutputCollector(sampling.output_kind, key)
            if self.mode in processed:
                process(tokenizer, key, prompt, sampling, collector, processed[self.mode])
                return collector
            timing = RequestStateStats(queued_ts=1.0, scheduled_ts=1.25, first_token_ts=1.5,
                                       num_generation_tokens=len(ids) + int(self.mode == "wrong_count"),
                                       last_token_ts=1.75, is_corrupted=self.mode == "corrupted")

            def packet(tokens, content, finish=None):
                item = CompletionOutput(index=0, text=content, token_ids=tokens,
                                        cumulative_logprob=None, logprobs=None, finish_reason=finish)
                inputs = prompt["prompt_token_ids"]
                if self.mode == "changed_input":
                    inputs = inputs[1:]
                return RequestOutput(request_id=key, prompt=None, prompt_token_ids=inputs,
                                     prompt_logprobs=None, outputs=[item], finished=finish is not None,
                                     metrics=timing)

            collector.put(packet(ids[:1], tokenizer.decode(ids[:1])))
            self.started.set()
            if self.mode not in ("cancelled", "interrupt"):
                tokens = list(ids)
                if self.mode == "rewrite":
                    tokens[0] += 1
                if self.mode == "wrong_tokens":
                    tokens[-1] = tokens[0]
                final = packet(tokens, "{}" if self.mode == "bad_shape" else text,
                               "length" if self.mode == "truncated" else "stop")
                if self.mode == "combined":
                    collector.put(final)
                else:
                    asyncio.get_running_loop().call_soon(collector.put, final)
            return collector

    results = dict(fixture_tokens=len(short.ids), boundary_tokens=len(full.ids), completion_tokens=len(ids),
                   valid=0, invalid=0, protocol_failures=0, cancelled=0, processed=0, stopped_tokens=0)
    for mode in ("split", "combined", "truncated", "bad_shape", "changed_input", "rewrite",
                 "corrupted", "cancelled", "wrong_tokens", "wrong_count", *processed):
        source = Synthetic(mode)
        worker = runtime_worker.Worker(source, tokenizer, source)
        boundary = mode in ("combined", "sdk_stop")
        task = asyncio.create_task(worker.generate(key, control, boundary=boundary))
        if mode == "cancelled":
            await asyncio.wait_for(source.started.wait(), 3)
            task.cancel()
        try:
            reply = await task
        except asyncio.CancelledError:
            require(mode == "cancelled" and task.cancelled() and True in source.aborted
                    and False in source.aborted, "cancellation")
            results["cancelled"] += 1
        except RuntimeError as error:
            require(mode in ("changed_input", "rewrite", "corrupted", "wrong_count") and str(error) == "unavailable"
                    and False in source.aborted, "protocol_failure")
            results["protocol_failures"] += 1
        else:
            require(not source.aborted and reply["id"] == key, "unexpected_abort")
            stats = reply["stats"]
            require(stats["input_tokens"] == (len(full.ids) if boundary else len(short.ids))
                    and stats["output_tokens"] == len(processed.get(mode, ids)) and all(stats[k] == 250_000_000
                    for k in ("engine_queue_ns", "prefill_ns", "decode_ns")), "time_accounting")
            if mode in processed:
                results["processed"] += 1
            if mode == "sdk_stop":
                results["stopped_tokens"] = stats["output_tokens"]
            if mode in ("split", "combined", "sdk_stop"):
                require(reply["status"] == "ok" and qualification_case.assess(
                    proposal.verify(control, reply["completion"])), "stream_validation")
                results["valid"] += 1
            else:
                require(mode in ("truncated", "bad_shape", "sdk_malformed", "sdk_hidden", "sdk_pad", "wrong_tokens")
                        and reply["status"] == "invalid_output"
                        and "completion" not in reply, "invalid_visible")
                results["invalid"] += 1
        require(source.calls == 1 and not worker.active, "dispatch_count")
    source = Synthetic("interrupt")
    worker = runtime_worker.Worker(source, tokenizer, source)
    reply = await asyncio.wait_for(worker.interrupt(key, control), 3)
    require(set(reply) == {"id", "status", "first_ns", "settled_ns", "input_tokens"}
            and reply["id"] == key and reply["status"] == "interrupted" and reply["input_tokens"] == 400
            and 0 < reply["first_ns"] <= reply["settled_ns"] and source.aborted == [True]
            and source.calls == 1 and not worker.active and not source.get_num_unfinished_requests(),
            "unconfirmed_interrupt")
    results["interrupted"] = 1
    return report(results)
