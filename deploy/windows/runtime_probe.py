"""Model-free checks inside the pinned vLLM image. Local libraries only, no HTTP service."""
import ctypes
from datetime import timedelta
from importlib import metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic_ns

ROOTS = {"vllm", "torch", "transformers", "jsonschema", "tokenizers", "xgrammar", "safetensors"}
EXPORTER = "opentelemetry-exporter-otlp-common"
NCCL = ("torch", "nvidia-nccl-cu13", "==2.30.7", "2.31.2")
OTEL = (EXPORTER, "opentelemetry-sdk", "~=1.45.2", "1.40.0")
DISABLED = {"OTEL_SDK_DISABLED": "true", "OTEL_TRACES_EXPORTER": "none", "OTEL_METRICS_EXPORTER": "none",
            "OTEL_LOGS_EXPORTER": "none"}
PINS = {"vllm": "0.33.0", "torch": "2.14.0+cu130", "transformers": "5.20.2", "jsonschema": "4.26.0",
        "tokenizers": "0.23.3", "xgrammar": "0.2.8", "safetensors": "0.8.0", "nvidia-nccl-cu13": "2.31.2",
        EXPORTER: "0.66b2", "opentelemetry-sdk": "1.40.0", "opentelemetry-exporter-otlp": "1.40.0"}
PIP_FINDINGS = {
    'torch 2.14.0+cu130 has requirement nvidia-nccl-cu13==2.30.7; platform_system == "Linux", '
    'but you have nvidia-nccl-cu13 2.31.2.',
    'opentelemetry-exporter-otlp-common 0.66b2 has requirement opentelemetry-sdk~=1.45.2, '
    'but you have opentelemetry-sdk 1.40.0.',
}


def require(ok, name):
    if not ok:
        raise ValueError(name)


def closure(packages, roots):
    """Follow the active distributions and their selected extras under actual Linux markers."""
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    pending = [(name, "") for name in roots]
    observed, conflicts = set(), set()
    while pending:
        name, extra = pending.pop()
        if (name, extra) in observed:
            continue
        observed.add((name, extra))
        for item in packages[name].requires or ():
            req = Requirement(item)
            if req.marker and not req.marker.evaluate({"extra": extra}):
                continue
            key = canonicalize_name(req.name)
            require(not req.url and key in packages, "missing_or_external_dependency")
            version = packages[key].version
            if not req.specifier.contains(version, prereleases=True):
                conflicts.add((name, key, str(req.specifier), version))
            pending.extend((key, feature) for feature in ("", *req.extras))
    return {name for name, _ in observed}, conflicts


def check_dependencies():
    from packaging.utils import canonicalize_name

    # distribution(name) follows import precedence where OS and image distributions coexist.
    packages = {canonicalize_name(d.name): metadata.distribution(d.name) for d in metadata.distributions()}
    require(all(packages[name].version == v for name, v in PINS.items()), "runtime_package_drift")
    used, active = closure(packages, ROOTS)
    all_names, all_conflicts = closure(packages, packages)
    validate_closure(used, active, all_names, all_conflicts)
    pip = subprocess.run([sys.executable, "-I", "-B", "-m", "pip", "check"], timeout=30, capture_output=True)
    lines = pip.stdout.decode().splitlines()
    require(pip.returncode == 1 and len(lines) == 2 and set(lines) == PIP_FINDINGS, "dependency_findings_changed")
    return len(all_names), len(used)


def validate_closure(used, active, all_names, all_conflicts):
    require(ROOTS <= used <= all_names and EXPORTER not in used and active == {NCCL}
            and len(used) == 199 and len(all_names) == 277
            and all_conflicts == {NCCL, OTEL}, "dependency_drift")


def check_environment(device):
    require(os.name == "posix" and os.geteuid() == 65534 and sys.version_info[:3] == (3, 12, 3)
            and {x.name for x in Path("/sys/class/net").iterdir()} == {"lo"}
            and not any(Path(p).exists() for p in ("/models/selected", "/work/.git", "/var/run/docker.sock"))
            and os.statvfs("/").f_flag & os.ST_RDONLY and Path("/dev/dxg").is_char_device() == device,
            "runtime_isolation")
    require(DISABLED.items() <= os.environ.items() and os.environ.get("HF_HUB_OFFLINE") == "1"
            and os.environ.get("VLLM_NO_USAGE_STATS") == "1", "external_providers")
    require(os.statvfs("/tmp").f_flag & os.ST_NOEXEC, "temporary_mount")
    if device:
        cache = Path("/run/kestrel-cache")
        flags = os.statvfs(cache).f_flag
        require(not flags & os.ST_NOEXEC and flags & os.ST_NOSUID and flags & os.ST_NODEV
                and cache.stat().st_uid == os.geteuid() and cache.stat().st_mode & 0o777 == 0o700
                and os.environ.get("TRITON_CACHE_DIR") == str(cache / "triton"), "runtime_cache")


def linked_version(torch):
    require(torch.distributed.is_nccl_available() and torch.cuda.nccl.version() == (2, 30, 7), "torch_headers")
    file, = (p for p in metadata.files("nvidia-nccl-cu13") if p.name == "libnccl.so.2")
    path = Path(file.locate()).resolve(strict=True)
    mapped = {Path(line.split()[-1]) for line in Path("/proc/self/maps").read_text().splitlines()
              if "libnccl.so" in line}
    require(mapped == {path}, "unexpected_nccl_path")
    library = ctypes.CDLL(str(path))
    query = library.ncclGetVersion
    query.argtypes, query.restype = [ctypes.POINTER(ctypes.c_int)], ctypes.c_int
    version = ctypes.c_int()
    require(query(ctypes.byref(version)) == 0 and version.value == 23102, "nccl_runtime")
    return version.value


def check_imports():
    from vllm.config import ObservabilityConfig
    from vllm.v1.engine.async_llm import AsyncLLM
    from vllm.model_executor.models.qwen3_5 import Qwen3_5ForConditionalGeneration
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    require(all((AsyncLLM, Qwen3_5ForConditionalGeneration, OTLPSpanExporter))
            and ObservabilityConfig().otlp_traces_endpoint is None, "external_telemetry")
    # Isolated in-memory encoding is an import/serialization control. No exporter endpoint is configured.
    provider = TracerProvider()
    memory = InMemorySpanExporter()
    try:
        provider.add_span_processor(SimpleSpanProcessor(memory))
        with provider.get_tracer("check").start_as_current_span("synthetic"):
            pass
        spans = memory.get_finished_spans()
        # A disabled SDK may suppress even this local span.
        require(len(spans) <= 1 and (not spans or encode_spans(spans).SerializeToString()), "otel_encoding")
    finally:
        provider.shutdown()
    require(not any(k.startswith("opentelemetry.exporter.otlp.common") for k in sys.modules), "unused_exporter")
    return len(spans)


def native(torch):
    import torch.distributed as dist
    import vllm._C_stable_libtorch
    from vllm.platforms import current_platform

    require(current_platform.is_cuda() and torch.cuda.device_count() == 1
            and torch.cuda.get_device_capability() == (8, 9)
            and torch.cuda.is_bf16_supported(including_emulation=False), "cuda_platform")
    free, total = torch.cuda.mem_get_info()
    require(free > total * 0.85, "device_headroom")
    started = monotonic_ns()
    with tempfile.TemporaryDirectory() as temp:
        store = (Path(temp) / "collective").as_uri()
        device = torch.device("cuda:0")
        dist.init_process_group("nccl", init_method=store, rank=0, world_size=1, device_id=device,
                                timeout=timedelta(seconds=15))
        try:
            require(dist.get_world_size() == 1 and dist.get_backend() == "nccl", "single_rank")
            x = torch.ones((4, 512), device=device, dtype=torch.bfloat16)
            x[:, 1::2] = -1
            expected = x.clone()
            dist.all_reduce(x)
            weight = torch.ones((512,), device=device, dtype=torch.bfloat16)
            out = torch.empty_like(x)
            torch.ops._C.rms_norm(out, x, weight, 1.0e-6)
            torch.cuda.synchronize()
            require(torch.equal(x, expected) and torch.equal(out, expected), "kernel_mismatch")
        finally:
            dist.destroy_process_group()
    return dict(collective="one_rank", kernel="bf16_rms_norm", kernel_equal=True,
                operation_ns=monotonic_ns() - started, free_mib=free // 2**20,
                total_mib=total // 2**20, peak_allocated_bytes=torch.cuda.max_memory_allocated())


def run(device):
    check_environment(device)
    count, used = check_dependencies()
    import torch
    require(torch.cuda.is_available() == device, "device_visibility")
    nccl = linked_version(torch)
    spans = check_imports()
    return dict(packages=count, selected=used, pip_conflicts=2, nccl_runtime=nccl, nccl_headers=23007,
                in_memory_spans=spans, external_export=False, weights=False,
                device=native(torch) if device else None)


if __name__ == "__main__":
    wire = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    try:
        require(sys.argv[1:] in (["--cpu"], ["--device"]), "bad_mode")
        result = run(sys.argv[1] == "--device")
        wire.write(json.dumps(result, sort_keys=True, allow_nan=False).encode() + b"\n")
    except BaseException as exc:
        import re
        code = str(exc) if type(exc) is ValueError else type(exc).__name__
        wire.write(json.dumps({"failure": code if re.fullmatch("[a-zA-Z_]{1,48}", code) else "probe"}).encode())
        raise SystemExit(1) from None
    finally:
        wire.close()
