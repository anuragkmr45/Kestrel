"""Run BF16 vLLM kernels on artificial tensors in the isolated CUDA test image."""
import json
import os
import runpy
import sys
from importlib.metadata import version
from time import monotonic_ns

PAGE, QUERIES, KV, WIDTH = 528, 16, 4, 256
TOLERANCE = 1 / 128  # One BF16 step at unit scale, with all values bounded by one.


def require(ok):
    if not ok:
        raise ValueError("attention_control")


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


def measure():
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
        result = flash(torch)
    after, _ = torch.cuda.mem_get_info()
    return dict(result, free_mib=min(free, after) // 2**20, total_mib=total // 2**20,
                peak_allocated_bytes=torch.cuda.max_memory_allocated(), weights=False, engine_started=False)


if __name__ == "__main__":
    wire = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    try:
        require(sys.argv[1:] == ["--device"])
        wire.write(json.dumps(measure(), allow_nan=False, sort_keys=True).encode("ascii") + b"\n")
    except BaseException:
        raise SystemExit(1) from None
    finally:
        wire.close()
