"""Check the data-only release comparison with synthetic inputs. No peer or engine needed."""
from copy import deepcopy
from hashlib import sha256
import json
from unittest import TestCase

from tests.windows import probe_mac_release as review


def pair():
    old = dict(inputs={"base": "retained", review.WEB[-1]: "old"}, migrations=["order"],
               images={k: dict(index=k+"-idx", manifest=k+"-image")
                       for k in ("web", "api", "tests", "draft")})
    new = deepcopy(old)
    new.update(web_overlay=review.WEB.copy())
    new["inputs"].update(dict.fromkeys(review.WEB, "new"))
    for k in ("web", "api", "tests"):
        new["images"][k] = dict(index=k+"-index2", manifest=k+"-image2")
    return new, old


def bases():
    pins = iter("sha256:" + f"{i:064x}" for i in range(30))
    lock = {k: dict(index=next(pins), source=k + ":1",
                    platforms=dict(amd64=next(pins), arm64=next(pins)))
            for k in ("python", "uv", "node", "bi", "postgres")}
    lock["bi"]["platforms"]["arm64"] = review.bi_review.MAC["digest"]
    files = {}
    for service, roles in review.BASES.items():
        sources = [f"FROM {k}:1@{lock[k]['index']} AS alias{i}" for i, k in enumerate(roles)]
        files[f"deploy/docker/{service}/Dockerfile"] = ("\n".join(sources) + "\nFROM alias0 AS build\n").encode()
    return files, lock


class Release(TestCase):
    def test_only_reviewed_overlay_with_fresh_image_roles(self):
        review.compare_releases(*pair())
        for case in ("missing", "extra", "order", "unexpected", "stale", "retagged", "migration"):
            new, old = pair()
            if case == "missing":
                del new["inputs"][review.WEB[0]]
            elif case == "extra":
                new["inputs"]["extra"] = "added"
            elif case == "order":
                new["web_overlay"].reverse()
            elif case == "unexpected":
                new["images"]["draft"]["manifest"] = "different"
            elif case == "stale":
                new["images"]["web"] = old["images"]["web"]
            elif case == "retagged":
                new["images"]["web"]["manifest"] = old["images"]["web"]["manifest"]
            else:
                new["migrations"] = []
            with self.subTest(case=case), self.assertRaises(review.peer.Invalid):
                review.compare_releases(new, old)

    def test_distinct_platforms_and_recipe_indexes(self):
        for case in ("valid", "same_platform", "duplicate", "missing", "foreign", "unbound"):
            blobs, lock = bases()
            if case == "same_platform":
                lock["node"]["platforms"]["arm64"] = lock["node"]["platforms"]["amd64"]
            elif case == "duplicate":
                lock["uv"]["index"] = lock["bi"]["index"]
            elif case == "missing":
                del lock["python"]["platforms"]["arm64"]
            elif case == "foreign":
                blobs["deploy/docker/api/Dockerfile"] += b"FROM foreign:1\n"
            elif case == "unbound":
                blobs["deploy/docker/api/Dockerfile"] = b"FROM python\n" + blobs["deploy/docker/api/Dockerfile"]
            blobs["deploy/docker/images.lock.json"] = json.dumps(lock).encode()
            if case == "valid":
                self.assertEqual(review.upstream(blobs), 5)
            else:
                with self.subTest(case=case), self.assertRaises(review.peer.Invalid):
                    review.upstream(blobs)

    def test_browser_only_rebuild_does_not_prove_the_tests_source(self):
        name = review.CONTROL
        recipe = "deploy/docker/api/Dockerfile"
        test = "FROM application AS tests\n"
        copy = f"COPY {name} scripts/validation/\n"
        blobs = {recipe: (test + copy).encode(), ".dockerignore": ("**\n!" + name).encode()}
        old, new = b"old", b"form-action 'none'"
        self.assertEqual(len(review.test_stage(blobs, old, new)), 64)
        for changed in ({name: new}, {".dockerignore": b"**\n"}, {recipe: (copy + test).encode()}):
            with self.assertRaises(review.peer.Invalid):
                review.test_stage(blobs | changed, old, new)
        with self.assertRaisesRegex(review.peer.Invalid, "review_test_source"):
            review.test_stage(blobs, new, new)


class PinnedTestStage(TestCase):
    def test_only_api_and_tests_change_from_serialized_browser_base(self):
        old, _ = pair()
        old["inputs"][review.API] = "before"
        new = deepcopy(old)
        new["api_overlay"] = [review.API]
        new["inputs"][review.API] = "replacement"
        new["inputs"].update(dict.fromkeys(review.TESTS, "added"))
        for role in ("api", "tests"):
            new["images"][role] = dict(index=role + "-new", manifest=role + "-manifest")
        review.updated_release(new, old)
        for case in ("web", "extra", "wrong_base", "retired", "untested", "recipe", "migration"):
            changed = deepcopy(new)
            if case == "web":
                changed["web_overlay"].reverse()
            elif case == "extra":
                changed["inputs"]["extra"] = "unrelated"
            elif case == "wrong_base":
                changed["images"]["web"]["index"] = "different"
            elif case == "retired":
                changed["images"]["tests"]["manifest"] = old["images"]["api"]["manifest"]
            elif case == "untested":
                changed["inputs"].pop(review.CONTROL)
            elif case == "recipe":
                changed["api_overlay"].append(review.CONTROL)
            else:
                changed["migrations"].append("later")
            with self.subTest(case=case), self.assertRaises(review.peer.Invalid):
                review.updated_release(changed, old)

    def test_receiver_groups_match_immutable_sources_and_isolated_recipe(self):
        receiver = ("COPIES = " + repr(review.COPIES)).encode()
        copies = ["COPY --chmod=u=rwX,go=rX " + " ".join(reversed(g)) + " " + g[0].rsplit("/", 1)[0] + "/"
                  for g in review.COPIES]
        recipe = "\n".join(["WORKDIR /opt/kestrel", "FROM application AS tests", *copies,
                            'CMD ["scripts.validation.service"]', "FROM application AS runtime"]).encode()
        context = "\n".join("!" + k for k in review.TESTS).encode()
        sums, first, second = review.COPIES[1]
        blobs = {k: k.encode() for k in review.TESTS}
        blobs[sums] = "".join(sha256(blobs[k]).hexdigest() + "  " + k.rsplit("/", 1)[1] + "\n"
                              for k in (first, second)).encode()
        blobs.update({review.API: recipe, ".dockerignore": context})
        review.pinned_copies(blobs, receiver)
        for changed in (b"", receiver + b"\n" + receiver, receiver.replace(b"service.py", b"other.py"),
                        receiver + b" " * 8192):
            with self.assertRaises(review.peer.Invalid):
                review.pinned_copies(blobs, changed)
        for changed in (recipe.replace(b"checks/journey.py", b"checks/other.py"),
                        recipe.replace(b"FROM application AS tests", b"COPY checks/ checks/\nFROM application AS tests"),
                        recipe.replace(b"checks/\n", b"other/\n"),
                        recipe.replace(b"u=rwX,go=rX", b"777"),
                        recipe.replace(b"CMD", b"RUN true\nCMD"), recipe + b"\nCOPY unrelated /"):
            with self.assertRaises(review.peer.Invalid):
                review.pinned_copies(blobs | {review.API: changed}, receiver)
        for name in review.TESTS:
            with self.subTest(name=name), self.assertRaisesRegex(review.peer.Invalid, "context"):
                review.pinned_copies(blobs | {".dockerignore": context.replace(name.encode(), b"omitted")}, receiver)
        for name in (sums, first, second):
            with self.subTest(name=name), self.assertRaisesRegex(review.peer.Invalid, "fixture_pair"):
                review.pinned_copies(blobs | {name: blobs[name] + b" "}, receiver)
