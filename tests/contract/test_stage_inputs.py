"""A valid base image digest is not a substitute for the test source comparison."""

import gzip
import hashlib
import io
import tarfile
import unittest

from scripts.portable.teststage import COPIES, MAX_COPY, ROOT, SOURCES, verify_copy


def content(name):
    return (name + "\n").encode()


def source_layer(group, *, different=None, duplicate=False, mode=0o644, link=False):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive:
        for name in (*group, *group[:1]) if duplicate else group:
            info = tarfile.TarInfo(ROOT + name)
            info.mode = mode
            raw = b"old source" if name == different else content(name)
            info.size = len(raw)
            if link:
                info.type, info.linkname, info.size = tarfile.SYMTYPE, "elsewhere", 0
            archive.addfile(info, io.BytesIO(raw))
    return data.getvalue()


def source_pins():
    return {name: hashlib.sha256(content(name)).hexdigest() for name in SOURCES}


class TestStageInputs(unittest.TestCase):
    def check(self, group, raw):
        verify_copy(io.BytesIO(gzip.compress(raw, mtime=0)), group, source_pins())

    def test_three_exact_layers_and_every_copy_mismatch(self):
        self.assertEqual(len(SOURCES), 7)
        for group in COPIES:
            self.check(group, source_layer(group))
            for name in group:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.check(group, source_layer(group, different=name))

    def test_partial_redirected_writable_duplicate_and_oversized_layer(self):
        group = COPIES[-1]
        for raw in (
            source_layer(group[:-1]),
            source_layer(group + ("scripts/validation/unrelated.py",)),
            source_layer(group, duplicate=True),
            source_layer(group, mode=0o666),
            source_layer(group, link=True),
            source_layer(group) + source_layer(group),
            source_layer(group)[:-1],
            bytes(MAX_COPY + 1),
        ):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                self.check(group, raw)
