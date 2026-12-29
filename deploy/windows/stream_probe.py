"""CPU-only SDK contract check. No AsyncLLM instance, model weights, network, GPU or performance claims."""
import asyncio
from pathlib import Path

from . import context_limit, fixture, proposal, qualification_case, runtime_worker
from .gpu_kit import require


def report(row):
    expected = dict(fixture_tokens=400, boundary_tokens=6144, completion_tokens=65,
                    valid=2, invalid=2, protocol_failures=3, cancelled=1)
    require(type(row) is dict and all(type(v) is int for v in row.values()) and row == expected,
            "stream_report")
    return row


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
            return 0

        async def check_health(self):
            pass

        async def abort(self, request_id, internal=False):
            require(request_id == key, "unexpected_abort")
            self.aborted.append(internal)

        async def add_request(self, request_id, prompt, sampling, **options):
            self.calls += 1
            job = full if self.mode == "combined" else short
            require(request_id == key and prompt == tokens_input(job.ids) and prompt["prompt_token_ids"] is not job.ids
                    and options["reasoning_ended"] is True and sampling.n == 1
                    and sampling.output_kind == RequestOutputKind.CUMULATIVE
                    and sampling.max_tokens == job.output and sampling.structured_outputs.json == job.schema,
                    "sdk_input")
            collector = RequestOutputCollector(sampling.output_kind, key)
            timing = RequestStateStats(queued_ts=1.0, scheduled_ts=1.25, first_token_ts=1.5,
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
            if self.mode != "cancelled":
                tokens = list(ids)
                if self.mode == "rewrite":
                    tokens[0] += 1
                final = packet(tokens, "{}" if self.mode == "bad_shape" else text,
                               "length" if self.mode == "truncated" else "stop")
                if self.mode == "combined":
                    collector.put(final)
                else:
                    asyncio.get_running_loop().call_soon(collector.put, final)
            return collector

    results = dict(fixture_tokens=len(short.ids), boundary_tokens=len(full.ids), completion_tokens=len(ids),
                   valid=0, invalid=0, protocol_failures=0, cancelled=0)
    for mode in ("split", "combined", "truncated", "bad_shape", "changed_input", "rewrite", "corrupted", "cancelled"):
        source = Synthetic(mode)
        worker = runtime_worker.Worker(source, tokenizer, source)
        task = asyncio.create_task(worker.generate(key, control, boundary=mode == "combined"))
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
            require(mode in ("changed_input", "rewrite", "corrupted") and str(error) == "unavailable"
                    and False in source.aborted, "protocol_failure")
            results["protocol_failures"] += 1
        else:
            require(not source.aborted and reply["id"] == key, "unexpected_abort")
            stats = reply["stats"]
            require(stats["input_tokens"] == (len(full.ids) if mode == "combined" else len(short.ids))
                    and stats["output_tokens"] == len(ids) and all(stats[k] == 250_000_000
                    for k in ("engine_queue_ns", "prefill_ns", "decode_ns")), "time_accounting")
            if mode in ("split", "combined"):
                require(reply["status"] == "ok" and qualification_case.assess(
                    proposal.verify(control, reply["completion"])), "stream_validation")
                results["valid"] += 1
            else:
                require(mode in ("truncated", "bad_shape") and reply["status"] == "invalid_output"
                        and "completion" not in reply, "invalid_visible")
                results["invalid"] += 1
        require(source.calls == 1 and not worker.active, "dispatch_count")
    return report(results)
