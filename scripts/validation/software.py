"""Build a private installed-component inventory from a previously verified Linux image."""

import argparse
import json
import re
from pathlib import Path

from scripts.validation.project import docker

# Report paths relative to installed packages, never environment, user or connection settings.
INSPECT = r"""
import hashlib,importlib.metadata as md,json,pathlib,subprocess
packages=[]
for dist in md.distributions():
    m=dist.metadata
    license=m.get("License-Expression") or m.get("License") or ""
    if not license or len(license)>120 or "\n" in license:
        license=" | ".join(c.split(" :: ")[-1] for c in m.get_all("Classifier",[]) if c.startswith("License :: ")) or "review distribution"
    notices=[]
    for f in dist.files or []:
        if f.name.lower().startswith(("license","copying","notice","copyright")) and ".." not in f.parts:
            path=pathlib.Path(f.locate())
            if path.is_file() and not path.is_symlink():
                with path.open("rb") as stream:
                    notices.append({"name":str(f),"sha256":hashlib.file_digest(stream,"sha256").hexdigest()})
    packages.append({"name":m["Name"],"version":dist.version,"license":license,"notices":sorted(notices,key=lambda n:n["name"])})
system=[]
for row in subprocess.check_output(["dpkg-query","-W","-f="+chr(36)+"{Package}\t"+chr(36)+"{Version}\n"],text=True).splitlines():
    name,version=row.split("\t")
    notice=pathlib.Path("/usr/share/doc")/name/"copyright"
    item={"name":name,"version":version}
    if notice.is_file():
        with notice.open("rb") as stream:item["copyright"]=hashlib.file_digest(stream,"sha256").hexdigest()
    system.append(item)
print(json.dumps({"python":sorted(packages,key=lambda p:p["name"]),"system":sorted(system,key=lambda p:p["name"])}))
"""


def isolated(ref, entrypoint, *args):
    if not re.fullmatch("sha256:[0-9a-f]{64}", ref):
        raise ValueError("Supply the verified local manifest digest")
    return docker(
        "run",
        "--rm",
        "--pull",
        "never",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--network",
        "none",
        "--pids-limit",
        "48",
        "--memory",
        "384m",
        "--cpus",
        "1",
        "--entrypoint",
        entrypoint,
        ref,
        *args,
    ).stdout


def inventory(ref):
    return {"image": ref, **json.loads(isolated(ref, "python", "-IB", "-c", INSPECT))}


def system_inventory(ref):
    """Debian notices for the two runtime images without a Python interpreter."""
    rows = isolated(
        ref,
        "/bin/sh",
        "-ec",
        r"""
dpkg-query -W -f='${Package} ${Version}\n' | while read -r package version; do
    doc="/usr/share/doc/$package/copyright"
    pin=absent
    if [ -f "$doc" ]; then
        pin=$(sha256sum < "$doc")
        pin=${pin%% *}
    fi
    printf '%s %s %s\n' "$package" "$version" "$pin"
done
""",
    )
    result = {}
    for row in rows.decode().splitlines():
        name, version, pin = row.split()
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9.+-]+", name)
            or name in result
            or not re.fullmatch(r"[a-f0-9]{64}|absent", pin)
        ):
            raise ValueError("Unexpected installed package record")
        result[name] = {"name": name, "version": version, "copyright": pin}
    if not result:
        raise ValueError("Missing installed packages")
    return {"image": ref, "system": [result[key] for key in sorted(result)]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("digest")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    info = inventory(args.digest)
    with args.output.open("x") as out:
        json.dump(info, out, sort_keys=True, ensure_ascii=True, indent=2)
        out.write("\n")
    print("Captured", len(info["python"]), "Python and", len(info["system"]), "OS packages")
