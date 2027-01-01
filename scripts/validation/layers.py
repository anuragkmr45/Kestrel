"""Compare an authenticated compressed OCI graph with ordered Engine filesystem IDs."""

import gzip
import hashlib
import re

from scripts.validation.oci import PREFIX, require

LAYER = "application/vnd.oci.image.layer.v1.tar+gzip"
MAX_LAYER = 1024**3
MAX_SUM = 6 * 1024**3


def expand(file):
    """Read in 64 KiB chunks. Never extract a layer to disk."""
    digest = hashlib.sha256()
    total = 0
    with gzip.GzipFile(fileobj=file, mode="rb") as stream:
        while chunk := stream.read(65536):
            total += len(chunk)
            require(total <= MAX_LAYER)
            digest.update(chunk)
    require(total > 0)
    return "sha256:" + digest.hexdigest(), total


class Layers:
    """One bounded release check. Count every position even when compressed bytes repeat."""

    def __init__(self):
        self.seen = {}
        self.order = {}
        self.total = 0

    def capture(self, name):
        def check(tar, doc, manifest, paths):
            ids = doc["rootfs"]["diff_ids"]
            require(doc["rootfs"]["type"] == "layers" and type(ids) is list and name not in self.order)
            for desc, path, expected in zip(manifest["layers"], paths, ids, strict=True):
                require(
                    desc["mediaType"] == LAYER
                    and path == PREFIX + desc["digest"][7:]
                    and re.fullmatch("sha256:[a-f0-9]{64}", expected)
                )
                # oci.inventory has already verified each compressed member,
                # including the one in this archive when reusing cached work.
                if path not in self.seen:
                    with tar.extractfile(path) as source:
                        self.seen[path] = expand(source)
                actual, size = self.seen[path]
                require(actual == expected and self.total + size <= MAX_SUM)
                self.total += size
            self.order[name] = ids
            return {}

        return check

    def installed(self, name, values):
        require(name in self.order and self.order[name] == values)
