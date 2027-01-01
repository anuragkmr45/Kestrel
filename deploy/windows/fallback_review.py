"""MAC-R11-001. Check frozen Git objects and the K22 validation fixture. Never score holdout."""
import argparse
from hashlib import sha256
import json
import sys

from . import coordination as peer
from .coordination import Invalid, require
from .journey_review import FIXTURE_SHA

FREEZE = "8c17d802fddbb8ed21f8c5976972b128f245faae"
PIN = "24ec9411b58435f02b838b309157ad1e924b61cd69d105e668faa1bca568afa8"
FAMILIES = "33ecfb5582f4b8a316253a5da6659dc07b0e15ad03b8621193f9faa1f2bb1eb1"
ROOT = "eval/fallback/v1/"
# A manifest entry is a label, never a filesystem path or command argument.
FILES = {
    "retrieval.json": ROOT + "retrieval.json",
    "holdout.json": ROOT + "holdout.json",
    "../../sales/v1/critical.json": "eval/sales/v1/critical.json",
    "../../sales/v1/families.json": "eval/sales/v1/families.json",
}


def inputs(read):
    manifest = read(ROOT + "SHA256SUMS")
    require(sha256(manifest).hexdigest() == PIN, "changed_manifest")
    lines = manifest.decode("ascii").splitlines()
    require(len(lines) == len(FILES), "incomplete_freeze")
    pins = []
    for label, line in zip(FILES, lines, strict=True):
        digest, _, name = line.partition("  ")
        require(name == label, "unexpected_file")
        pins.append(digest)
    require(pins[2:] == [FIXTURE_SHA, FAMILIES], "changed_k04")
    for path, digest in zip(FILES.values(), pins, strict=True):
        raw = read(path)
        require(sha256(raw).hexdigest() == digest, "changed_freeze")
        if path == FILES["retrieval.json"]:
            validation = raw
    # The other three blobs never enter a parser, tokenizer, transcript or model.
    return peer.document(validation)


def validation_summary(doc):
    """Compare against the two permitted paths in the reviewed synthetic sales catalogue."""
    require(doc.get("revision") == "sales-fallback-v1" and doc.get("reference") == "K22"
            and doc.get("role") == "business_analyst" and doc.get("scope") == "india:v1"
            and doc.get("fixture") == "synthetic-sales-v1", "unexpected_scope")
    allowed = {"product_id": "product", "business_day": "time"}
    exact = {"net_revenue": "net_revenue", "sales amount": "net_revenue",
             "product_id": "product_id", "business_day": "business_day"}
    lexical = {"eligible deductions": "net_revenue", "net revenue": "net_revenue",
               "product identifier": "product_id", "invoice date": "business_day"}
    byte_counts = {}
    for column, label in allowed.items():
        path = ["net_revenue", 5, "certified.daily_sales", 1, column, 1, "requires", "contains", {}, {}]
        expected = json.dumps(path, separators=(",", ":"))
        require(json.dumps(doc["paths"][label], separators=(",", ":")) == expected, "changed_path")
        byte_counts[label] = len(expected.encode("utf-8"))
    seen = set()
    complete = repairs = 0
    for name, source, target, expected, count in doc["cases"]:
        require(name not in seen, "duplicate_case")
        seen.add(name)
        # A scoped exact binding survives repair of the other term.
        metric, column = (exact.get(term, lexical.get(term)) for term in (source, target))
        path = allowed.get(column) if metric == "net_revenue" else None
        repair = int(source not in exact or target not in exact or path is None)
        require(path == expected and type(count) is int and count == repair, "unexpected_outcome")
        complete += int(path is not None)
        repairs += repair
    require((len(seen), complete, repairs) == (10, 6, 7), "incomplete_validation")
    return dict(complete=complete, abstentions=len(seen) - complete, repairs=repairs,
                peak_utf8_bytes=max(byte_counts.values()), holdout_scored=False, live_model=False)


def review(sha):
    peer.require_reviewed(sha, FREEZE)

    def read(path):
        entry = peer.git("ls-tree", "-lz", sha, "--", path)
        meta, _, name = entry.partition(b"\t")
        require(name == path.encode("ascii") + b"\0", "missing_object")
        mode, kind, oid, size = meta.split()
        require(mode == b"100644" and kind == b"blob" and 0 < int(size) <= 65536, "invalid_object")
        return peer.git("cat-file", "blob", oid.decode("ascii"))

    return {"peer": sha, "manifest": PIN, **validation_summary(inputs(read))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", default=FREEZE, help="Reviewed Mac freeze commit or descendant")
    try:
        print(json.dumps(review(parser.parse_args().commit), sort_keys=True))
    except (Invalid, ValueError, KeyError, OSError, TypeError, RecursionError) as exc:
        sys.exit("Fallback review stopped " + (str(exc) if isinstance(exc, Invalid) else "invalid_evidence"))
