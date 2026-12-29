"""MAC-K35-003. Cross-check Git blobs only. No peer checkout, imports, media or execution."""
import ast
from hashlib import sha256
import json
import re

from deploy.windows import bi_review, coordination as peer

RECEIVER = "f6b631279b5891267b954d33bb003ef3454dd7b5"
SOURCE = "d231e0142f7e4a2c2904111ba7f1c46dcd43be52"
PREVIOUS = "95a9c3bf188abde1ab4686cafac5b77d697b0e3d"
DESCRIPTOR = "deploy/docker/releases/mac-0.3.0-arm64.json"
PIN = "31a8fefb2b8a2094f8488abc7659d3ed142c215493ea5da291f3fc0a0ef570e5"
# Independently pin all six host-side inputs in the original release, outside the media descriptor.
RECOVERY = {
    "scripts/validation/restore.yaml": "38c7c452834f323156d1d43fd8e6d6f3b2cf97dda1620be125dc5648efbebcfb",
    "scripts/validation/native_access.py": "554bf2802bd5613b1e13089007c6c9fc41e6d20500618023dfd000ed64580393",
    "scripts/validation/retained.sql": "f2c001a373621e938ffa353ea921fd313ac5db47e2c65dc3781bdc21a6bd390e",
    "apps/web/scripts/live.mjs": "d76df173fb7299061c7338be2a207440b976974cd4fd0abcd8fbfd078d893441",
    "apps/web/scripts/boards.mjs": "26e2044e812b20fa53c58134495ddd05d935c41f045583465802232bfa1a6bf2",
    "eval/sales/v1/critical.json": "5ead7df263c1ae0d3f21b7ede309418d22eac8a9a9e99d435eb0a6dce478b235",
}


def receiver_inputs(source, blobs):
    """Inspect a bounded literal as data. Reject duplicate keys and extra declarations."""
    peer.require(0 < len(source) <= 4096, "receiver_size")
    rows = [node.value for node in ast.parse(source).body if isinstance(node, ast.Assign)
            and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "RECEIVER_INPUTS"]
    peer.require(len(rows) == 1 and isinstance(rows[0], ast.Dict)
                 and len(rows[0].keys) == len(RECOVERY), "receiver_table")
    pins = ast.literal_eval(rows[0])
    expected = {name: (len(blobs[name]), digest) for name, digest in RECOVERY.items()}
    peer.require(pins == expected and all(type(length) is int for length, _ in pins.values()),
                 "receiver_pins")


def verify(raw, blobs):
    peer.require(sha256(raw).hexdigest() == PIN, "descriptor")
    doc = peer.document(raw)
    rows = doc["inputs"]
    peer.require(doc["platform"] == "linux/arm64" and doc["scope"] == "synthetic_only"
                 and doc["source"] == SOURCE and doc["previous"] == PREVIOUS
                 and len(rows) == 59 and not rows.keys() & RECOVERY.keys(), "release")
    roles = doc["images"]
    draft = bi_review.RUNTIME
    peer.require(set(roles) == {"draft", "superset", "api", "tests", "web", "postgres", "previous"}
                 and len({image[k] for image in roles.values() for k in ("index", "manifest")}) == 14
                 and roles["draft"] == dict(index="sha256:" + draft["Build index"],
                                            manifest="sha256:" + draft["Single-platform manifest"],
                                            archive=draft["Private tar"].split()[-1]), "image_roles")
    for key, expected in (rows | RECOVERY).items():
        peer.require(sha256(blobs[key]).hexdigest() == expected, "input_digest")
    control, warehouse = (doc["migrations"][name] for name in ("kestrel_control", "kestrel_warehouse"))
    migrations = control + warehouse
    block = blobs["checks/install.py"].decode().split("\nMIGRATIONS = {", 1)[1].split("\n}", 1)[0]
    peer.require(len(control) == 14 and len(warehouse) == 9 and len(set(migrations)) == 23
                 and set(migrations) <= rows.keys() and re.findall(r'"([^"]+\.sql)"', block) == migrations,
                 "migration_inventory")
    web = peer.document(blobs["apps/web/package-lock.json"])["packages"]
    peer.require("" in web and len(web) == 82, "frontend_lock")
    return migrations


def review():
    peer.require_reviewed(RECEIVER, SOURCE)
    peer.git("merge-base", "--is-ancestor", PREVIOUS, SOURCE)
    raw = peer.git("cat-file", "blob", RECEIVER + ":" + DESCRIPTOR)
    peer.require(sha256(raw).hexdigest() == PIN, "descriptor")
    pins = peer.document(raw)["inputs"] | RECOVERY
    blobs = {key: peer.git("cat-file", "blob", RECEIVER + ":" + key) for key in pins}
    migrations = verify(raw, blobs)
    source = peer.git("cat-file", "blob", RECEIVER + ":scripts/portable/inputs.py")
    receiver_inputs(source, blobs)
    for base, paths in ((SOURCE, pins), (PREVIOUS, ["checks/install.py", *migrations])):
        peer.require(not peer.git("diff", "--name-only", "--no-ext-diff", "--no-renames", base, RECEIVER,
                                  "--", *paths), "changed_snapshot")

    # Perturb only private in-memory copies, never the fetched tree or the other machine.
    for item in (None, *pins):
        trial = blobs if item is None else blobs | {item: blobs[item] + b"\0"}
        try:
            verify(raw + b" " if item is None else raw, trial)
        except peer.Invalid as error:
            peer.require(str(error) == ("descriptor" if item is None else "input_digest"), "wrong_control")
        else:
            raise peer.Invalid("missed_change")
    for name in RECOVERY:
        size = str(len(blobs[name])).encode() + b","
        for field in (size, RECOVERY[name].encode()):
            peer.require(source.count(field) == 1, "ambiguous_control")
            try:
                receiver_inputs(source.replace(field, b"1" + field), blobs)
            except peer.Invalid as error:
                peer.require(str(error) == "receiver_pins", "wrong_control")
            else:
                raise peer.Invalid("missed_receiver_change")
    return dict(receiver=RECEIVER, release_inputs=len(pins) - len(RECOVERY), recovery_inputs=len(RECOVERY),
                changed_pin_controls=2 * len(RECOVERY),
                migrations=len(migrations), changed_controls=len(pins) + 1,
                frontend_entries=81, draft_receipt_matched=True, mac_media_measured=False)


if __name__ == "__main__":
    print(json.dumps(review(), sort_keys=True))
