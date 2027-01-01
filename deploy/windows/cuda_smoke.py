"""Inside the pinned Linux image only. No network or weights. Emit one small JSON record."""
import ctypes
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
import sys
from time import monotonic_ns


def require(ok):
    if not ok:
        raise RuntimeError("device_check")


def library_version(library, function):
    reported = ctypes.c_int()
    result = getattr(ctypes.CDLL(library), function)(ctypes.byref(reported))
    require(result == 0)
    return reported.value


def measure():
    require(platform.machine() == "x86_64" and "wsl2" in platform.release().lower())
    require(Path("/dev/dxg").is_char_device())
    require({p.name for p in Path("/sys/class/net").iterdir()} == {"lo"})
    driver = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader,nounits"],
        text=True, timeout=15, stderr=subprocess.DEVNULL).strip()
    import torch

    require(torch.cuda.is_available() and torch.cuda.device_count() == 1)
    capability = torch.cuda.get_device_capability(0)
    require(capability == (8, 9) and torch.cuda.is_bf16_supported(including_emulation=False))
    torch.cuda.set_device(0)
    free, total = torch.cuda.mem_get_info()
    require(free > 2 * 1024**3)
    torch.cuda.reset_peak_memory_stats()
    # Nonconstant exact integers and an identity operand give a deterministic result.
    start = monotonic_ns()
    source = torch.arange(512 * 512, device="cuda", dtype=torch.int32).remainder_(127)
    matrix = source.reshape(512, 512).to(torch.bfloat16)
    identity = torch.eye(512, device="cuda", dtype=torch.bfloat16)
    output = torch.mm(matrix, identity)
    torch.cuda.synchronize()
    elapsed = monotonic_ns() - start
    require(output.is_cuda and output.dtype == torch.bfloat16 and torch.equal(matrix, output))
    require(int(output[511, 511].item()) == (512 * 512 - 1) % 127)
    return {
        "wsl_device": True, "driver": driver, "name": torch.cuda.get_device_name(0),
        "compute": ".".join(map(str, capability)), "bf16_equal": True, "shape": [512, 512],
        "torch": str(torch.__version__), "torch_cuda": torch.version.cuda, "vllm": version("vllm"),
        "cuda_api": library_version("libcuda.so.1", "cuDriverGetVersion"),
        "cuda_runtime": library_version("libcudart.so.13", "cudaRuntimeGetVersion"),
        "total_mib": total // 2**20, "free_before_mib": free // 2**20,
        "peak_tensor_bytes": torch.cuda.max_memory_allocated(), "operation_ns": elapsed,
    }


if __name__ == "__main__":
    try:
        print(json.dumps(measure(), allow_nan=False, sort_keys=True))
    except Exception:
        sys.exit("Device check failed. Inspect the private local diagnostics.")
