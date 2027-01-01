"""Optional native Windows integration test. No GPU attachment, port, weights or host mounts."""
import asyncio
from uuid import uuid4
from unittest.mock import patch

from deploy.windows import gpu_kit, resident
from deploy.windows.gpu_kit import require


CHILD = """
import os, pathlib, sys
if (os.geteuid() != 65534 or pathlib.Path("/dev/dxg").exists()
        or pathlib.Path("/dev/nvidia0").exists()
        or {p.name for p in pathlib.Path("/sys/class/net").iterdir()} != {"lo"}):
    raise SystemExit(2)
if sys.stdin.buffer.readline() != b"probe\\n":
    raise SystemExit(3)
print("ready", flush=True)
sys.stdin.buffer.readline()
"""


async def run_case(forced):
    label = uuid4().hex
    name = "kestrel-pipe-check-" + uuid4().hex
    with patch.object(resident, "NAME", name):
        require(not resident.existing(), "name_in_use")
        child = await asyncio.create_subprocess_exec(
            "docker", "run", "--rm", "-i", "--pull=never", "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--log-driver=none",
            "--user=65534:65534", "--cpus=1", "--memory=128m", "--memory-swap=128m", "--pids-limit=32",
            "--name=" + name, "--label=" + resident.LABEL + "=" + label,
            "--entrypoint=python3", gpu_kit.DIGEST, "-B", "-I", "-c", CHILD,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            child.stdin.write(b"probe\n")
            await child.stdin.drain()
            require(await asyncio.wait_for(child.stdout.readline(), 30) == b"ready\n", "startup")
            cid = resident.existing()
            resident.identity(cid, label)
            try:
                resident.retire(uuid4().hex)
            except ValueError as exc:
                require(str(exc) == "container_identity", "unexpected_guard")
            else:
                raise RuntimeError("foreign_label_accepted")
            require(resident.existing() == cid, "wrong_job_stopped")
            if forced:
                await asyncio.to_thread(resident.retire, label)
        finally:
            child.stdin.close()
            await asyncio.wait_for(child.wait(), 25)
        require(not resident.existing(), "cleanup")
        require(child.returncode != 0 if forced else child.returncode == 0, "exit_status")
        print("PASS", "bounded stop" if forced else "stdin EOF", "wrong label rejected, no container remains")


async def main():
    gpu_kit.inspect_local()
    await run_case(False)
    await run_case(True)


if __name__ == "__main__":
    asyncio.run(main())
