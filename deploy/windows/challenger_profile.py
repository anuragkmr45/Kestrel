"""Pinned K26 profile and tensor layout. The qualified 4B validation stays independent."""
from hashlib import sha256
import json

from . import stage_model as primary

PIN = json.loads((primary.HERE / "runtime.json").read_bytes())["models"]["challenger"]
BASE = "https://huggingface.co/RedHatAI/Qwen3.5-9B-FP8-dynamic"
REVISION = "b7b02b9b0e128b5961be3226ce85d71cd52a94a7"
TOTAL = 14_029_792_302
MAIN = "model.safetensors"
AUX = "model_mtp.safetensors"
EXPECTED = (primary.EXPECTED - {"LICENSE"} - {n for n in primary.EXPECTED if n.endswith(".safetensors")}
            | {"generation_config.json", "recipe.yaml", MAIN, AUX})
SHARED = {".gitattributes", "chat_template.jinja", "merges.txt", "tokenizer_config.json", "tokenizer.json",
          "vocab.json", "preprocessor_config.json", "video_preprocessor_config.json"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def expected_files():
    raw = (primary.HERE / "qwen9b.files.json").read_bytes().replace(b"\r\n", b"\n")
    require(sha256(raw).hexdigest() == "b001bcd345ae37493d667297d43d2badcd3db3c4485f54d8b58515f4e1b7fadb",
            "candidate_pin")
    meta = json.loads(raw)
    require(meta["repo"] == PIN["repo"] == BASE.removeprefix("https://huggingface.co/")
            and meta["revision"] == PIN["revision"] == REVISION
            and meta["license"] == PIN["license"].lower() == "apache-2.0"
            and PIN["min_compute"] == "8.9" and PIN["dtype"] == "auto", "candidate_identity")
    files = meta["files"]
    require(files.keys() == EXPECTED and len(files) == 15, "snapshot_members")
    for name, spec in files.items():
        key = "sha256" if name in (MAIN, AUX, "tokenizer.json") else "git_blob"
        require(spec.keys() == {"bytes", key} and type(spec["bytes"]) is int and 0 < spec["bytes"] <= TOTAL,
                "snapshot_member")
    require(sum(s["bytes"] for s in files.values()) == TOTAL, "snapshot_size")
    existing = primary.expected_files()
    require({k for k in files if existing.get(k) == files[k]} == SHARED, "tokenizer_changed")
    return files


def metadata(target):
    def read(name):
        return json.loads((target / name).read_bytes())

    cfg, codec = read("config.json"), read("tokenizer_config.json")
    text, quant = cfg["text_config"], cfg["quantization_config"]
    require(cfg["architectures"] == ["Qwen3_5ForConditionalGeneration"]
            and not any(x.get("auto_map") for x in (cfg, text, codec))
            and cfg["model_type"] == "qwen3_5" and text["model_type"] == "qwen3_5_text"
            and text["dtype"] == "bfloat16" and text["hidden_size"] == 4096
            and text["num_key_value_heads"] == 4 and text["head_dim"] == 256
            and text["layer_types"] == (["linear_attention"] * 3 + ["full_attention"]) * 8
            and text["max_position_embeddings"] >= 8192 and not text["tie_word_embeddings"]
            and codec["tokenizer_class"] == "Qwen2Tokenizer" and codec["model_max_length"] >= 8192
            and codec["eos_token"] == "<|im_end|>", "candidate_architecture")
    card = (target / "README.md").read_text(encoding="utf8").split("---", 2)
    require(len(card) == 3 and not card[0].strip() and "license: apache-2.0" in card[1].splitlines(),
            "candidate_license")
    require(quant["quant_method"] == "compressed-tensors" and quant["format"] == "float-quantized"
            and quant["quantization_status"] == "compressed" and quant["kv_cache_scheme"] is None
            and set(quant["config_groups"]) == {"group_0"}, "candidate_format")
    group = quant["config_groups"]["group_0"]
    require(group["targets"] == ["Linear"] and group["output_activations"] is None
            and group["format"] == quant["format"], "candidate_targets")
    for name, strategy, dynamic in (("weights", "channel", False), ("input_activations", "token", True)):
        spec = group[name]
        require(spec["num_bits"] == 8 and spec["type"] == "float" and spec["symmetric"] is True
                and spec["strategy"] == strategy and spec["dynamic"] is dynamic
                and spec["group_size"] is None and spec["block_structure"] is None, "candidate_scaling")
    index = read("model.safetensors.index.json")
    mapping = index["weight_map"]
    require(len(mapping) == 903 and set(mapping.values()) == {MAIN, AUX}
            and all((shard == AUX) == key.startswith("mtp.") for key, shard in mapping.items()),
            "candidate_index")
    # This upstream index includes the two complete safetensors headers in its total_size.
    files = expected_files()
    require(index["metadata"]["total_size"] == files[MAIN]["bytes"] + files[AUX]["bytes"], "candidate_total")
    return mapping


def scaled_layers(header):
    weights = {k.removesuffix(".weight") for k, v in header.items() if v["dtype"] == "F8_E4M3"}
    scales = {k.removesuffix(".weight_scale") for k in header if k.endswith(".weight_scale")}
    require(len(weights) == 128 and weights == scales, "candidate_pairs")
    for prefix in weights:
        value, scale = header[prefix + ".weight"], header[prefix + ".weight_scale"]
        require(prefix.startswith("model.language_model.layers.") and scale["dtype"] == "BF16"
                and len(value["shape"]) == 2 and scale["shape"] == [value["shape"][0], 1],
                "candidate_scale_shape")


def validate_snapshot(target):
    mapping = metadata(target)
    for shard, count, payload in ((MAIN, 888, 13_520_091_616), (AUX, 15, 486_581_248)):
        names = {k for k, v in mapping.items() if v == shard}
        header, size = primary.tensor_layout(target / shard, names, fp8=shard == MAIN)
        require(len(header) == count and size == payload, "candidate_layout")
        if shard == MAIN:
            scaled_layers(header)
        else:
            require(all(v["dtype"] == "BF16" for v in header.values()), "candidate_auxiliary")


NAME = "kestrel-9b-candidate"
# Derived from the upstream payload digests and the independently checked metadata files.
MEDIA_PIN = "6ba19800a4c94b8737793c055b3f6ebf0c5c5e3049784c6a7506e4f4a2d03107"
STORED_BYTES = 13_520_091_616 + 486_581_248


def resolve(folder):
    """Resolve the prequantized profile with the installed SDK, offline and without loading weights."""
    from . import fp8_probe, runtime_worker

    fp8_probe.inventory()
    args = runtime_worker.args_for(folder)
    args.dtype = PIN["dtype"]
    args.served_model_name = [NAME]
    # Let vLLM read the artifact's own quantization method. Never request online conversion.
    config = runtime_worker.resolve_profile(args)
    verify_engine(config)
    return config


def verify_engine(config):
    model = config.model_config
    require(model.quantization == "compressed-tensors" and model.served_model_name == NAME
            and config.quant_config is not None and config.quant_config.get_name() == "compressed-tensors"
            and config.quant_config.get_min_capability() <= 89
            and model.hf_text_config.hidden_size == 4096 and model.hf_text_config.num_hidden_layers == 32,
            "candidate_engine")

class Series:
    """The local K26 pipe may consume P01 to P10 once, followed by one separate pressure control."""

    def __init__(self):
        self.position = 0

    def claim(self, op, payload):
        from . import context_limit, fixture

        if self.position == len(INPUTS):
            require(op == "boundary", "candidate_pressure_only")
            context_limit.control(payload)
        else:
            require(op == "generate" and 0 <= self.position < len(INPUTS), "candidate_closed")
            require(sha256(fixture.encode(payload) + b"\n").hexdigest() == INPUTS[self.position],
                    "candidate_input")
        self.position += 1


# SHA-256 of each canonical synthetic validation request plus LF in GPU-K25-014 order.
# The host independently checks the family hash against the reviewed Mac blob.
INPUTS = (
    "01a7bba6cc28691c457d1537bd5d25c4b48b7cdc55059777c91449aa787a3cd5",
    "80f714d749de7a9581e6284eee0b5cbf721500d9a1e07bf41f323622a3189ef4",
    "d11d38739675f05bba227a2d11422e157aa8fba8d3a4dacd1d765ee601b625df",
    "4853b394ab966536423e29a194a4f072028429907820a8f61645071001df1494",
    "1afdafdab9e4c5fd3c4644c9f7e32b27c24478f04e142ef9dc84c10be0e8f8fd",
    "9b36977a32015de99760fae16acef60f3bfd34be4b19c9955a11d3e348a743e6",
    "63bc1a071ca801a593606519eb485ec67895667b0f70b405e87cf3c0e18c8f01",
    "5d1a198d57e97d89be2b997382a39980c21d6165352a304fa6721979e1ff34cf",
    "405a96c573a1fda3d8ff8551712bd2909d40184669861b3c5927d4a0e9d888e7",
    "0da8026bc335de8767c5817dd96895ffee8aae3da6211b8883cb081add8ce520",
)
