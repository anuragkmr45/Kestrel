"""K21 offline geometry for the pinned Qwen configuration. No model, engine or actual cache."""
from hashlib import sha256
from math import ceil
import os
import sys

from . import runtime_worker as worker, stage_model as snapshot

require = worker.require
MIB = 2**20
INDEX = "model.safetensors.index.json"


def payload_bytes(folder):
    """Count all stored tensor bytes conservatively, including visual and prediction heads."""
    from . import gpu_kit

    specs = snapshot.expected_files()
    index = folder / INDEX
    gpu_kit.regular(index)
    before = snapshot.verify_file(index, specs[INDEX])
    with index.open("rb") as stream:
        raw = stream.read(specs[INDEX]["bytes"] + 1)
    require(sha256(raw).hexdigest() == before)
    data = gpu_kit.parse(raw)
    weights = data["weight_map"]
    shards = {name for name in specs if name.endswith(".safetensors")}
    require(set(weights.values()) == shards and len(weights) == 738 and len(shards) == 2)
    total = 0
    for name in sorted(shards):
        path = folder / name
        gpu_kit.regular(path)
        require(path.stat().st_size == specs[name]["bytes"])
        total += snapshot.tensor_bytes(path, {k for k, v in weights.items() if v == name})
    require(type(data["metadata"]["total_size"]) is int and data["metadata"]["total_size"] == total)
    return total


def plan(config):
    """Use vLLM 0.33.0 planning functions with layer descriptions instead of an instantiated network."""
    import torch
    from vllm.config import set_current_vllm_config
    from vllm.model_executor.models import ModelRegistry
    from vllm.platforms import current_platform
    from vllm.v1.attention.backends.registry import MambaAttentionBackendEnum
    from vllm.v1.attention.backends.utils import get_supported_kv_cache_layouts, resolve_kv_cache_layout
    from vllm.v1.attention.selector import get_attn_backend, get_mamba_attn_backend
    from vllm.v1.core import kv_cache_planning as planner
    from vllm.v1.core.kv_cache_config_builder import get_kv_cache_config_builder
    from vllm.v1.kv_cache_interface import FullAttentionSpec, MambaSpec

    model, cache, parallel = config.model_config, config.cache_config, config.parallel_config
    require(model.is_hybrid and not model.use_mla and config.speculative_config is None
            and cache.cache_dtype == "auto" and cache.num_gpu_blocks_override is None
            and not cache.enable_prefix_caching and cache.mamba_cache_mode == "none")
    cls, _ = ModelRegistry.resolve_model_cls(model.architecture, model_config=model)
    layers = model.hf_text_config.layer_types
    require(list(layers) == (["linear_attention"] * 3 + ["full_attention"]) * 8)
    head, heads = model.get_head_size(), model.get_num_kv_heads(parallel)
    require(head == 256 and heads == 4 and not cache.user_specified_block_size)
    with set_current_vllm_config(config):
        backend = get_attn_backend(head, model.dtype, cache.cache_dtype, use_mla=False,
                                   use_mm_prefix=model.is_mm_prefix_lm, has_sliding_window=False)
    # No registered worker layers exist. Ask the same platform for this sole non-SSM backend.
    cache.block_size = current_platform._preferred_block_size_for_backends([backend], cache.block_size, config)
    current_platform._align_hybrid_block_size(config, backend)
    config.validate_block_size()
    full = backend.customize_spec(FullAttentionSpec(block_size=cache.block_size, num_kv_heads=heads,
                                                   head_size=head, dtype=model.dtype))
    state = MambaSpec(shapes=cls.get_mamba_state_shape_from_config(config),
                      dtypes=cls.get_mamba_state_dtype_from_config(config), block_size=cache.mamba_block_size,
                      page_size_padded=cache.mamba_page_size_padded, mamba_cache_mode=cache.mamba_cache_mode,
                      mamba_type=MambaAttentionBackendEnum.GDN_ATTN)
    specs = {f"layer.{i}": full if kind == "full_attention" else state for i, kind in enumerate(layers)}
    with set_current_vllm_config(config):
        layouts = get_supported_kv_cache_layouts([get_mamba_attn_backend(state.mamba_type), backend])
    layout = resolve_kv_cache_layout(config, [[entry.name for entry in layouts]], specs.values())
    groups = planner.get_global_kv_cache_groups(config, [specs])
    config.adjust_dcp_kv_cache_interleave_size(groups)
    require(len(groups) == 4 and all(len(g.layer_names) == 8 and not g.host_resident for g in groups))
    builder = get_kv_cache_config_builder(config)
    # One null block is unavailable to requests. The other blocks are shared by the four groups.
    block = planner._pool_bytes_per_block_from_builder(builder, config, groups)
    minimum = block + planner._max_memory_usage_bytes_from_groups(builder, config, groups)
    allocation, = planner.get_kv_cache_configs(config, [specs], [minimum], groups)
    require(allocation.num_blocks * block == minimum)
    try:
        planner.get_kv_cache_configs(config, [specs], [minimum - 1], groups)
    except ValueError as error:
        require("To serve at least one request" in str(error))
    else:
        raise RuntimeError("missing_memory_rejection")
    worker.check_telemetry(os.environ, sys.modules)
    return dict(attention=backend.get_name(), layout=layout.name, context=model.max_model_len,
                full_block=full.block_size, state_block=state.block_size, page_bytes=full.page_size_bytes,
                state_bytes=state.real_page_size_bytes, padded_bytes=state.page_size_bytes,
                block_bytes=block, blocks=allocation.num_blocks, minimum_bytes=minimum, short_refused=True,
                peak_tensor_bytes=torch.cuda.max_memory_allocated(), weights=False, engine_started=False)


def reference():
    """Independent single-sequence arithmetic for the reviewed 4B snapshot and CUDA backend."""
    state = 3 * 8192 * 2 + 32 * 128 * 128 * 4  # convolution BF16 and recurrent state FP32
    kv_per_token = 2 * 4 * 256 * 2  # keys and values, four heads, BF16
    tokens = ceil(state / (16 * kv_per_token)) * 16
    page = kv_per_token * tokens
    block = 8 * page
    blocks = ceil(8192 / tokens) + 3 + 1
    return dict(attention="FLASH_ATTN", layout="LBNHC", context=8192, full_block=tokens,
                state_block=8192, page_bytes=page, state_bytes=state, padded_bytes=page,
                block_bytes=block, blocks=blocks, minimum_bytes=block * blocks, short_refused=True,
                peak_tensor_bytes=0, weights=False, engine_started=False)


def validate(row):
    expected = reference()
    require(type(row) is dict and row.keys() == expected.keys()
            and all(type(row[k]) is type(v) and row[k] == v for k, v in expected.items()))
    return row


def budget(row, gpu, payload):
    """A static comparison only. Unprofiled memory includes activations, workspaces and runtime costs."""
    validate(row)
    total, free = gpu["total_mib"], gpu["free_mib"]
    require(type(total) is type(free) is int and total >= free > total * 0.85
            and type(payload) is int and payload > 0)
    cap = total * MIB * 4 // 5
    remaining = cap - payload - row["minimum_bytes"]
    require(remaining > 0)
    return dict(kind="static_memory_plan", cache=row, device_budget_bytes=cap,
                stored_tensor_bytes=payload, unprofiled_budget_bytes=remaining, live_measured=False)
