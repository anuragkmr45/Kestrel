"""CPU-only synthetic MAC-K22-001 component size diagnostic. No database, model or service."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from . import checks_image as engine, gpu_kit, pilot_gates, stage_model
from .fixture import PROFILE, Rejected, encode
from .gpu_kit import require
from .token_budget import load_local, rendered, section_size

FILES = stage_model.TOKENIZER_FILES
# Synthetic path projection from MAC-K22-001. No catalogue query or authorization here.
SALES = ["net_revenue", 5, "certified.daily_sales", 1, "product_id", 1, "requires", "contains", {}, {}]
LEAVES = (4, 9, 37, 107, 952, 1212, 2921, 4212, 8021, 10000)


def metadata_path(leaf):
    if type(leaf) is not int or leaf not in LEAVES:
        raise ValueError("fixture_leaf")
    return [f"table_{leaf}", 1, f"table_{leaf // 2}", 1, f"table_{leaf // 4}", 1,
            "approved_join", "approved_join", {"left": "col_1", "right": "col_2"},
            {"left": "col_1", "right": "col_2"}]


def check_fixture(bundle, leaf):
    reference = SALES if leaf is None else metadata_path(leaf)
    if encode(bundle) != encode(reference):
        raise ValueError("clarify_missing_evidence")
    if len(encode(bundle)) > PROFILE["allocations"]["schema"]:
        raise ValueError("stub_budget")


def measure(tokenizer):
    counts, sizes = [], []
    sales = {}
    for leaf in (None, *LEAVES):
        bundle = list(SALES) if leaf is None else metadata_path(leaf)
        check_fixture(bundle, leaf)
        tokens = section_size(tokenizer, "schema", bundle)
        if leaf is None:
            sales = {"schema_tokens": tokens, "bytes": len(encode(bundle))}
        else:
            counts.append(tokens)
            sizes.append(len(encode(bundle)))
        for broken in (bundle[:2] + bundle[4:], bundle[:-1], bundle[4:6] + bundle[2:4] + bundle[:2] + bundle[6:]):
            try:
                check_fixture(broken, leaf)
            except ValueError as error:
                require(str(error) == "clarify_missing_evidence", "wrong_rejection")
            else:
                raise ValueError("evidence_loss")
    try:
        section_size(tokenizer, "schema", [metadata_path(10000)] * 96)
    except Rejected as error:
        require(error.code == "input_budget", "wrong_budget_rejection")
    else:
        raise ValueError("oversize_accepted")
    # A repeated neutral unit avoids retaining any natural-language prompt in test reports.
    cap = PROFILE["input_cap"]
    filler, system = " x", "K22"
    prefix = len(rendered(tokenizer, system, filler, PROFILE["output_cap"])) - 1
    near = filler * (cap - prefix)
    size = len(rendered(tokenizer, system, near, PROFILE["output_cap"]))
    require(size == cap, "not_exact_boundary")
    try:
        rendered(tokenizer, system, near + filler, PROFILE["output_cap"])
    except Rejected as error:
        require(error.code == "input_budget", "wrong_boundary_rejection")
    else:
        raise ValueError("overflow_accepted")
    require(max(sizes) == 145 and len(counts) == 10, "fixture_drift")
    rows = {"sales": sales, "metadata": {"paths": len(counts), "max_bytes": max(sizes),
                                         "min_tokens": min(counts), "max_tokens": max(counts)}}
    return {"cases": rows, "rendered_limit": size, "output_allowance": PROFILE["output_cap"],
            "oversize_rejected": True, "incomplete_rejected": True}


def copy_checked(source, target, *, challenger=False):
    require(source == source.resolve(strict=True), "bad_tokenizer_path")
    if challenger:
        from . import challenger_profile
        require(source.name == challenger_profile.REVISION, "unexpected_candidate")
        files = challenger_profile.expected_files()
    else:
        files = stage_model.expected_files()
    target.mkdir()
    for name in FILES:
        original = source / name
        spec = files[name]
        stage_model.verify_file(original, spec)
        shutil.copyfile(original, target / name)
        stage_model.verify_file(target / name, spec)


def run():
    pilot_gates.check("K22")
    gpu_kit.inspect_local()
    store = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development"
    source = store / "models" / stage_model.PIN["revision"]
    with tempfile.TemporaryDirectory(prefix="kestrel-tokens-") as folder:
        root = Path(folder).resolve()
        require(not root.is_relative_to(engine.ROOT), "external_temp")
        copy_checked(source, root / "tokenizer")
        work = root / "work"
        inputs = ("contracts/workflow.json", "examples/agent.json", "deploy/windows/Dockerfile.checks",
                  "deploy/windows/runtime.json", "deploy/windows/checks.lock", "deploy/windows/qwen4b.files.json")
        modules = ("catalogue_tokens", "checks_image", "stage_model", "gpu_kit", "readiness", "fixture",
                   "token_budget", "pilot_gates", "coordination")
        engine.copy_inputs(work, inputs + tuple(f"deploy/windows/{name}.py" for name in modules)
                           + ("checks/queue.py",))
        command = ["docker", "run", "--rm", "--network=none", "--pull=never", "--read-only",
                   "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
                   "--workdir=/work", "--memory=3g", "--memory-swap=3g", "--pids-limit=96", "--cpus=2",
                   "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m", "--env=HOME=/tmp",
                   "--env=TOKENIZERS_PARALLELISM=false", "--env=OMP_NUM_THREADS=1",
                   "--env=HF_HUB_OFFLINE=1", "--env=HF_HUB_DISABLE_TELEMETRY=1",
                   "--env=VLLM_NO_USAGE_STATS=1", "--env=CUDA_VISIBLE_DEVICES=",
                   engine.mount(root / "tokenizer", "/tokenizer"), engine.mount(work, "/work"),
                   "--entrypoint=python3", gpu_kit.DIGEST, "-B", "-m", "deploy.windows.catalogue_tokens",
                   "--receiver"]
        result = subprocess.run(command, capture_output=True, timeout=180)
        if result.returncode:
            types = ("ImportError", "KeyError", "ModuleNotFoundError", "ValueError", "TypeError",
                     "RuntimeError", "FileNotFoundError", "PermissionError", "OSError")
            kind = next((v for v in types if v.encode() in result.stderr), "receiver_error")
            raise ValueError("tokenizer_" + kind)
        return gpu_kit.parse(result.stdout)


if __name__ == "__main__":
    if sys.argv[1:] == ["--receiver"]:
        require({p.name for p in Path("/tokenizer").iterdir()} == set(FILES), "tokenizer_only")
        require({p.name for p in Path("/sys/class/net").iterdir()} == {"lo"}, "network")
        require(not Path("/dev/dxg").exists() and not Path("/dev/nvidia0").exists(), "unexpected_device")
        print(json.dumps(measure(load_local("/tokenizer")), sort_keys=True))
    elif not sys.argv[1:]:
        print(json.dumps(run(), sort_keys=True))
    else:
        sys.exit("No additional arguments for the host probe")
