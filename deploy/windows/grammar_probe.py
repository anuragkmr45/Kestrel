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
                runner="v2", core_roundtrip=True,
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


def core_request(task, tokenizer, job):
    """Check the same typed in-memory codec and request preparation used by AsyncLLM."""
    from vllm import envs
    from vllm.v1.engine import EngineCoreRequest
    from vllm.v1.engine.input_processor import InputProcessor
    from vllm.v1.request import Request
    from vllm.v1.serial_utils import MsgpackDecoder, MsgpackEncoder

    worker.check_codec(envs)
    external = task.request_id
    task.reasoning_ended = True
    InputProcessor.assign_request_id(task)
    frames = MsgpackEncoder().encode(task)
    require(len(frames) == 1 and 0 < len(frames[0]) <= 65536)
    decoded = MsgpackDecoder(EngineCoreRequest).decode(frames)
    params = decoded.sampling_params
    require(decoded.external_req_id == external and decoded.request_id == task.request_id
            and decoded.request_id != external
            and decoded.reasoning_ended is True and decoded.prompt_token_ids == job.ids
            and decoded.mm_features is None and params.structured_outputs.json == worker.sampler_schema(job)
            and params.max_tokens == job.output and params.temperature == 0 and params.n == 1)
    worker.check_exclusion(params, tokenizer)
    return Request.from_engine_core_request(decoded, block_hasher=None)


def filters(config, request, device):
    """Stage only the V2 request and filter state. No model runner or KV cache."""
    from vllm.v1.core.sched.output import NewRequestData
    from vllm.v1.worker.gpu.sample.sampler import Sampler
    from vllm.v1.worker.gpu.states import RequestState
    from vllm.v1.worker.gpu.structured_outputs import StructuredOutputsWorker

    row = NewRequestData.from_request(request, (), prefill_token_ids=request.prompt_token_ids)
    model, schedule = config.model_config, config.scheduler_config
    require(config.use_v2_model_runner is True and config.num_speculative_tokens == 0
            and row.prompt_len == 400 and row.num_computed_tokens == 0)
    state = RequestState(schedule.max_num_seqs, model.max_model_len, schedule.max_num_batched_tokens,
                         config.num_speculative_tokens, VOCAB, device,
                         num_prefill_lookahead=max(1, config.num_prefill_lookahead_tokens))
    sampler = Sampler(config, schedule.max_num_seqs, VOCAB, device, state,
                      logprobs_mode=model.logprobs_mode, use_fp64_gumbel=model.use_fp64_gumbel)
    state.add_request(row.req_id, row.prompt_len, row.prefill_token_ids, row.num_computed_tokens,
                      row.sampling_params.max_tokens)
    require(state.req_id_to_index == {request.request_id: 0})
    sampler.add_request(0, row.sampling_params)
    state.apply_staged_writes()
    sampler.apply_staged_writes()
    require(bool(sampler.needs_logits_processing[0]))
    return state, sampler, StructuredOutputsWorker(1, VOCAB, device, mask_stride=1)


def replay(config, manager, request, tokens, eos, pad):
    import numpy as np
    import torch
    from vllm.v1.core.sched.output import GrammarOutput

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
    device = torch.device("cuda", 0)
    requests, sampler, masks = filters(config, request, device)
    batch = SimpleNamespace(req_ids=[key], cu_num_logits=torch.tensor([0, 1], dtype=torch.int32, device=device))
    slot = torch.zeros(1, dtype=torch.int32, device=device)
    slot_cpu = np.zeros(1, dtype=np.int32)
    context = request.prompt_token_ids + tokens
    ids = torch.tensor(context, dtype=torch.int32, device=device)
    positions = torch.arange(len(context), dtype=torch.int64, device=device)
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
        output = GrammarOutput([key], bits)
        masks.apply_grammar_bitmask(scores, batch, output.structured_output_request_ids, output.grammar_bitmask)
        expected = np.where(allowed, original, -np.inf)
        require(np.array_equal(scores[0].cpu().numpy(), expected))
        # Exercise the installed processors up to, but never including, sampling.
        length = len(request.prompt_token_ids) + index
        filtered = sampler.apply_sampling_params(
            scores, slot, slot, slot_cpu, positions[length - 1:length], ids[length - 1:length], slot,
            np.array([length], dtype=np.int32), skip_top_k_top_p=True)
        visible = filtered[0].cpu().numpy()
        expected[pad] = -np.inf
        require(np.array_equal(visible, expected))
        check_position(np.isfinite(visible), index, token, eos, pad)
        if token == eos:
            require(np.isfinite(visible).sum() == 1)
        requests.all_token_ids.gpu[0, length] = token
        requests.total_len.gpu.add_(1)
        request.append_output_token_ids(token)
        require(manager.accept_tokens(request, [token]) and state.reasoning_ended is True)
    require(grammar.is_terminated() and request.num_output_tokens == STEPS)
    require(requests.total_len.gpu.item() == len(context)
            and torch.equal(requests.all_token_ids.gpu[0, :len(context)], ids))


def measure(config, task, tokenizer, job):
    import torch
    from vllm.v1.structured_output import StructuredOutputManager

    free, total = torch.cuda.mem_get_info()
    require(free > total * .85 and config.model_config.get_vocab_size() == VOCAB
            and len(job.ids) == 400 and config.speculative_config is None)
    candidate = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], source=None, population="all_permitted")
    text = fixture.encode(candidate).decode()
    tokens = tokenizer.encode(text, add_special_tokens=False)
    require(worker.proposal.validate_output(job, tokenizer, text, len(tokens), "stop") == candidate)
    require(task.prompt_token_ids == job.ids and task.sampling_params.structured_outputs.json == worker.sampler_schema(job))
    start = monotonic_ns()
    request = core_request(task, tokenizer, job)
    manager = StructuredOutputManager(config)
    try:
        eos = tokenizer.eos_token_id
        replay(config, manager, request, tokens + [eos], eos, tokenizer.pad_token_id)
        torch.cuda.synchronize()
    finally:
        manager.clear_backend()
    worker.check_telemetry(os.environ, sys.modules)
    return validate(dict(EXPECTED, operation_ns=monotonic_ns() - start,
                         peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                         free_mib=free >> 20, total_mib=total >> 20))
