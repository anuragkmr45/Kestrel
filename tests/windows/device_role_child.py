"""K19 test-only device and mount control. Never import the application or instantiate an engine."""
from importlib.metadata import version
import json
import os
from pathlib import Path
import signal
import sys

from deploy.windows import guest_isolation, guest_memory, worker_health
from deploy.windows.guest_isolation import require


def measure():
    guest_isolation.verify()
    folder = Path("/models/selected")
    require(list(folder.iterdir()) == [folder / "sentinel"]
            and (folder / "sentinel").read_bytes() == b"empty test mount"
            and not Path("/work/deploy/windows/runtime_worker.py").exists())
    require(Path("/dev/dxg").is_char_device() and os.getenv("HF_HUB_OFFLINE") == "1"
            and os.getenv("OTEL_SDK_DISABLED") == "true" and os.getenv("VLLM_NO_USAGE_STATS") == "1")
    budget = guest_memory.Budget()
    budget.sample()
    import torch

    require(torch.cuda.is_available() and torch.cuda.device_count() == 1)
    require(torch.cuda.is_bf16_supported(including_emulation=False))
    free, total = torch.cuda.mem_get_info()
    require(free > total * 0.85 and "vllm" not in sys.modules and torch.cuda.max_memory_allocated() == 0)
    guest_isolation.verify()
    return dict(torch=torch.__version__, cuda=torch.version.cuda, vllm=version("vllm"),
                compute=list(torch.cuda.get_device_capability()), bf16=True, tensor_bytes=0,
                free_mib=free // 2**20, total_mib=total // 2**20, guest=budget.sample())


def main():
    signal.alarm(100)
    require(len(sys.argv) == 1 and not worker_health.current())
    require(sys.stdin.buffer.readline(16) == b"inspect\n")
    data = measure()
    worker_health.publish(True)
    try:
        print(json.dumps(data, allow_nan=False), flush=True)
        require(sys.stdin.buffer.readline(16) == b"withdraw\n")
    finally:
        worker_health.publish(False)
    guest_isolation.verify()
    print("withdrawn", flush=True)
    require(sys.stdin.buffer.readline(1) == b"")


if __name__ == "__main__":
    main()
