"""Mac reader and admission source checks. No peer execution or image access."""
from hashlib import sha256
import json
import sys

from deploy.windows import coordination as peer
from deploy.windows.coordination import require
from tests.windows import probe_mac_release as media, probe_turn_order as history

BASE = "b60d98b49c043825e40a81f1c06f0131a717aa1c"
OLDER = "f9d0cd0cceb7fc6f3f858d0a77dc9b0b6041df6f"
PIN = "78be07acad94f44df41d9adc5874be5b1d3ab624ae6f3a97413042cdf52d6999"
BASE_PIN = "b31f161717fc91524842adfe0111e6c8c4b66d47160a2a3a1ff5e2baa148152d"
BROWSER = "3051ccf25ec5e8e2d963c2d785bf628f89d56c91"
BROWSER_PIN = "e59afc6db019cd7f5003135a003a994cd163a4d40970479e2a41c2fa0e72b537"
CURRENT = "69e81683ba3a25aabb45627a99b437ee7b666661"
CURRENT_PIN = "35934fcf05280a4eec28bb0286904192f4babdecb190d7af2b967aa5e7b2fdb4"
PILOT = "a1a618cf954f22ca4d11ada48f510d8f4765d4e9"
REPAIRED = "65618e0a3c1403ade5457ed55e92531e9966e9f9"
REPAIRED_PIN = "0c6c3ab6c3856e610f4343b0ca86bbf826664de65fe9377f3713597f5246fa86"
ADMISSION = "20c701d623d9213b64905e92bd90c8198570bcc6"
ADMISSION_PIN = "2681d1f50d3db91b14ad37e219869cf7493e920d00bc9289a9e96e0eb162e678"
WEB_SOURCE = "712602fde91201c8f7e6f29fc3b607d575dad248"
WEB_CLIENT = "apps/web/lib/api/transport.ts"
OLD_CLIENT_PIN = "0a9d62d43f2b9b17faaf561af1888f704e721c1a6599c84d5708cd43e29b074d"
WINDOW = "apps/web/lib/turn-window.ts"
TRANSPORT = "src/kestrel/adapters/inference/private.py"
MIGRATION = "db/015_turn_order.sql"
BOTH = ["checks/install.py", MIGRATION]
BACKPORT = [*BOTH, "src/kestrel/control/history.py", TRANSPORT]
# Historical snapshots include three browser-only inputs. Only the other four enter the API.
OLD_BYTES = {
    "apps/web/app/page.tsx": "e102317db1717a67bf40498772c47958f1410d7a021e28c83323aef56a3199b6",
    "apps/web/lib/api/generated/client.ts": "bf3eea976b635088f4d64b0a4368ceae6fae1ca41ab59a3a5d0292cab103123c",
    "apps/web/lib/api/generated/schemas.json": "d0d575ca04e34a7d85ff832a737c744b6847d534dafa3c7989c88dbb9241bd9d",
    "contracts/openapi.yaml": history.PRIOR,
    "src/kestrel/control/history.py": "6c7bd84513334bc74c776f3f39b1f196419bca4be9738230007d6bef0b39371b",
    "src/kestrel/control/pages.py": "c0e2e78187bade0a406b23655fe0a27d5794f3bf462a596cb486ca2953f48fb3",
    "src/kestrel/http/generated/client.py": "601d267ad0de3782d247f9f6e237e4095c6e1e3c4e110928cebae22088c177c1",
}
HISTORY = sorted(set(BOTH) | (OLD_BYTES.keys() - {media.WEB[0]}))
ROLLBACK = OLD_BYTES | {TRANSPORT: "08849afbf9d1abc4bf7a5f4f393e2aee14d3c950974a05a7d50739dc5e358a23"}


def descriptor(rev, digest):
    code = peer.git("cat-file", "blob", rev + ":" + media.DESCRIPTOR)
    require(sha256(code).hexdigest() == digest, "descriptor")
    return peer.document(code)


def delta(doc, base):
    rows = doc["inputs"]
    require(doc["platform"] == "linux/arm64" and doc["scope"] == "synthetic_only"
            and doc["source"] == BASE and doc["previous"] == OLDER and doc["web_overlay"] == media.WEB
            and doc["api_overlay"] == [media.API] and doc["history_overlay"] == HISTORY
            and doc["rollback_overlay"] == BOTH and len(rows) == 74
            and (rows.keys() & media.RECOVERY.keys()) == {"eval/sales/v1/critical.json"}
            and rows["eval/sales/v1/critical.json"] == media.RECOVERY["eval/sales/v1/critical.json"],
            "reader_release")
    old = base["inputs"]
    require(set(rows) == set(old) | set(HISTORY)
            and {k for k in rows if old.get(k) != rows[k]} == set(HISTORY), "unexpected_source")
    require(doc["migrations"] == base["migrations"] | {
        "kestrel_control": base["migrations"]["kestrel_control"] + [MIGRATION]}, "migration_delta")
    check_images(doc["images"], base["images"], {"api", "tests", "web", "previous"})


def check_images(images, prior, changed):
    require(images.keys() == prior.keys() and {k for k in images if images[k] != prior[k]} == changed,
            "image_roles")
    retired = {prior[k][f] for k in changed for f in ("index", "manifest")}
    require(retired.isdisjoint(v for row in images.values() for v in row.values()), "old_image")


def refresh(start, browser, latest):
    for doc, prior, rev, edits, roles in (
        (browser, start, history.SOURCE, {media.WEB[0], WINDOW}, {"web"}),
        (latest, browser, BROWSER, {TRANSPORT}, {"api", "tests"}),
    ):
        old, new = prior["inputs"], doc["inputs"]
        require(doc["source"] == rev and doc["previous"] == OLDER and doc["migrations"] == start["migrations"]
                and doc["rollback_overlay"] == BOTH and doc["history_overlay"] == HISTORY
                and new.keys() == old.keys() | edits and {k for k in new if old.get(k) != new[k]} == edits,
                "refresh_scope")
        check_images(doc["images"], prior["images"], roles)
    require(latest["web_overlay"] == browser["web_overlay"] == sorted([*media.WEB, WINDOW])
            and browser["api_overlay"] == [media.API] and latest["api_overlay"] == [media.API, TRANSPORT],
            "refresh_recipe")


def verify_pair(doc, current, previous, *, repaired=False):
    overlay = BACKPORT if repaired else BOTH
    require(doc["rollback_overlay"] == overlay, "overlay")
    differences = {k: v for k, v in ROLLBACK.items() if k not in overlay}
    if WEB_CLIENT in doc["inputs"]:
        require(repaired and WEB_CLIENT in doc["web_overlay"], "admission_overlay")
        differences[WEB_CLIENT] = OLD_CLIENT_PIN
    require(current.keys() == doc["inputs"].keys() | media.RECOVERY.keys()
            and previous.keys() == current.keys() - {WINDOW}, "inventory")
    require({k for k in previous if current[k] != previous[k]} == differences.keys(), "reader_scope")
    require(all(sha256(previous[k]).hexdigest() == pin for k, pin in differences.items()), "rollback_source")
    history.contract(previous[history.browser_review.SPEC], current[history.browser_review.SPEC])
    migrations = media.inventory(doc, current, control_count=15)
    prior = doc["inputs"] | differences
    del prior[WINDOW]
    rollback = doc | {"inputs": prior}
    require(media.inventory(rollback, previous, control_count=15) == migrations, "reader_migrations")
    return len(migrations)


def changed(start, end, paths):
    return set(peer.git("diff", "--name-only", "--no-ext-diff", "--no-renames",
                        start, end, "--", *paths).decode().splitlines())


def admission_delta(before, doc):
    page = media.WEB[0]
    require(doc == before | {
        "source": WEB_SOURCE,
        "inputs": before["inputs"] | {k: doc["inputs"][k] for k in (page, WEB_CLIENT)},
        "web_overlay": sorted([*before["web_overlay"], WEB_CLIENT]),
        "images": doc["images"],
    } and before["inputs"][page] != doc["inputs"][page], "admission_recipe")
    check_images(doc["images"], before["images"], {"web"})


def admission():
    """MAC-K35-008/009. Build both byte maps from Git objects without checking out the Mac."""
    peer.require_reviewed(ADMISSION, WEB_SOURCE)
    peer.git("merge-base", "--is-ancestor", REPAIRED, WEB_SOURCE)
    before = descriptor(REPAIRED, REPAIRED_PIN)
    doc = descriptor(ADMISSION, ADMISSION_PIN)
    admission_delta(before, doc)
    files = doc["inputs"].keys() | media.RECOVERY.keys()
    page = media.WEB[0]
    require(not changed(REPAIRED, WEB_SOURCE, files)
            and changed(WEB_SOURCE, ADMISSION, files) == {page, WEB_CLIENT}
            and changed(OLDER, ADMISSION, files) == ROLLBACK.keys() | set(BOTH) | {WINDOW, WEB_CLIENT}
            and not peer.git("ls-tree", OLDER, "--", WINDOW, MIGRATION), "admission_changes")

    def blob(rev, path):
        return peer.git("cat-file", "blob", rev + ":" + path)

    # Reuse identical inputs only after proving the entire changed set above.
    current = {k: blob(ADMISSION, k) for k in files}
    originals = (ROLLBACK.keys() | {WEB_CLIENT}) - set(BACKPORT)
    prior = {k: blob(OLDER, k) if k in originals else current[k] for k in files - {WINDOW}}
    migrations = verify_pair(doc, current, prior, repaired=True)
    media.receiver_inputs(blob(ADMISSION, "scripts/portable/inputs.py"), current)
    media.pinned_copies(current, blob(ADMISSION, "scripts/portable/teststage.py"))
    require(len(originals) == 7 and len(files) == 82 and len(doc["inputs"]) == 77, "admission_inventory")
    return dict(inputs=len(doc["inputs"]), distinct_sources=len(files), migrations=migrations,
                rollback_overlay=len(BACKPORT), prior_differences=len(originals),
                api_differences=sum(not k.startswith("apps/web/") for k in originals),
                images_opened=0, peer_executed=False)


def corrected():
    """Compare both builds independently to the intended sources in MAC-K35-007."""
    peer.require_reviewed(REPAIRED, CURRENT)
    peer.git("merge-base", "--is-ancestor", CURRENT, PILOT)
    peer.git("merge-base", "--is-ancestor", PILOT, REPAIRED)
    peer.git("merge-base", "--is-ancestor", OLDER, CURRENT)
    before = descriptor(CURRENT, CURRENT_PIN)
    doc = descriptor(REPAIRED, REPAIRED_PIN)
    files = before["inputs"].keys() | media.RECOVERY.keys()
    page = media.WEB[0]
    require(doc == before | {"source": PILOT, "rollback_overlay": BACKPORT, "images": doc["images"],
                             "inputs": before["inputs"] | {page: doc["inputs"][page]}}, "overlay_recipe")
    check_images(doc["images"], before["images"], {"web", "previous"})
    require(not changed(CURRENT, PILOT, files) and changed(PILOT, REPAIRED, files) == {page}
            and changed(OLDER, REPAIRED, files) == ROLLBACK.keys() | set(BOTH) | {WINDOW}
            and not peer.git("ls-tree", OLDER, "--", WINDOW), "changes")

    def blob(rev, name):
        return peer.git("cat-file", "blob", rev + ":" + name)

    new = {k: blob(REPAIRED, k) for k in files}
    old = {k: blob(REPAIRED if k in BACKPORT else OLDER, k) for k in files - {WINDOW}}
    old_page = blob(PILOT, page)
    condition = b"if (previous?.legacy && !page.historical)"
    require(old_page.count(condition) == 1
            and new[page] == old_page.replace(condition, b"if (page.legacy && !page.historical)"), "legacy_page")
    migrations = verify_pair(doc, new, old, repaired=True)
    media.receiver_inputs(blob(REPAIRED, "scripts/portable/inputs.py"), new)
    media.pinned_copies(new, blob(REPAIRED, "scripts/portable/teststage.py"))
    # A previous-only change or a change hidden in both readers must be detected.
    held = 0
    for key in BACKPORT:
        wrong = blob(OLDER, key) if key != MIGRATION else b""
        for trial in (new, new | {key: wrong}):
            try:
                verify_pair(doc, trial, old | {key: wrong}, repaired=True)
            except peer.Invalid as error:
                require(str(error) == ("reader_scope" if trial is new else "input_digest"), "wrong_control")
                held += 1
            else:
                raise peer.Invalid("stale_backport")
    differences = [k for k in old if old[k] != new[k]]
    return dict(inputs=len(doc["inputs"]), distinct_sources=len(files), migrations=migrations,
                rollback_overlay=len(BACKPORT), prior_differences=len(differences), legacy_condition=True,
                api_differences=sum(not k.startswith("apps/web/") for k in differences),
                held=held, images_opened=0, peer_executed=False)


def review():
    peer.require_reviewed(CURRENT, BASE)
    peer.git("merge-base", "--is-ancestor", OLDER, BASE)
    for first, second in ((BASE, history.SOURCE), (history.SOURCE, BROWSER), (BROWSER, CURRENT)):
        peer.git("merge-base", "--is-ancestor", first, second)
    initial = descriptor(history.SOURCE, PIN)
    browser = descriptor(BROWSER, BROWSER_PIN)
    current = descriptor(CURRENT, CURRENT_PIN)
    base = descriptor(BASE, BASE_PIN)
    descriptor(OLDER, media.REFRESH_PIN)
    delta(initial, base)
    refresh(initial, browser, current)
    files = current["inputs"].keys() | media.RECOVERY.keys()
    require(changed(BASE, history.SOURCE, files) == set(HISTORY)
            and changed(OLDER, BASE, files) == {media.WEB[0]}
            and changed(history.SOURCE, BROWSER, files) == {media.WEB[0], WINDOW}
            and changed(BROWSER, CURRENT, files) == {TRANSPORT}
            and not peer.git("ls-tree", OLDER, "--", WINDOW), "unexpected_patch")
    # All other tracked bytes are identical across these revisions. Read each shared input once.
    def blob(rev, name):
        return peer.git("cat-file", "blob", rev + ":" + name)

    new = {k: blob(CURRENT if k == TRANSPORT else BROWSER, k) for k in files}
    old = new | {k: blob(OLDER, k) for k in ROLLBACK}
    del old[WINDOW]
    # The current reader changes its transport but cannot silently upgrade the fallback.
    require(old[TRANSPORT] == blob(BROWSER, TRANSPORT)
            and all(old[k] == blob(media.PREVIOUS, k) for k in HISTORY if k.startswith("src/kestrel/control/")),
            "rollback_lineage")
    migrations = verify_pair(current, new, old)
    media.receiver_inputs(blob(CURRENT, "scripts/portable/inputs.py"), new)
    media.pinned_copies(new, blob(CURRENT, "scripts/portable/teststage.py"))
    bases = media.upstream(new)
    for key in (*BOTH, *ROLLBACK):
        trial = old | {key: new[key] if key in ROLLBACK else old[key] + b"\n"}
        try:
            verify_pair(current, new, trial)
        except peer.Invalid as error:
            require(str(error) == "reader_scope", "wrong_control")
        else:
            raise peer.Invalid("missed_rollback_change")
    return dict(inputs=len(current["inputs"]), distinct_sources=len(files), migrations=migrations,
                history_overlay=len(HISTORY), rollback_overlay=len(BOTH), prior_differences=len(ROLLBACK),
                api_differences=sum(not k.startswith("apps/web/") for k in ROLLBACK), bases=bases,
                held=len(BOTH) + len(ROLLBACK), images_opened=0, peer_executed=False)


if __name__ == "__main__":
    try:
        actions = {(): review, ("--backport",): corrected, ("--admission",): admission}
        action = actions.get(tuple(sys.argv[1:]))
        if action is None:
            raise SystemExit("Use --admission, --backport or no arguments for the historical selection.")
        print(json.dumps(action(), sort_keys=True))
    except (KeyError, OSError, IndexError, SyntaxError, TypeError, ValueError):
        raise SystemExit("Reader review held. Check both release pins, reader sources and migration order.") from None
