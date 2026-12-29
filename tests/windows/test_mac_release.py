"""Check the data-only release comparison with synthetic inputs. No peer or engine needed."""
from copy import deepcopy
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
