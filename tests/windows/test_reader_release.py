"""Check the offline source comparison using isolated in-memory inputs."""
from copy import deepcopy
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from tests.windows import probe_reader_release as check


def roles(tag, changed):
    return {k: {"index": k + "-index-" + (tag if k in changed else "base"),
                "manifest": k + "-image-" + (tag if k in changed else "base")}
            for k in ("api", "tests", "web", "previous", "draft", "postgres", "superset")}


def releases():
    before = dict(images=roles("", set()), previous=check.OLDER, inputs={check.media.WEB[0]: "old"},
                  migrations={"kestrel_control": [check.MIGRATION], "kestrel_warehouse": []},
                  history_overlay=check.HISTORY, rollback_overlay=check.BOTH)
    browser = before | dict(source=check.history.SOURCE, images=roles("new", {"web"}),
                            inputs={check.media.WEB[0]: "new", check.WINDOW: "window"},
                            web_overlay=sorted([*check.media.WEB, check.WINDOW]), api_overlay=[check.media.API])
    latest = browser | dict(source=check.BROWSER, images=roles("new", {"web", "api", "tests"}),
                            inputs=browser["inputs"] | {check.TRANSPORT: "receipt"},
                            api_overlay=[check.media.API, check.TRANSPORT])
    return before, browser, latest


class ReaderRelease(TestCase):
    def test_admission_overlay_replaces_only_the_browser(self):
        _, _, prior = releases()
        prior["rollback_overlay"] = check.BACKPORT
        page = check.media.WEB[0]
        doc = prior | dict(source=check.WEB_SOURCE, images=roles("admission", {"web"}),
                           web_overlay=sorted([*prior["web_overlay"], check.WEB_CLIENT]),
                           inputs=prior["inputs"] | {page: "updated", check.WEB_CLIENT: "transport"})
        prior["images"] = roles("prior", {"web"})
        check.admission_delta(prior, doc)
        for edit in ({"source": check.OLDER}, {"web_overlay": prior["web_overlay"]},
                     {"inputs": doc["inputs"] | {page: "new"}},
                     {"inputs": doc["inputs"] | {check.TRANSPORT: "unexpected"}},
                     {"rollback_overlay": check.BACKPORT + [check.WEB_CLIENT]},
                     {"images": prior["images"]}, {"images": roles("admission", {"web", "api"})}):
            with self.subTest(fields=list(edit)), self.assertRaises(check.peer.Invalid):
                check.admission_delta(prior, doc | edit)

    def test_client_bytes_are_bound_even_when_the_two_readers_differ(self):
        name = check.WEB_CLIENT
        current = {k: b"now" for k in (*check.ROLLBACK, *check.BOTH, *check.media.RECOVERY, name, check.WINDOW)}
        doc = dict(inputs={k: sha256(v).hexdigest() for k, v in current.items()},
                   rollback_overlay=check.BACKPORT, web_overlay=[name])
        pins = {k: sha256(b"old").hexdigest() for k in check.ROLLBACK}
        earlier = (pins.keys() | {name}) - set(check.BACKPORT)
        fallback = {k: b"old" if k in earlier else v for k, v in current.items() if k != check.WINDOW}
        with (patch.object(check, "ROLLBACK", pins), patch.object(check.history, "contract"),
              patch.object(check, "OLD_CLIENT_PIN", sha256(b"old").hexdigest()),
              patch.object(check.media, "inventory", return_value=[])):
            self.assertEqual(check.verify_pair(doc, current, fallback, repaired=True), 0)
            for data, expected in ((b"now", "reader_scope"), (b"different", "rollback_source")):
                with self.assertRaisesRegex(check.peer.Invalid, expected):
                    check.verify_pair(doc, current, fallback | {name: data}, repaired=True)
            with self.assertRaisesRegex(check.peer.Invalid, "admission_overlay"):
                check.verify_pair(doc | {"web_overlay": []}, current, fallback, repaired=True)

    def test_exact_overlay_and_retained_differences_are_distinct(self):
        previous = {k: b"prior" for k in (*check.ROLLBACK, *check.BOTH, *check.media.RECOVERY)}
        current = previous | {k: b"now" for k in (*check.ROLLBACK, *check.BOTH, check.WINDOW)}
        fallback = previous | {k: current[k] for k in check.BACKPORT}
        doc = dict(inputs={k: sha256(v).hexdigest() for k, v in current.items()}, rollback_overlay=check.BACKPORT)
        pins = {k: sha256(previous[k]).hexdigest() for k in check.ROLLBACK}
        with (patch.object(check, "ROLLBACK", pins), patch.object(check.history, "contract"),
              patch.object(check.media, "inventory", return_value=[]) as inventory):
            self.assertEqual(check.verify_pair(doc, current, fallback, repaired=True), 0)
            selected = inventory.call_args.args[0]["inputs"]
            self.assertEqual(selected, {k: sha256(v).hexdigest() for k, v in fallback.items()})
            with self.assertRaisesRegex(check.peer.Invalid, "overlay"):
                check.verify_pair(doc, current, fallback)
            for key in check.BACKPORT:
                with self.subTest(key=key), self.assertRaisesRegex(check.peer.Invalid, "reader_scope"):
                    check.verify_pair(doc, current, fallback | {key: previous[key]}, repaired=True)
                partial = doc | {"rollback_overlay": [k for k in check.BACKPORT if k != key]}
                with self.assertRaisesRegex(check.peer.Invalid, "overlay"):
                    check.verify_pair(partial, current, fallback, repaired=True)
            for key in pins.keys() - set(check.BACKPORT):
                with self.subTest(key=key), self.assertRaisesRegex(check.peer.Invalid, "reader_scope"):
                    check.verify_pair(doc, current, fallback | {key: current[key]}, repaired=True)
            self.assertEqual(inventory.call_count, 2)

    def test_only_browser_then_both_api_consumers_change(self):
        before, web, latest = releases()
        check.refresh(before, web, latest)
        for altered in (dict(source=check.BASE), dict(previous=check.BASE),
                        dict(api_overlay=[check.media.API]), dict(web_overlay=check.media.WEB),
                        dict(rollback_overlay=[*check.BOTH, check.TRANSPORT]),
                        dict(inputs=web["inputs"]), dict(inputs=latest["inputs"] | {"extra": "new"}),
                        dict(history_overlay=check.BOTH), dict(migrations={})):
            with self.subTest(keys=list(altered)), self.assertRaises(check.peer.Invalid):
                check.refresh(before, web, latest | altered)
        for role in ("api", "tests", "web", "previous", "postgres", "draft"):
            other = deepcopy(latest)
            other["images"][role] = (web["images"][role] if role in {"api", "tests"}
                                     else dict(index="other", manifest="other"))
            with self.assertRaisesRegex(check.peer.Invalid, "image_roles"):
                check.refresh(before, web, other)

    def test_unrelated_retired_manifest_cannot_become_the_api(self):
        before, web, latest = releases()
        latest["images"]["api"]["manifest"] = web["images"]["tests"]["manifest"]
        with self.assertRaisesRegex(check.peer.Invalid, "old_image"):
            check.refresh(before, web, latest)

    def test_digest_substitutions_are_rejected_even_when_paths_differ_as_expected(self):
        previous = {k: b"old" for k in (*check.ROLLBACK, *check.BOTH, *check.media.RECOVERY)}
        current = previous | {k: b"new" for k in (*check.ROLLBACK, check.WINDOW)}
        doc = dict(inputs={k: sha256(v).hexdigest() for k, v in current.items()}, rollback_overlay=check.BOTH)
        pins = {k: sha256(previous[k]).hexdigest() for k in check.ROLLBACK}
        with (patch.object(check, "ROLLBACK", pins),
              patch.object(check.history, "contract") as contract,
              patch.object(check.media, "inventory", return_value=["control", "warehouse"]) as inventory):
            self.assertEqual(check.verify_pair(doc, current, previous), 2)
            contract.assert_called_once_with(b"old", b"new")
            self.assertEqual(inventory.call_count, 2)
            self.assertNotIn(check.WINDOW, inventory.call_args.args[0]["inputs"])
            self.assertIn(check.WINDOW, doc["inputs"])
            for altered, name in (({check.WINDOW: b"new"}, "inventory"),
                                  ({check.TRANSPORT: b"new"}, "reader_scope"),
                                  ({check.TRANSPORT: b"different"}, "rollback_source"),
                                  ({check.MIGRATION: b"stale"}, "reader_scope")):
                with self.assertRaisesRegex(check.peer.Invalid, name):
                    check.verify_pair(doc, current, previous | altered)
            self.assertEqual(inventory.call_count, 2)
