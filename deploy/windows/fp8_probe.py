"""Two small FP8 arithmetic controls for the pinned runtime. Never open a model or a service."""
from hashlib import file_digest
from importlib import metadata
import json
import os
from pathlib import Path
import runpy
import sys
from time import monotonic_ns

SCHEME = ("model_executor/layers/quantization/compressed_tensors/schemes/"
          "compressed_tensors_w8a8_fp8.py")
PINS = {
    "_C_stable_libtorch.abi3.so": "e634b80e72078e964f8bd2ac541d66f2a900920773cf993544609612190bd9a9",
    "_custom_ops.py": "f7add10b87105ad21539625d7409c771b0228ea015f06a891468f3ba40bf6fa1",
    "platforms/cuda.py": "0cfa80cce99aae194689d822edef808e5c78454eec696fb1c2ded7d17dfe71bb",
    SCHEME: "c466cefbe403bd2b5562bc5d871881f7918f53c5425d0c0b776766bb74506e21",
}
VERSIONS = {"compressed-tensors": "0.17.0", "torch": "2.14.0+cu130", "vllm": "0.33.0"}


def require(ok):
    if not ok:
        raise ValueError("fp8_unverified")


def inventory():
    require(all(metadata.version(key) == value for key, value in VERSIONS.items()))
    root = Path(metadata.distribution("vllm").locate_file("vllm"))
    for name, expected in PINS.items():
        path = root / name
        require(path.resolve() == path and path.is_file() and 0 < path.stat().st_size <= 128 * 2**20)
        with path.open("rb") as data:
            require(file_digest(data, "sha256").hexdigest() == expected)


def patterns(torch, location):
    """Powers of two with signed channels and exact dot products of 128 or 256 before scaling."""
    rows = torch.arange(64, device=location)
    columns = torch.arange(128, device=location)
    a = torch.where(rows % 2 == 0, 1.0, -2.0)
    b = torch.where(columns % 2 == 0, -0.5, 4.0)
    signs = torch.ones((256,), device=location)
    signs[1::2] = -1
    left, right = a[:, None] * signs, b[:, None] * signs
    right[::3, :64] *= -1
    ref = (a[:, None] * b) * torch.where(columns % 3 == 0, 128, 256)
    return left.bfloat16(), right.bfloat16(), ref.bfloat16()


def control(torch, ops=None):
    """CPU checks representation and scaling only. Device mode requires native vLLM kernels."""
    left, right, ref = patterns(torch, "cpu" if ops is None else "cuda:0")
    dtype = torch.float8_e4m3fn

    def pack(x, per_row):
        if ops is None:
            maximum = x.float().abs()
            scale = (maximum.amax(1, keepdim=True) if per_row else maximum.max().view(1)) / torch.finfo(dtype).max
            return (x.float() / scale).to(dtype), scale
        return ops.scaled_fp8_quant(x, use_per_token_if_dynamic=per_row)

    for per_row in (False, True):
        a, sa = pack(left, per_row)
        b, sb = pack(right, per_row)
        require(a.dtype == b.dtype == dtype and sa.dtype == sb.dtype == torch.float32
                and sa.numel() == (64 if per_row else 1) and sb.numel() == (128 if per_row else 1))
        if ops is None:
            result = ((a.float() * sa) @ (b.float() * sb).T).bfloat16()
        else:
            result = ops.cutlass_scaled_mm(a, b.T, sa, sb.T if per_row else sb, torch.bfloat16)
            torch.cuda.synchronize()
        require(result.dtype == ref.dtype and result.device == ref.device and torch.equal(result, ref))


def run(device):
    # Reuse the same independent isolation checks in the read-only, mounted runtime probe.
    runpy.run_path("/probe.py")["check_environment"](device)
    inventory()
    import torch

    require(torch.cuda.is_available() == device)
    stats = None
    if device:
        import vllm._C_stable_libtorch
        from vllm import _custom_ops as ops
        from vllm.platforms import current_platform

        require(torch.cuda.device_count() == 1 and torch.cuda.get_device_capability() == (8, 9)
                and current_platform.is_cuda() and current_platform.supports_fp8()
                and current_platform.fp8_dtype() == torch.float8_e4m3fn
                and ops.cutlass_scaled_mm_supports_fp8(89))
        free, total = torch.cuda.mem_get_info()
        require(free > total * 0.85)
        start = monotonic_ns()
        control(torch, ops)
        stats = dict(operation_ns=monotonic_ns() - start, total_mib=total // 2**20, free_mib=free // 2**20,
                     peak_allocated_bytes=torch.cuda.max_memory_allocated())
    else:
        control(torch)
    return dict(packages=VERSIONS, files=len(PINS), mode="cutlass_sm89" if device else "cpu_reference",
                matrices=2, exact=True, model_loaded=False, fit_tested=False, device=stats)


if __name__ == "__main__":
    wire = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    try:
        require(sys.argv[1:] in (["--cpu"], ["--device"]))
        wire.write(json.dumps(run(sys.argv[1:] == ["--device"]), sort_keys=True).encode("ascii") + b"\n")
    except BaseException:
        raise SystemExit(1) from None
    finally:
        wire.close()
