"""K35 packager-only comparison of current and prior sources. No checkout or execution."""

import re
import subprocess

from scripts.portable.images import ROOT, check, release, sha
from scripts.portable.inputs import RECEIVER_INPUTS, verify_inputs

# In the earlier reader these tracked files have deliberately different bytes.
ORIGINALS = frozenset(
    {
        "apps/web/app/page.tsx",
        "apps/web/lib/api/generated/client.ts",
        "apps/web/lib/api/generated/schemas.json",
        "apps/web/lib/api/transport.ts",
        "contracts/openapi.yaml",
        "src/kestrel/control/pages.py",
        "src/kestrel/http/generated/client.py",
    }
)
ABSENT = "apps/web/lib/turn-window.ts"
ADDITION = "db/015_turn_order.sql"


def git(*args):
    return subprocess.run(
        ["git", "--no-replace-objects", "--literal-pathspecs", *args],
        cwd=ROOT,
        capture_output=True,
        check=True,
        timeout=15,
    ).stdout


def tree(revision, paths):
    """Inspect only named release paths. Reject links, directories and oversized blobs."""
    check(re.fullmatch(r"[0-9a-f]{40}", revision), "full commit")
    check(git("cat-file", "-t", revision) == b"commit\n", "source object")
    records = git("ls-tree", "-l", "-z", revision, "--", *sorted(paths))
    result = {}
    for line in records.removesuffix(b"\0").split(b"\0"):
        meta, raw = line.split(b"\t", 1)
        name = raw.decode("ascii")
        mode, kind, oid, size = meta.decode("ascii").split()
        check(
            name in paths
            and name not in result
            and mode in ("100644", "100755")
            and kind == "blob"
            and re.fullmatch(r"[0-9a-f]{40}", oid)
            and size.isdecimal()
            and 0 <= int(size) <= 8 * 1024**2,
            "source metadata",
        )
        data = git("cat-file", "blob", oid)
        check(len(data) == int(size), "source length")
        result[name] = sha(data)
    return result


def compare(doc, current, previous):
    inputs = doc["inputs"]
    updates = set(doc["api_overlay"]) | set(doc["web_overlay"]) | set(doc["history_overlay"])
    backports = set(doc["rollback_overlay"])
    check(
        doc["source"] != doc["previous"]
        and ADDITION in backports
        and backports <= updates <= inputs.keys(),
        "source selection",
    )
    # The receiver independently authenticates every overlay byte against inputs.
    check(current.keys() == inputs.keys(), "current source inventory")
    check(all(current[k] == v or k in updates for k, v in inputs.items()), "unlisted current change")
    check(previous.keys() == inputs.keys() - {ABSENT, ADDITION}, "prior source inventory")
    check(not ORIGINALS & backports and ABSENT not in backports, "preserved API")
    differences = {k for k, v in previous.items() if k not in backports and inputs[k] != v}
    check(differences == ORIGINALS, "unexpected prior difference")
    return len(inputs), len(backports), len(differences)


def main():
    doc = release()
    verify_inputs()
    names = set(doc["inputs"])
    result = compare(doc, tree(doc["source"], names), tree(doc["previous"], names))
    print("PASS K35 source inputs, backports and original differences", *result)
    print(
        "PASS receiver subset and distinct files",
        len(RECEIVER_INPUTS),
        len(names | RECEIVER_INPUTS.keys()),
    )


if __name__ == "__main__":
    main()
