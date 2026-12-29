"""MAC-K32-007/008 and MAC-R08-011 release comparison. No peer execution or archive access."""
from hashlib import sha256
import json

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
WINDOW = "apps/web/lib/turn-window.ts"
TRANSPORT = "src/kestrel/adapters/inference/private.py"
MIGRATION = "db/015_turn_order.sql"
BOTH = ["checks/install.py", MIGRATION]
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


def verify_pair(doc, current, previous):
    require(current.keys() == doc["inputs"].keys() | media.RECOVERY.keys()
            and previous.keys() == current.keys() - {WINDOW}, "inventory")
    require({k for k in previous if current[k] != previous[k]} == ROLLBACK.keys(), "reader_scope")
    require(all(sha256(previous[k]).hexdigest() == pin for k, pin in ROLLBACK.items()), "rollback_source")
    history.contract(previous[history.browser_review.SPEC], current[history.browser_review.SPEC])
    migrations = media.inventory(doc, current, control_count=15)
    prior = doc["inputs"] | ROLLBACK
    del prior[WINDOW]
    rollback = doc | {"inputs": prior}
    require(media.inventory(rollback, previous, control_count=15) == migrations, "reader_migrations")
    return len(migrations)


def changed(start, end, paths):
    return set(peer.git("diff", "--name-only", "--no-ext-diff", "--no-renames",
                        start, end, "--", *paths).decode().splitlines())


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
        print(json.dumps(review(), sort_keys=True))
    except (KeyError, OSError, IndexError, SyntaxError, TypeError, ValueError):
        raise SystemExit("Reader review held. Check both release pins, reader sources and migration order.") from None
