"""Run BF16 vLLM kernels on artificial tensors in the isolated CUDA test image."""
import json
import os
import runpy
import sys
from importlib.metadata import version
from time import monotonic_ns

PAGE, QUERIES, KV, WIDTH = 528, 16, 4, 256
TOLERANCE = 1 / 128  # One BF16 step at unit scale, with all values bounded by one.
PREFILL, KEYS, VALUES, DIM, TAPS = 65, 16, 32, 128, 4
CHANNELS = (2 * KEYS + VALUES) * DIM
SCRATCH = 256 * 2**20
EVENT_LIMIT = 16_384
HISTORY_FAILURES = frozenset({"history_size", "duplicate_alloc", "scratch_origin", "scratch_size", "release_size",
                              "scratch_release", "ordinary_peak", "initial_allocation"})


def require(ok, reason="attention_control"):
    if not ok:
        raise ValueError(reason)


def inputs(torch):
    """Exactly representable inputs and an independent dense, causal FP32 reference on CPU."""
    generator = torch.Generator(device="cpu").manual_seed(19)

    def matrix(heads):
        return torch.randint(-8, 9, (PAGE + 1, heads, WIDTH), generator=generator, device="cpu").float() / 8

    q, k, v = matrix(QUERIES), matrix(KV), matrix(KV)
    # Make the first token in the second page contribute substantially to all decode heads.
    q[-1].zero_()
    q[-1, :, 0] = 16
    k[-1, :, 0] = 6
    v[-1].fill_(1)
    keys = k.repeat_interleave(QUERIES // KV, dim=1).transpose(0, 1)
    values = v.repeat_interleave(QUERIES // KV, dim=1).transpose(0, 1)
    scores = torch.bmm(q.transpose(0, 1), keys.transpose(1, 2)) / WIDTH**0.5
    future = torch.ones((PAGE + 1, PAGE + 1), dtype=torch.bool, device="cpu").triu(1)
    probs = scores.masked_fill_(future, -torch.inf).softmax(-1)
    require(bool(((probs[:, -1, -1] > .25) & (probs[:, -1, -1] < .60)).all()))
    return q, k, v, torch.bmm(probs, values).transpose(0, 1)


def flash(torch):
    from vllm.v1.attention.backends.fa_utils import (
        flash_attn_varlen_func, get_flash_attn_version, reshape_and_cache_flash,
    )

    fa = get_flash_attn_version(head_size=WIDTH, head_size_v=WIDTH, kv_cache_block_size=PAGE)
    require(fa == 2)
    q, k, v, expected = inputs(torch)
    q, k, v = (x.to("cuda", dtype=torch.bfloat16) for x in (q, k, v))
    # One LBNHC layer. Block zero is reserved. Reverse physical order to require the page table.
    cache = torch.full((3, PAGE, KV, WIDTH * 2), -7, device="cuda", dtype=torch.bfloat16)
    key, value = cache.split(WIDTH, dim=-1)
    scale = torch.ones((1,), device="cuda", dtype=torch.float32)
    table = torch.tensor([[2, 1]], device="cuda", dtype=torch.int32)
    errors = []
    torch.cuda.synchronize()
    started = monotonic_ns()
    for start, count, block in ((0, PAGE, 2), (PAGE, 1, 1)):
        end = start + count
        slots = block * PAGE + torch.arange(count, device="cuda", dtype=torch.int64)
        reshape_and_cache_flash(k[start:end], v[start:end], key, value, slots, "auto", scale, scale)
        out = flash_attn_varlen_func(
            q=q[start:end], k=key, v=value, max_seqlen_q=count, max_seqlen_k=end,
            cu_seqlens_q=torch.tensor([0, count], device="cuda", dtype=torch.int32),
            seqused_k=torch.tensor([end], device="cuda", dtype=torch.int32),
            block_table=table, fa_version=fa, causal=True, softmax_scale=WIDTH**-0.5,
        )
        require(out.shape == expected[start:end].shape and out.is_cuda and out.dtype == torch.bfloat16)
        errors.append((out.cpu().float() - expected[start:end]).abs().max().item())
        require(errors[-1] <= TOLERANCE)
        for saved, source in ((key, k), (value, v)):
            require(torch.equal(saved[2], source[:PAGE]) and torch.equal(saved[1, :end-PAGE], source[PAGE:end]))
        require(bool((cache[0] == -7).all()) and bool((cache[1, end-PAGE:] == -7).all()))
    torch.cuda.synchronize()
    return dict(operation_ns=monotonic_ns() - started, fa=fa, prefill=PAGE, decode=1,
                cache_exact=True, guard_intact=True, prefill_error=errors[0], decode_error=errors[1])


def recurrent_inputs(torch):
    """One full 64-token chunk and a short tail. The decode value is zero after convolution."""
    generator = torch.Generator(device="cpu").manual_seed(35)

    def samples(width):
        return torch.randint(-8, 9, (PREFILL + 1, width), generator=generator, device="cpu").bfloat16() / 8

    x = samples(CHANNELS)
    x[:, :KEYS*DIM] = x[:, KEYS*DIM:2*KEYS*DIM]
    x[-6:, :2*KEYS*DIM] = x[-7, :2*KEYS*DIM]
    x[-TAPS:, 2*KEYS*DIM:] = 0
    taps = torch.tensor([.125, -.25, .5, 1.], dtype=torch.bfloat16).repeat(CHANNELS, 1)
    return x, taps, samples(VALUES), samples(VALUES), torch.linspace(-2., -1., VALUES), torch.zeros(VALUES)


def recurrence(torch, x, taps, a, b, log_rate, bias):
    """Direct CPU FP32 recurrence, independent of Triton's chunk scan and packed update."""
    fn = torch.nn.functional
    windows = fn.pad(x.float(), (0, 0, TAPS - 1, 0)).unfold(0, TAPS, 1)
    y = fn.silu((windows * taps.float()).sum(-1)).bfloat16().float()
    q, k, v = y.view(PREFILL + 1, -1, DIM).split((KEYS, KEYS, VALUES), dim=1)

    def normalize(t):
        t = t / (t.square().sum(-1, keepdim=True) + 1e-6).sqrt()
        # The prefill kernel stores normalized BF16 heads. Decode keeps them in registers.
        t[:PREFILL] = t[:PREFILL].bfloat16()
        return t.repeat_interleave(VALUES // KEYS, dim=1)

    q, k = normalize(q) / DIM**.5, normalize(k)
    decay = torch.exp(-log_rate.exp() * fn.softplus(a.float() + bias))
    beta = b.float().sigmoid()
    state = torch.zeros(VALUES, DIM, DIM)
    outputs, states = [], []
    for i in range(PREFILL + 1):
        state.mul_(decay[i, :, None, None])
        predicted = torch.bmm(state, k[i, :, :, None]).squeeze(2)
        change = beta[i, :, None] * (v[i] - predicted)
        state.add_(change[:, :, None] * k[i, :, None])
        outputs.append(torch.bmm(state, q[i, :, :, None]).squeeze(2))
        if i >= PREFILL - 1:
            states.append(state.clone())
    # Resetting the state before decode would return exactly zero. Require a visible signal.
    require(not bool(v[-1].any()) and outputs[-1].abs().max().item() > 1 / 256)
    return y, torch.stack(outputs), states


def recurrent(torch):
    from vllm import envs
    from vllm.model_executor.layers.mamba.mamba_utils import get_conv_state_layout
    from vllm.model_executor.layers.mamba.ops.causal_conv1d import causal_conv1d_fn, causal_conv1d_update
    from vllm.third_party.flash_linear_attention.ops import (
        chunk_gated_delta_rule, fused_post_conv_prep, fused_recurrent_gated_delta_rule_packed_decode,
    )
    from vllm.third_party.flash_linear_attention.ops.utils import FLA_CHUNK_SIZE

    require(FLA_CHUNK_SIZE == 64 and get_conv_state_layout() == "SD" and envs.VLLM_ENABLE_FLA_PACKED_RECURRENT_DECODE)
    source = recurrent_inputs(torch)
    expected_conv, expected, states = recurrence(torch, *source)
    x, taps, a, b, log_rate, bias = (t.cuda() for t in source)
    slot = torch.tensor([1], device="cuda", dtype=torch.int32)
    bounds = torch.tensor([0, PREFILL], device="cuda", dtype=torch.int32)
    conv = torch.full((2, TAPS - 1, CHANNELS), -7, device="cuda", dtype=torch.bfloat16)
    saved = torch.full((2, VALUES, DIM, DIM), -7., device="cuda", dtype=torch.float32)

    def check_saved(end):
        require(torch.equal(conv[1], x[end-TAPS+1:end]) and bool((conv[0] == -7).all())
                and bool((saved[0] == -7).all()))

    def error(actual, reference):
        require(actual.shape == reference.shape and actual.is_cuda)
        return (actual.cpu().float() - reference).abs().max().item()

    torch.cuda.synchronize()
    started = monotonic_ns()
    y = causal_conv1d_fn(x[:-1].T, taps, None, conv.transpose(1, 2), bounds, cache_indices=slot,
                         has_initial_state=torch.tensor([False], device="cuda"), activation="silu").T
    q, k, v, g, beta = fused_post_conv_prep(y, a[:-1], b[:-1], log_rate, bias, KEYS, DIM, DIM,
                                           apply_l2norm=True, output_g_exp=False)
    out, final = chunk_gated_delta_rule(q[None], k[None], v[None], g[None], beta[None],
                                        initial_state=torch.zeros_like(saved[:1]), output_final_state=True,
                                        cu_seqlens=bounds, use_qk_l2norm_in_kernel=False)
    require(final.dtype == torch.float32 and out.dtype == y.dtype == torch.bfloat16)
    saved[1].copy_(final[0])
    check_saved(PREFILL)
    before = error(saved[1], states[0])
    last = causal_conv1d_update(x[-1:].clone(), conv.transpose(1, 2), taps, activation="silu",
                                conv_state_indices=slot)
    require(not bool(last[:, 2*KEYS*DIM:].any()))
    decoded = torch.empty((1, 1, VALUES, DIM), dtype=torch.bfloat16, device="cuda")
    fused_recurrent_gated_delta_rule_packed_decode(last, a[-1:], b[-1:], log_rate, bias,
                                                  DIM**-.5, saved, decoded, slot, use_qk_l2norm_in_kernel=True)
    check_saved(PREFILL + 1)
    conv_error = error(torch.cat((y, last)), expected_conv)
    prefill_error = error(out[0], expected[:-1])
    decode_error = error(decoded[0, 0], expected[-1])
    state_error = error(saved[1], states[1])
    torch.cuda.synchronize()
    return dict(operation_ns=monotonic_ns() - started, backend="triton_gdn", prefill=PREFILL, decode=1,
                conv_exact=True, guard_intact=True, zero_value=True, conv_error=conv_error,
                prefill_error=prefill_error, decode_error=decode_error, state_before_error=before,
                state_after_error=state_error, decode_signal=expected[-1].abs().max().item())


def tuning_buffers(events):
    """Account for each transient Triton benchmark cache separately. Never export allocator history."""
    require(0 < len(events) < EVENT_LIMIT, "history_size")
    pending, active = None, {}
    cycles = live = peak = 0
    for event in events:
        action = event["action"]
        require(action != "oom")
        if action not in ("alloc", "free_completed"):
            continue
        address, size = event["addr"], event["size"]
        if action == "alloc":
            require(address not in active and address != pending and size > 0, "duplicate_alloc")
            if size == SCRATCH:
                require(pending is None and any(
                    frame["name"] == "get_empty_cache_for_benchmark"
                    and frame["filename"].endswith("/triton/backends/nvidia/driver.py")
                    for frame in event["frames"]), "scratch_origin")
                pending = address
            else:
                active[address] = size
                live += size
                peak = max(peak, live)
        elif address == pending:
            require(size == SCRATCH, "scratch_size")
            cycles += 1
            pending = None
        else:
            require(active.get(address) == size, "release_size")
            live -= active.pop(address)
    require(pending is None and cycles > 0, "scratch_release")
    require(0 < peak <= 32 * 2**20, "ordinary_peak")
    return cycles, peak


def cold_and_warm(torch):
    """Observe first-use tuning and repeat with fresh state on the same compiled kernels."""
    memory = torch.cuda.memory
    require(torch.cuda.memory_allocated() == 0, "initial_allocation")
    memory._record_memory_history(enabled="all", context="alloc", stacks="python",
                                  max_entries=EVENT_LIMIT, clear_history=True)
    try:
        cold = recurrent(torch)
        peak = torch.cuda.max_memory_allocated()
        cycles, other_peak = tuning_buffers(memory._snapshot()["device_traces"][0])
    finally:
        memory._record_memory_history(enabled=None, clear_history=True)
    torch.cuda.reset_peak_memory_stats()
    warm = recurrent(torch)
    for key in warm:
        if key.endswith("_error"):
            require(0 <= cold[key] <= 1 and 0 <= warm[key] <= 1)
            warm[key] = max(cold[key], warm[key])
        elif key != "operation_ns":
            require(cold[key] == warm[key])
    return dict(warm, cold_peak_bytes=peak, cold_other_bytes=other_peak, tuning_cycles=cycles,
                cold_ns=cold["operation_ns"])


def measure(linear=False):
    runpy.run_path("/probe.py")["check_environment"](True)
    require(version("torch") == "2.14.0+cu130" and version("vllm") == "0.33.0")
    import torch
    from vllm.platforms import current_platform

    require(current_platform.is_cuda() and torch.cuda.device_count() == 1
            and torch.cuda.get_device_capability() == (8, 9)
            and torch.cuda.is_bf16_supported(including_emulation=False))
    free, total = torch.cuda.mem_get_info()
    require(free > .85 * total)
    torch.cuda.set_per_process_memory_fraction(.05)
    with torch.inference_mode():
        result = cold_and_warm(torch) if linear else flash(torch)
    after, _ = torch.cuda.mem_get_info()
    return dict(result, free_mib=min(free, after) // 2**20, total_mib=total // 2**20,
                peak_allocated_bytes=torch.cuda.max_memory_allocated(), weights=False, engine_started=False)


if __name__ == "__main__":
    wire = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    try:
        require(sys.argv[1:] in (["--device"], ["--recurrent"]))
        wire.write(json.dumps(measure(sys.argv[1] == "--recurrent"), allow_nan=False, sort_keys=True).encode("ascii")
                   + b"\n")
    except BaseException as error:
        if type(error) is ValueError and str(error) in HISTORY_FAILURES:
            wire.write(json.dumps({"failure": str(error)}).encode("ascii"))
        raise SystemExit(1) from None
    finally:
        wire.close()
