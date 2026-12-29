"""K27 ARM64 receiver. Compare the actual connector files to the reviewed CPython wheel."""

import argparse
import hashlib
import json
import tarfile
import zipfile
from pathlib import Path

from checks.bi_archive import REVISION
from scripts.validation.oci import digest, inspect_image, require

CONNECTOR = "8f8544b092a29a6ddd72f3556a9fcf249ec412e10ad28be6a0c0d948924f2212"
LICENSE = "9614b85dfc9a72c5b2ca33144c1d7e1ed3b1c297459d9fb28a6a5762c2e8d71b"
SITE = "app/.venv/lib/python3.12/site-packages/"
BASE = "sha256:dbc725166a2000c85b28ccef3a98bf696114d439fdc68692a3700b5c9c009242"


def connector(wheel):
    require(
        not wheel.is_symlink()
        and wheel.is_file()
        and wheel.stat().st_size == 2851283
        and digest(wheel) == CONNECTOR
    )
    result = {}
    with zipfile.ZipFile(wheel) as z:
        for f in z.infolist():
            if f.is_dir() or f.filename.endswith(".dist-info/RECORD"):
                continue
            with z.open(f) as stream:
                result[SITE + f.filename] = hashlib.file_digest(stream, "sha256").hexdigest()
    require(result[SITE + "psycopg2_binary-2.9.9.dist-info/LICENSE"] == LICENSE)
    return result


def verify(image, trusted, wheel, base):
    expected = connector(wheel)
    require(
        not base.is_symlink() and base.stat().st_size <= 1024**2 and "sha256:" + digest(base) == BASE
    )
    upstream = json.loads(base.read_bytes())["layers"]

    def examine(tar, doc, manifest, layers):
        config = doc["config"]
        labels = config["Labels"]
        require(
            config["User"] == "superset" and labels["version"] == "6.1.0" and labels["sha"] == REVISION
        )
        require(config["Entrypoint"] == ["/app/.venv/bin/python", "-IB", "/opt/kestrel/entry.py"])
        require(
            [d["digest"] for d in manifest["layers"][: len(upstream)]] == [d["digest"] for d in upstream]
        )
        found = {}
        for ref in layers[len(upstream) :]:
            with tar.extractfile(ref) as blob, tarfile.open(fileobj=blob, mode="r|*") as layer:
                for item in layer:
                    require(".wh." not in item.name and (item.isreg() or item.isdir()))
                    if item.name in expected:
                        require(item.name not in found)
                        with layer.extractfile(item) as f:
                            found[item.name] = hashlib.file_digest(f, "sha256").hexdigest()
        require(expected == found)
        return {
            "connector_files": len(found),
            "libraries": sum("/psycopg2_binary.libs/" in f for f in found),
            "connector_sha256": CONNECTOR,
            "license_sha256": LICENSE,
            "base": BASE,
        }

    return inspect_image(image, trusted, "arm64", extra=examine)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("base", type=Path)
    parser.add_argument("--trusted-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.image, args.trusted_sha256, args.wheel, args.base), sort_keys=True))
