"""Replay fixed proposal tokens through the installed scheduler and CUDA grammar filter. No sampling."""
import os
import sys
from time import monotonic, monotonic_ns, sleep
from types import SimpleNamespace

from . import fixture, runtime_worker as worker
from .runtime_worker import require

VOCAB = 248_320
STEPS = 66
EXPECTED = dict(backend="xgrammar", device="cuda", vocab=VOCAB, steps=STEPS, scores=VOCAB * STEPS,
                early_stop_denials=STEPS - 1, raw_pad_allowed=1, pad_denials=STEPS,
                stop=True, weights=False, engine_started=False)
MEASUREMENTS = {"peak_allocated_bytes", "free_mib", "total_mib", "operation_ns"}


def validate(row):
    require(type(row) is dict and row.keys() == EXPECTED.keys() | MEASUREMENTS)
    require(all(type(row[k]) is type(v) and row[k] == v for k, v in EXPECTED.items()))
    require(all(type(row[k]) is int and row[k] > 0 for k in MEASUREMENTS))
    require(row["total_mib"] >= row["free_mib"] > row["total_mib"] * .85
            and row["operation_ns"] <= 60 * 10**9
            and VOCAB * 4 <= row["peak_allocated_bytes"] <= 32 * 2**20)
    return row


def check_position(allowed, index, token, eos, pad):
    """Ignore neither premature stops nor a permissive reasoning prefix."""
    final = index == STEPS - 1
    require(0 <= index < STEPS and len(allowed) == VOCAB and eos != pad and 0 <= token < VOCAB
            and 0 <= pad < VOCAB and 0 <= eos < VOCAB and allowed[token] and not allowed[pad]
            and bool(allowed[eos]) == final and (token == eos) == final)


def replay(manager, request, tokens, eos, pad):
    import numpy as np
    import torch
    from vllm.v1.core.sched.output import GrammarOutput
    from vllm.v1.sample.sampler import Sampler
    from vllm.v1.structured_output.utils import apply_grammar_bitmask

    manager.grammar_init(request)
    deadline = monotonic() + 20
    state = request.structured_output_request
    while not state.is_grammar_ready:
        require(monotonic() < deadline)
        sleep(.01)
    grammar = state.grammar
    require(manager.backend_name == "xgrammar" and not isinstance(grammar, Exception)
            and grammar is not None and len(tokens) == STEPS and request.num_output_tokens == 0)
    key = request.request_id
    scheduler = SimpleNamespace(scheduled_spec_decode_tokens={})
    batch = SimpleNamespace(req_ids=[key])
    excluded = request.sampling_params.bad_words_token_ids
    history = []
    metadata = SimpleNamespace(bad_words_token_ids={0: excluded}, output_token_ids=[history],
                               no_penalties=True, allowed_token_ids_mask=None,
                               logitsprocs=SimpleNamespace(non_argmax_invariant=[]),
                               thinking_budget_state_holder=None)
    sampler = Sampler()
    original = np.arange(VOCAB, dtype=np.float32)
    original[pad] = VOCAB + 1  # A forbidden token would win at every step without filtering.
    scores = torch.empty((1, VOCAB), device="cuda", dtype=torch.float32)
    for index, token in enumerate(tokens):
        require(not grammar.is_terminated())
        bits = manager.grammar_bitmask({key: request}, [key], {})
        require(bits.shape == (1, VOCAB // 32) and bits.dtype == np.int32)
        allowed = np.unpackbits(bits.view(np.uint8), bitorder="little").astype(bool)
        require(bool(allowed[pad]) == (index == STEPS - 1))
        scores[0].copy_(torch.from_numpy(original))
        apply_grammar_bitmask(scheduler, GrammarOutput([key], bits), batch, scores)
        expected = np.where(allowed, original, -np.inf)
        require(np.array_equal(scores[0].cpu().numpy(), expected))
        # Exercise the installed processors up to, but never including, sampling.
        filtered = sampler.apply_logits_processors(scores, metadata, predict_bonus_token=False)
        visible = filtered[0].cpu().numpy()
        expected[pad] = -np.inf
        require(np.array_equal(visible, expected))
        check_position(np.isfinite(visible), index, token, eos, pad)
        if token == eos:
            require(np.isfinite(visible).sum() == 1)
        history.append(token)
        request.append_output_token_ids(token)
        require(manager.accept_tokens(request, [token]) and state.reasoning_ended is True)
    require(grammar.is_terminated() and request.num_output_tokens == STEPS)


def measure(config, task, tokenizer, job):
    import torch
    from vllm.v1.request import Request
    from vllm.v1.structured_output import StructuredOutputManager

    free, total = torch.cuda.mem_get_info()
    require(free > total * .85 and config.model_config.get_vocab_size() == VOCAB
            and len(job.ids) == 400 and config.speculative_config is None)
    candidate = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], source=None, population="all_permitted")
    text = fixture.encode(candidate).decode()
    tokens = tokenizer.encode(text, add_special_tokens=False)
    require(worker.proposal.validate_output(job, tokenizer, text, len(tokens), "stop") == candidate)
    require(task.prompt_token_ids == job.ids and task.sampling_params.structured_outputs.json == job.schema)
    task.reasoning_ended = True  # Same explicit gate as Worker.generate.
    request = Request.from_engine_core_request(task, block_hasher=None)
    start = monotonic_ns()
    manager = StructuredOutputManager(config)
    try:
        eos = tokenizer.eos_token_id
        replay(manager, request, tokens + [eos], eos, tokenizer.pad_token_id)
        torch.cuda.synchronize()
    finally:
        manager.clear_backend()
    worker.check_telemetry(os.environ, sys.modules)
    return validate(dict(EXPECTED, operation_ns=monotonic_ns() - start,
                         peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                         free_mib=free >> 20, total_mib=total >> 20))
