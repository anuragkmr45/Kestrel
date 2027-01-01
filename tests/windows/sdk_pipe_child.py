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
        modes = {"cpu_fixture": 4, "cpu_guard": 6, "cpu_eof": 2, "cpu_stop": 2, "cpu_recovered": 1,
                 "cpu_positive": 10, "cpu_wave": 36, "cpu_series": 800, "cpu_interrupted": 1}
        accepted = {fixture.encode({"op": mode}) + b"\n": mode for mode in modes}
        require(hello in accepted, "fixture_only")
        mode = accepted[hello]
        stalled = mode in ("cpu_eof", "cpu_stop", "cpu_fixture", "cpu_interrupted")
        if mode == "cpu_stop":
            # This disposable PID 1 must exit on the targeted Docker stop. An OOM kill is not evidence.
            signal.signal(signal.SIGTERM, lambda number, _: os._exit(128 + number))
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
                    and len(self.counts) <= modes[mode], "fixture_profile")
            queue = RequestOutputCollector(params.output_kind, key)
            if stalled and len(self.counts) == modes[mode]:
                self.blocked = key
                worker_health.publish(False)  # Signal this single test outage through Docker health.
            else:
                tokens = list(self.echo if mode == "cpu_positive" else ids)
                if mode == "cpu_fixture" and len(self.counts) == 3:
                    tokens.insert(3, tokenizer.pad_token_id)
                stream_probe.process(tokenizer, key, prompt, params, queue, tokens + [tokenizer.eos_token_id])
            return queue

        async def abort(self, key, internal=False):
            require(self.blocked is not None and self.blocked == key, "unexpected_abort")
            self.aborts.append(internal)
            if self.aborts == [True, False]:
                self.blocked = None

    events = Events()
    if mode == "cpu_positive":
        from hashlib import sha256
        from deploy.windows import period_cases, positive_cases, proposal

        digest = sha256()

        class EchoYear(worker.Worker):
            """Simulate only the year written in the current input. No reference or setup data."""
            async def generate(self, key, payload, *, boundary=False):
                require(not boundary, "ordinary_input")
                digest.update(fixture.encode(payload) + b"\n")
                current = proposal.servable(payload)
                year = positive_cases.year(current["request"])
                output = dict(reference, period=period_cases.calendar(year))
                self.engine.echo = tokenizer.encode(fixture.encode(output).decode(), add_special_tokens=False)
                return await super().generate(key, payload)

        stub = EchoYear(events, tokenizer, budget)
    else:
        stub = worker.Worker(events, tokenizer, budget)
    await stub.ready()
    worker.send(wire, {"synthetic": True, "op": mode})
    try:
        await budget.supervise(lambda: worker.loop(stub, reader, wire))
    finally:
        worker_health.publish(False)
    if mode == "cpu_positive":
        require(tuple(events.counts) == positive_cases.RENDERED and digest.hexdigest() == positive_cases.REQUESTS
                and not events.aborts, "positive_sequence")
    elif mode == "cpu_interrupted":
        from deploy.windows import positive_cases
        require(events.counts == [positive_cases.RENDERED[0]] and events.aborts == [True, False],
                "first_position_abort")
    elif mode == "cpu_guard":
        require(len(events.counts) == 6 and not events.aborts, "review_counts")
    elif mode == "cpu_fixture":
        # A clean child exit witnesses cancellation inside both the iterator and wrapper.
        require(events.counts == [400, context_limit.CAP, 400, 400] and events.aborts == [True, False], "aborts")
    elif mode == "cpu_recovered":
        require(events.counts == [400] and not events.aborts, "fresh_probe")
    elif mode in ("cpu_wave", "cpu_series"):
        require(events.counts == [400] * modes[mode] and not events.aborts, "wave_inputs")
    else:
        require(mode == "cpu_eof" and events.counts in ([400, 420], [400, 470])
                and events.aborts == [True, False], "drain")
    require(not events.get_num_unfinished_requests() and not stub.active
            and not budget.failed, "unsettled_fixture")


if __name__ == "__main__":
    with os.fdopen(os.dup(1), "wb") as channel:
        os.dup2(2, 1)
        asyncio.run(exercise(channel))
