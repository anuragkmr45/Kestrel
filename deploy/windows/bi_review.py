"""Independent K27 review of ARM64 Superset receipts. No layers, database or remote code."""
import argparse
from hashlib import sha256
import json
import re
import subprocess
import sys

from . import coordination, gpu_kit, offline_manifest
from .gpu_kit import require

REVIEW = "705b7a5cf2cbb22846207cfdbc6e564420c926e2"
FINAL = "467dc81e8dd7ff31000b330810f39cd0c95f4376"
CONNECTOR = "8f8544b092a29a6ddd72f3556a9fcf249ec412e10ad28be6a0c0d948924f2212"
RUNTIME = {
    "Connector": "psycopg2-binary 2.9.9 · CPython 3.12 manylinux2014 aarch64 · 2851283 bytes",
    "Wheel SHA-256": CONNECTOR,
    "Wheel LICENSE SHA-256": "9614b85dfc9a72c5b2ca33144c1d7e1ed3b1c297459d9fb28a6a5762c2e8d71b",
    "Build index": "0f855e148da49debaafa754b367036b0a02d0bfb390b82d45ae06e9d91b18826",
    "Single-platform manifest": "9236a71d07eb1b7cb02067afc9b9b13a98dc3e8db4ddfe33e1cf1591236e596a",
    "Config": "b9a3170d70eb11c2b695c412dd64538fb0359c53831bd605da20cd5259debcff",
    "Private tar": "318416384 bytes · SHA-256 5d633e9e74b6799f514e56aaa95d0a095b7d153c85f8543984525278d7c07dba",
    "OS and Python inventory": "SHA-256 9db452613909a2f1d630488584643714d38e4ff407e718e015e4b907b44f0e74"
                               " · 134 OS packages and 159 unique Python name/version pairs",
    "Layers": "33 references, 30 distinct, 318359334 compressed bytes",
}
BASE = "apache/superset:6.1.0-py312"
MAC = {
    "digest": "sha256:dbc725166a2000c85b28ccef3a98bf696114d439fdc68692a3700b5c9c009242",
    "config": "sha256:7a84c6744151105c34c0b572976a3200d665ad3d1545142b38cfa0685d0a13c3",
    "layer_references": 29, "unique_layers": 27, "compressed_bytes": 315381440,
}
RECEIVER = {
    "Archive bytes": "315447296",
    "Archive SHA-256": "ceb0886808686bce8df52dddde560b5207868530054c6f5906b71e36ff877ad4",
    "Platform SHA-256": MAC["digest"][7:],
    "Config SHA-256": MAC["config"][7:],
    "Layer references / distinct / compressed bytes": "29 / 27 / 315381440",
}


def profile():
    spec = offline_manifest.bi_spec()
    require(spec["format"] == 2 and spec["platform"] == "linux/amd64", "wrong_kit")
    win, = spec["images"]
    require(BASE == "apache/superset:" + win["version"] and win["license"] == "Apache-2.0"
            and win["python"].startswith("3.12.") and spec["connector"]["version"] == "2.9.9", "version")
    return win


def compare(record, report):
    win = profile()
    windows_pin = win["origin"].split("@")[1]
    require(record == {"source": BASE, "index": win["index"],
                       "platforms": {"arm64": MAC["digest"], "amd64": windows_pin}}
            and len({windows_pin, win["index"], MAC["digest"]}) == 3, "platform_lock")
    expected = dict(RECEIVER, **{"Release revision": win["release_revision"]})
    compare_rows(report, expected)


def compare_rows(report, expected):
    cells = {}
    for key, value in re.findall(r"^\| ([^|\n]+) \| ([^|\n]+) \|$", report, flags=re.M):
        require(key not in cells, "duplicate_receipt")
        cells[key] = value
    require(all(cells.get(k) == v for k, v in expected.items()), "receiver_record")


def compare_final(report, requirements, recipe):
    compare_rows(report, RUNTIME)
    connector = offline_manifest.bi_spec()["connector"]
    lines = [s.strip().removesuffix("\\").strip() for s in requirements.splitlines()
             if s.strip() and not s.lstrip().startswith("#")]
    require(len(lines) == 3 and lines[0] == "psycopg2-binary==" + connector["version"]
            and set(lines[1:]) == {"--hash=sha256:" + h for h in (CONNECTOR, connector["sha256"])},
            "connector_lock")
    base = "FROM " + BASE + "@" + profile()["index"] + " AS "
    require([line for line in recipe.splitlines() if line.startswith("FROM ")]
            == [base + "connector", base + "runtime"], "base_identity")


def checked(read, pin):
    raw = read(pin)
    require(0 < len(raw) <= 1024**2 and "sha256:" + sha256(raw).hexdigest() == pin, "descriptor_bytes")
    return gpu_kit.parse(raw)


def platforms(index, arch, pin):
    found = [d for d in index["manifests"] if d.get("platform", {}).get("os") == "linux"
             and d["platform"].get("architecture") == arch]
    require(len(found) == 1 and found[0]["digest"] == pin, "platform_selection")


def verify_layers(manifest, profile):
    require(manifest["config"]["digest"] == profile["config"]
            and len(manifest["layers"]) == profile["layer_references"], "config_or_count")
    sizes = {}
    for item in manifest["layers"]:
        name, size = item["digest"], item["size"]
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", name) and type(size) is int and size > 0
                and sizes.setdefault(name, size) == size, "layer_identity")
    require(len(sizes) == profile["unique_layers"]
            and sum(sizes.values()) == profile["compressed_bytes"], "layer_totals")


def upstream(pin):
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", pin), "descriptor_pin")
    return subprocess.run(["docker", "buildx", "imagetools", "inspect", "--raw", "apache/superset@" + pin],
                          check=True, timeout=45, capture_output=True).stdout


def review(registry=False):
    coordination.require_reviewed(FINAL, REVIEW)

    def blob(path):
        return coordination.git("cat-file", "blob", FINAL + ":" + path)

    lock = coordination.document(blob("deploy/docker/images.lock.json"))
    record = blob("parallel/mac/handoffs/bi-archive.md").decode("utf8")
    compare(lock["bi"], record)
    compare_final(record, blob("deploy/docker/superset/requirements.txt").decode("utf8"),
                  blob("deploy/docker/superset/Dockerfile").decode("utf8"))
    if registry:
        gpu_kit.checks_image.require_local()
        win = profile()
        index = checked(upstream, win["index"])
        for arch, pin, shape in (("arm64", MAC["digest"], MAC), ("amd64", win["origin"].split("@")[1], win)):
            platforms(index, arch, pin)
            verify_layers(checked(upstream, pin), shape)
    return dict(reviewed=FINAL, base_receipt_matched=True, registry_descriptors=3 if registry else 0,
                windows_imported=False, mac_bytes_verified_locally=False, connector_pins_matched=True,
                receiver_receipt_matched=True,
                grants_issued=False, writes_enabled=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--registry", action="store_true", help="Check three upstream descriptors without pulling layers")
    try:
        print(json.dumps(review(cli.parse_args().registry), sort_keys=True))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, coordination.Invalid):
        sys.exit("BI review held. Recheck source, receiver and architecture.")
