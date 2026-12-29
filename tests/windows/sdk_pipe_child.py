"""Disposable CPU peer for probe_worker_pipe. No model, device, network, or live startup handshake."""
import asyncio
from importlib.metadata import version
import os
from pathlib import Path
import signal
import sys

from deploy.windows import (context_limit, fixture, guest_memory, runtime_worker as worker, stage_model,
                            stream_probe, token_budget, worker_health)
from deploy.windows.gpu_kit import require


async def exercise(wire):
    require(os.geteuid() == 65534 and {p.name for p in Path("/sys/class/net").iterdir()} == {"lo"}
            and not any(Path(p).exists() for p in ("/dev/dxg", "/dev/nvidia0", "/models/selected",
                                                     "/var/run/docker.sock", "/work/.git"))
            and all(os.statvfs(p).f_flag & os.ST_RDONLY for p in ("/", "/work")), "isolation")
    signal.alarm(150)
    reader = asyncio.StreamReader(limit=worker.MAX_LINE)
    await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer)
    async with asyncio.timeout(45):
        hello = await reader.readline()
        require(hello in (b'{"op":"cpu_fixture"}\n', b'{"op":"cpu_guard"}\n'), "fixture_only")
        review = hello == b'{"op":"cpu_guard"}\n'
    directory = Path("/work/tokenizer")
    require({f.name for f in directory.iterdir()} == set(stage_model.TOKENIZER_FILES)
            and all(version(name) == pin for name, pin in worker.VERSIONS.items()), "tokenizer_scope")
    specs = stage_model.expected_files()
    for name in stage_model.TOKENIZER_FILES:
        stage_model.verify_file(directory / name, specs[name])
    budget = guest_memory.Budget()
    budget.sample()
    tokenizer = token_budget.load_local(directory)
    from vllm.v1.engine.async_llm import AsyncLLM
    from vllm.v1.engine.output_processor import RequestOutputCollector

    reference = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], source=None, population="all_permitted")
    ids = tokenizer.encode(fixture.encode(reference).decode(), add_special_tokens=False)
    require(len(ids) == 65, "control_changed")

    class Events:
        # Bind the SDK's real async iterator to deterministic events only.
        generate = AsyncLLM.generate
        log_requests = False
        is_running = True

        def __init__(self):
            self.counts = []
            self.aborts = []
            self.blocked = None

        def get_num_unfinished_requests(self):
            return int(self.blocked is not None)

        async def check_health(self):
            pass

        async def add_request(self, key, prompt, params, **options):
            self.counts.append(len(prompt["prompt_token_ids"]))
            require(options["reasoning_ended"] is True and params.n == 1 and params.max_tokens == 2048
                    and len(self.counts) <= (6 if review else 4), "fixture_profile")
            queue = RequestOutputCollector(params.output_kind, key)
            if not review and len(self.counts) == 4:
                self.blocked = key
                worker_health.publish(False)  # Signal this single test outage through Docker health.
            else:
                tokens = list(ids)
                if not review and len(self.counts) == 3:
                    tokens.insert(3, tokenizer.pad_token_id)
                stream_probe.process(tokenizer, key, prompt, params, queue, tokens + [tokenizer.eos_token_id])
            return queue

        async def abort(self, key, internal=False):
            require(self.blocked is not None and self.blocked == key, "unexpected_abort")
            self.aborts.append(internal)
            if self.aborts == [True, False]:
                self.blocked = None

    events = Events()
    stub = worker.Worker(events, tokenizer, budget)
    await stub.ready()
    worker.send(wire, {"synthetic": True, "op": "cpu_guard" if review else "cpu_fixture"})
    try:
        await budget.supervise(lambda: worker.loop(stub, reader, wire))
    finally:
        worker_health.publish(False)
    if review:
        require(len(events.counts) == 6 and not events.aborts, "review_counts")
    else:
        # A clean child exit witnesses cancellation inside both the iterator and wrapper.
        require(events.counts == [400, context_limit.CAP, 400, 400] and events.aborts == [True, False], "aborts")
    require(not events.get_num_unfinished_requests() and not stub.active
            and not budget.failed, "unsettled_fixture")


if __name__ == "__main__":
    with os.fdopen(os.dup(1), "wb") as channel:
        os.dup2(2, 1)
        asyncio.run(exercise(channel))
