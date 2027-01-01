"""MAC-K35-004 and MAC-K35-006. Cross-check Git blobs only. No peer checkout, imports, media or execution."""
import argparse
import ast
from hashlib import sha256
import json
import re

from deploy.windows import bi_review, coordination as peer

RECEIVER = "6875e3ef45fe76b396d2545ecff78b49c5193463"
SOURCE = "9d8c8e012f3e40f03adec4d29e36c35e6caf7093"
PREVIOUS = "95a9c3bf188abde1ab4686cafac5b77d697b0e3d"
DESCRIPTOR = "deploy/docker/releases/mac-0.3.0-arm64.json"
PIN = "56c2f1aa1b21be7eba04ced3f24417b3d80007263d468bbd7423eb2a8e6bfec5"
RETIRED = "31a8fefb2b8a2094f8488abc7659d3ed142c215493ea5da291f3fc0a0ef570e5"
WEB = ["apps/web/app/page.tsx", "apps/web/next.config.ts", "deploy/docker/web/server.mjs"]
CONTROL = "scripts/validation/compose_core.py"
REFRESH = "6e345f7e13686d0eef8b78563fe2a0fea855c872"
BASE = "ecaa205aa2ee1431c3c64c5864584d178fe54b66"
REFRESH_PIN = "b2500cde02bf6f91f7677d19d746b8d8f47f70c99208ea7ec2fbc606aeaba127"
BASE_PIN = "8eb61ebf3ed226a150fde09d88a8e089bb0a8da6edc37ec0ae404410b0c66561"
API = "deploy/docker/api/Dockerfile"
COPIES = (("checks/journey.py",),
          ("eval/sales/v1/SHA256SUMS", "eval/sales/v1/critical.json", "eval/sales/v1/families.json"),
          (CONTROL, "scripts/validation/project.py", "scripts/validation/service.py"))
TESTS = frozenset(p for group in COPIES for p in group)
BASES = {"api": ["uv", "python"], "web": ["node"], "postgres": ["postgres"], "superset": ["bi", "bi"]}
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


def compare_releases(current, prior):
    """An interactive rollback must never select the retired browser."""
    old, new = prior["inputs"], current["inputs"]
    peer.require(current["web_overlay"] == WEB and set(new) == old.keys() | set(WEB[:2])
                 and {path for path in new if new[path] != old.get(path)} == set(WEB)
                 and current["migrations"] == prior["migrations"], "release_delta")
    old, new = prior["images"], current["images"]
    peer.require(new.keys() == old.keys() and {k for k in new if new[k] != old[k]} == {"web", "api", "tests"},
                 "image_delta")
    retired = {old[role][key] for role in ("api", "web", "tests") for key in ("index", "manifest")}
    peer.require(retired.isdisjoint(value for image in new.values() for value in image.values()), "retired_image")


def upstream(blobs):
    lock = peer.document(blobs["deploy/docker/images.lock.json"])
    peer.require(set(lock) == {role for roles in BASES.values() for role in roles}, "base_set")
    refs = set()
    for image in lock.values():
        choices = image["platforms"]
        peer.require(set(choices) == {"amd64", "arm64"}, "platform_set")
        refs.update([image["index"], *choices.values()])
    peer.require(len(refs) == 3 * len(lock) and all(re.fullmatch(r"sha256:[a-f0-9]{64}", s) for s in refs)
                 and lock["bi"]["platforms"]["arm64"] == bi_review.MAC["digest"], "base_platforms")
    for service, roles in BASES.items():
        file = blobs[f"deploy/docker/{service}/Dockerfile"].decode()
        external, aliases = [], set()
        for line in file.splitlines():
            if line.upper().startswith("FROM "):
                stage = re.fullmatch(r"FROM (\S+)(?: AS (\w+))?", line)
                peer.require(stage and stage[2] not in aliases, "base_stage")
                if stage[1] not in aliases:
                    external.append(stage[1])
                if stage[2]:
                    aliases.add(stage[2])
        peer.require(external == [lock[k]["source"] + "@" + lock[k]["index"] for k in roles], "base_images")
    return len(lock)


def test_stage(blobs, old, new):
    """A changed receiver test also enters the tests image, outside the browser inputs."""
    recipe = blobs["deploy/docker/api/Dockerfile"].decode().split("FROM application AS tests\n", 1)
    peer.require(len(recipe) == 2 and CONTROL not in recipe[0] and CONTROL in recipe[1].split("\nFROM ")[0]
                 and "!" + CONTROL in blobs[".dockerignore"].decode().splitlines(), "test_stage")
    peer.require(old != new and b"form-action 'none'" in new and CONTROL not in blobs,
                 "review_test_source")
    return sha256(new).hexdigest()


def pinned_copies(blobs, receiver):
    """Compare the three literal COPY groups as data, including their final destinations."""
    peer.require(len(receiver) <= 8192, "receiver_size")
    values = [node.value for node in ast.parse(receiver).body if isinstance(node, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == "COPIES" for t in node.targets)]
    peer.require(len(values) == 1 and ast.literal_eval(values[0]) == COPIES, "receiver_copies")
    recipe = blobs[API].decode()
    app, separator, tail = recipe.partition("FROM application AS tests\n")
    peer.require(separator and "WORKDIR /opt/kestrel\n" in app and " checks/ checks/" not in app
                 and not any(path in app for path in TESTS), "test_isolation")
    stage, end, runtime = tail.partition("FROM application AS runtime")
    peer.require(end and not runtime.strip(), "runtime_stage")
    expected = []
    for group in COPIES:
        destination = group[0].rsplit("/", 1)[0] + "/"
        # Docker accepts the files within a single COPY in a different order.
        expected.append(("COPY", "--chmod=u=rwX,go=rX", sorted(group), destination))
    lines = [s for s in stage.strip().splitlines() if s]
    peer.require(len(lines) == 4 and lines[-1] == 'CMD ["scripts.validation.service"]', "test_command")
    for line, spec in zip(lines[:-1], expected, strict=True):
        fields = line.split()
        peer.require(len(fields) >= 4 and (*fields[:2], sorted(fields[2:-1]), fields[-1]) == spec,
                     "test_group")
    included = blobs[".dockerignore"].decode().splitlines()
    peer.require(all(included.count("!" + k) == 1 for k in TESTS), "context")
    checksums, *fixtures = COPIES[1]
    expected = "".join(sha256(blobs[key]).hexdigest() + "  " + key.rsplit("/", 1)[-1] + "\n" for key in fixtures)
    peer.require(blobs[checksums] == expected.encode(), "fixture_pair")


def updated_release(current, prior):
    old, new = prior["inputs"], current["inputs"]
    peer.require(current["api_overlay"] == [API] and current["web_overlay"] == WEB
                 and not old.keys() & TESTS and new.keys() == old.keys() | TESTS
                 and {k for k in old if old[k] != new[k]} == {API}
                 and current["migrations"] == prior["migrations"], "new_overlay")
    before, after = prior["images"], current["images"]
    changed = {"api", "tests"}
    peer.require(before.keys() == after.keys() and {k for k in before if before[k] != after[k]} == changed,
                 "image_delta")
    retired = {before[role][key] for role in changed for key in ("index", "manifest")}
    peer.require(retired.isdisjoint(value for image in after.values() for value in image.values()),
                 "retired_image")


def verify(raw, blobs, *, refreshed=False):
    peer.require(sha256(raw).hexdigest() == (REFRESH_PIN if refreshed else PIN), "descriptor")
    doc = peer.document(raw)
    rows = doc["inputs"]
    shared = {"eval/sales/v1/critical.json"} if refreshed else set()
    peer.require(doc["platform"] == "linux/arm64" and doc["scope"] == "synthetic_only"
                 and doc["source"] == (BASE if refreshed else SOURCE) and doc["previous"] == PREVIOUS
                 and len(rows) == (68 if refreshed else 61) and rows.keys() & RECOVERY.keys() == shared
                 and all(rows[k] == RECOVERY[k] for k in shared), "release")
    return inventory(doc, blobs, control_count=14)


def inventory(doc, blobs, *, control_count):
    """Apply the same image, input and migration checks after authenticating each descriptor."""
    rows = doc["inputs"]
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
    peer.require(len(control) == control_count and len(warehouse) == 9 and len(set(migrations)) == control_count + 9
                 and set(migrations) <= rows.keys() and re.findall(r'"([^"]+\.sql)"', block) == migrations,
                 "migration_inventory")
    web = peer.document(blobs["apps/web/package-lock.json"])["packages"]
    peer.require("" in web and len(web) == 82, "frontend_lock")
    return migrations


def review(*, refreshed=False):
    receiver, base = (REFRESH, BASE) if refreshed else (RECEIVER, SOURCE)
    peer.require_reviewed(receiver, base)
    peer.git("merge-base", "--is-ancestor", PREVIOUS, base)

    def blob(commit, name):
        return peer.git("cat-file", "blob", commit + ":" + name)

    raw = blob(receiver, DESCRIPTOR)
    peer.require(sha256(raw).hexdigest() == (REFRESH_PIN if refreshed else PIN), "descriptor")
    doc = peer.document(raw)
    prior = blob(base, DESCRIPTOR)
    peer.require(sha256(prior).hexdigest() == (BASE_PIN if refreshed else RETIRED), "prior_descriptor")
    (updated_release if refreshed else compare_releases)(doc, peer.document(prior))
    pins = doc["inputs"] | RECOVERY
    overlay = [API] if refreshed else WEB
    # Reconstruct the requested inputs without checking out either commit. In the refresh
    # all three web paths are already identical at base and receiver.
    blobs = {k: blob(receiver if k in overlay else base, k) for k in pins}
    migrations = verify(raw, blobs, refreshed=refreshed)
    bases = upstream(blobs)
    changed = peer.git("diff", "--name-only", "--no-ext-diff", "--no-renames", base, receiver, "--", *pins)
    peer.require(changed.decode().splitlines() == overlay, "overlay_mismatch")
    if refreshed:
        pinned_copies(blobs, blob(receiver, "scripts/portable/teststage.py"))
        peer.require(blobs[CONTROL] == blob(RECEIVER, CONTROL) != blob(SOURCE, CONTROL), "stale_test_source")
        stage = {"pinned_test_copies": len(TESTS), "test_groups": len(COPIES), "api_overlay": 1}
    else:
        stage = {"separate_test_source": test_stage(blobs, blob(SOURCE, CONTROL), blob(RECEIVER, CONTROL))}
    source = blob(receiver, "scripts/portable/inputs.py")
    receiver_inputs(source, blobs)
    peer.require(not peer.git("diff", "--name-only", "--no-ext-diff", "--no-renames", PREVIOUS, receiver,
                              "--", "checks/install.py", *migrations), "changed_snapshot")

    # Perturb only private in-memory copies, never the fetched tree or the other machine.
    for item in (None, *pins):
        trial = blobs if item is None else blobs | {item: blobs[item] + b"\0"}
        try:
            verify(raw + b" " if item is None else raw, trial, refreshed=refreshed)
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
    changes = 2 if refreshed else 3
    return dict(receiver=receiver, release_inputs=len(doc["inputs"]), recovery_inputs=len(RECOVERY),
                web_overlay=len(WEB), new_image_roles=changes, retained_image_roles=7 - changes,
                upstream_indexes=bases, **stage,
                changed_pin_controls=2 * len(RECOVERY),
                migrations=len(migrations), changed_controls=len(pins) + 1,
                frontend_entries=81, draft_receipt_matched=True, mac_media_measured=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--test-copies", action="store_true", help="Review the replacement test sources")
    print(json.dumps(review(refreshed=cli.parse_args().test_copies), sort_keys=True))
