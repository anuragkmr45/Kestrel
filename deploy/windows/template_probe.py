"""Offline CPU template checks. No arbitrary module, directory or receiver input."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

COMMON = ("contracts/workflow.json", "examples/agent.json", "deploy/windows/fixture.py",
          "deploy/windows/token_budget.py", "deploy/windows/template_probe.py")
PROGRAMS = {
    "turn_two": ("deploy/windows/turn_two.py",),
    "dynamic_budget": ("contracts/agent.schema.json", "deploy/windows/proposal.py",
                       "deploy/windows/catalogue_scope.py", "deploy/windows/dynamic_plan.py",
                       "deploy/windows/plan_labels.py", "deploy/windows/plan_periods.py",
                       "deploy/windows/plan_constraints.py", "deploy/windows/dynamic_budget.py"),
    "positive_meter": ("deploy/windows/positive_meter.py",),
    "human_meter": ("contracts/agent.schema.json", "deploy/windows/positive_meter.py",
                    "deploy/windows/human_meter.py", "deploy/windows/proposal.py",
                    "deploy/windows/context_limit.py", "deploy/windows/qualification_case.py"),
    "history_budget": ("contracts/agent.schema.json", "deploy/windows/development_cases.py",
                       "deploy/windows/proposal.py", "deploy/windows/history_budget.py"),
}


def require(ok):
    if not ok:
        raise ValueError("offline_template_probe")


def check_receiver():
    require({p.name for p in Path("/sys/class/net").iterdir()} == {"lo"})
    require(not Path("/dev/dxg").exists() and not Path("/dev/nvidia0").exists())
    require({p.name for p in Path("/tokenizer").iterdir()} ==
            {"config.json", "tokenizer_config.json", "tokenizer.json", "vocab.json", "merges.txt",
             "chat_template.jinja"})


def invoke(name):
    require(name in PROGRAMS)
    from . import catalogue_tokens, checks_image as kit, gpu_kit, stage_model

    raw = b""
    if name == "turn_two":
        from .turn_two import original
        raw = original()  # The only peer input is a verified fixed synthetic turn.
    elif name == "positive_meter":
        from . import positive_meter
        raw = b"".join(positive_meter.inputs())
        positive_meter.split(raw)
    elif name == "human_meter":
        from . import human_meter
        raw = b"".join(human_meter.inputs())
        human_meter.split(raw)
    gpu_kit.inspect_local()
    folder = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development/models" / stage_model.PIN["revision"]
    with TemporaryDirectory(prefix="kestrel-render-") as tmp:
        root = Path(tmp).resolve()
        require(not root.is_relative_to(kit.ROOT))
        catalogue_tokens.copy_checked(folder, root / "tokenizer")
        kit.copy_inputs(root / "work", COMMON + PROGRAMS[name])
        command = ["docker", "run", "--rm", "-i", "--network=none", "--pull=never", "--read-only",
                   "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
                   "--memory=3g", "--memory-swap=3g", "--cpus=2", "--pids-limit=96",
                   "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m", "--workdir=/work",
                   "--env=HOME=/tmp", "--env=HF_HUB_OFFLINE=1", "--env=HF_HUB_DISABLE_TELEMETRY=1",
                   "--env=TOKENIZERS_PARALLELISM=false", "--env=OMP_NUM_THREADS=1",
                   "--env=VLLM_NO_USAGE_STATS=1", "--env=VLLM_LOGGING_LEVEL=ERROR",
                   "--env=CUDA_VISIBLE_DEVICES=", "--env=VLLM_TARGET_DEVICE=cpu",
                   kit.mount(root / "tokenizer", "/tokenizer"), kit.mount(root / "work", "/work"),
                   "--entrypoint=python3", gpu_kit.DIGEST, "-B", "-m", "deploy.windows." + name, "--cpu"]
        result = subprocess.run(command, input=raw, capture_output=True, timeout=180)
        require(result.returncode == 0)
        return result.stdout
