"""Run reviewed source/CPU-tokenizer checks in existing offline Docker images."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("tests", "tokens"))
    mode = parser.parse_args().mode
    repo = Path(__file__).resolve().parents[4]
    sys.path.insert(0, str(repo))
    from deploy.windows import catalogue_tokens, checks_image as checks, gpu_kit, runtime_worker, stage_model

    checks.require_local()
    pointer = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development/evidence/is068-v5-review-pointer.json"
    state = json.loads(pointer.read_text())
    work = Path(state["working_tree"]).resolve()
    review = Path(__file__).resolve().parent
    assert not work.is_relative_to(repo) and work.is_dir()
    if mode == "tests":
        for args in (("checks/verify.py",), ("-m", "unittest", "tests.windows.test_dynamic_plan",
                     "tests.windows.test_plan_constraints", "tests.windows.test_proposal",
                     "tests.windows.test_token_budget", "test_native")):
            checks.docker("run", *checks.LIMITS, "--network=none", "--env=PYTHONPATH=/work:/review",
                          checks.mount(work, "/work"), checks.mount(review, "/review"), checks.IMAGE,
                          "python", "-B", *args)
        return
    model = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development/models" / stage_model.PIN["revision"]
    with tempfile.TemporaryDirectory(prefix="kestrel-is068-tokenizer-") as td:
        tokenizer = Path(td) / "tokenizer"
        catalogue_tokens.copy_checked(model, tokenizer)
        command = ["docker", "run", "--rm", "--network=none", "--pull=never", "--read-only",
                   "--user=65534:65534", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                   "--workdir=/work", "--log-driver=none", "--memory=5g", "--memory-swap=5g",
                   "--cpus=2", "--pids-limit=128", "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m",
                   "--env=HOME=/tmp", "--env=OMP_NUM_THREADS=1", "--env=TOKENIZERS_PARALLELISM=false",
                   "--env=HF_HUB_OFFLINE=1", "--env=CUDA_VISIBLE_DEVICES=", "--env=NVIDIA_VISIBLE_DEVICES=void",
                   "--env=HF_HUB_DISABLE_TELEMETRY=1", "--env=VLLM_NO_USAGE_STATS=1",
                   "--env=VLLM_LOGGING_LEVEL=ERROR", "--env=PYTHONPATH=/work:/review",
                   *("--env=" + k + "=" + v for k, v in runtime_worker.NO_EXPORT.items()),
                   checks.mount(tokenizer, "/tokenizer"), checks.mount(work, "/work"), checks.mount(review, "/review"),
                   "--entrypoint=python3", gpu_kit.DIGEST, "-B", "/review/tokenizer_probe.py"]
        result = subprocess.run(command, shell=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
        if result.returncode:
            lines = result.stderr.decode(errors="replace").splitlines()
            print("CPU-only tokenizer check held:", lines[-1][:160] if lines else "receiver_failure")
            raise SystemExit(1)
        summary = json.loads(result.stdout.splitlines()[-1])
        (Path(state["area"]) / "tokenizer-result.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(summary))


if __name__ == "__main__":
    main()
