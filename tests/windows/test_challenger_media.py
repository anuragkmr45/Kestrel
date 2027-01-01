"""Offline checks for the isolated K26 candidate. No model, privileges or outbound requests."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from deploy.windows import challenger_media as media, challenger_profile as profile, gpu_kit, stage_model


class ChallengerMedia(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.base = self.root / "models" / stage_model.PIN["revision"]
        self.base.mkdir(parents=True)
        self.target = self.root / "models" / profile.REVISION
        self.content = b"synthetic-copy"
        self.spec = dict(bytes=len(self.content), sha256=sha256(self.content).hexdigest())

    def test_pinned_snapshot_intersection(self):
        files = profile.expected_files()
        self.assertEqual(len(files), 15)
        self.assertEqual(sum(s["bytes"] for s in files.values()), 14_029_792_302)
        self.assertTrue(set(stage_model.TOKENIZER_FILES) - {"config.json"} <= profile.SHARED)
        self.assertFalse(any(x.endswith(".safetensors") for x in profile.SHARED))
        self.assertNotEqual(self.base, self.target)
        with patch.object(profile, "REVISION", stage_model.PIN["revision"]):
            with self.assertRaisesRegex(ValueError, "candidate_identity"):
                profile.expected_files()

    def test_bad_gate_or_low_space_refuses_before_http(self):
        with (patch.object(media.pilot_gates, "check", side_effect=ValueError("waiting")) as gate,
              patch.object(media.urllib.request, "build_opener") as connect):
            with self.assertRaisesRegex(ValueError, "waiting"):
                media.stage(self.root, download=True)
            gate.assert_called_once_with("K26")
            self.assertFalse(self.target.exists())
            connect.assert_not_called()
        with (patch.object(media.pilot_gates, "check"), patch.object(media.shutil, "disk_usage", return_value=Mock(free=1)),
              patch.object(media.urllib.request, "build_opener") as connect):
            with self.assertRaisesRegex(ValueError, "disk_reserve"):
                media.stage(self.root, download=True)
            connect.assert_not_called()

    def test_offline_incomplete_snapshot_or_extra_file_cannot_pass(self):
        with patch.object(media.urllib.request, "build_opener") as connect:
            with self.assertRaisesRegex(ValueError, "missing_snapshot"):
                media.stage(self.root)
            self.target.mkdir()
            fragment = self.target / "model.safetensors.part"
            fragment.write_bytes(b"hold")
            self.assertEqual(media.directory(self.root, True), self.target)
            with self.assertRaisesRegex(ValueError, "unexpected_member"):
                media.stage(self.root)
            (self.target / "other").write_bytes(b"persistent")
            with self.assertRaisesRegex(ValueError, "unexpected_member"):
                media.directory(self.root, True)
            self.assertEqual(fragment.read_bytes(), b"hold")
            connect.assert_not_called()

    def test_resume_identical_source_and_reject_modified_part(self):
        self.target.mkdir()
        name = "tokenizer.json"
        src, out = self.base / name, self.target / name
        part = self.target / (name + ".part")
        src.write_bytes(self.content)
        part.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "partial_content"):
            media.copy_identical(src, out, self.spec)
        self.assertEqual(part.read_bytes(), b"modified")
        part.write_bytes(self.content[:3])
        self.assertEqual(media.copy_identical(src, out, self.spec), self.spec["sha256"])
        self.assertEqual(src.read_bytes(), out.read_bytes())
        self.assertFalse(src.samefile(out))
        self.assertFalse(part.exists())

    def test_fp8_layout_is_never_accepted_by_the_bf16_reader(self):
        path = self.root / "synthetic"
        header = dict(w=dict(shape=[2, 4], dtype="F8_E4M3", data_offsets=[0, 8]))
        encoded = json.dumps(header).encode()
        path.write_bytes(len(encoded).to_bytes(8, "little") + encoded + bytes(8))
        self.assertEqual(stage_model.tensor_layout(path, {"w"}, fp8=True), (header, 8))
        with self.assertRaisesRegex(ValueError, "weight_layout"):
            stage_model.tensor_bytes(path, {"w"})
        with self.assertRaisesRegex(ValueError, "weight_index"):
            stage_model.tensor_layout(path, {"extra"}, fp8=True)
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "shard_length"):
            stage_model.tensor_layout(path, {"w"}, fp8=True)

    def test_scale_row_shape_and_pair_coverage(self):
        header = {}
        for i in range(128):
            key = f"model.language_model.layers.{i}.linear"
            header[key + ".weight"] = dict(dtype="F8_E4M3", shape=[4, 2])
            header[key + ".weight_scale"] = dict(dtype="BF16", shape=[4, 1])
        profile.scaled_layers(header)
        header[key + ".weight_scale"]["shape"] = [1, 4]
        with self.assertRaisesRegex(ValueError, "candidate_scale_shape"):
            profile.scaled_layers(header)
        del header[key + ".weight_scale"]
        with self.assertRaisesRegex(ValueError, "candidate_pairs"):
            profile.scaled_layers(header)

    def test_separate_manifest_never_substitutes_the_baseline(self):
        rows = [{"path": "synthetic-main", "sha256": self.spec["sha256"]}]
        digest = gpu_kit.seal(self.root, "9b", rows)
        with patch.object(media, "stage", return_value=rows) as read:
            self.assertEqual(gpu_kit.verify(self.root, "9b", digest), rows)
            read.assert_called_once_with(self.root)
        with patch.object(media, "stage", return_value=[]):
            with self.assertRaisesRegex(ValueError, "media_mismatch"):
                gpu_kit.verify(self.root, "9b", digest)
        with self.assertRaisesRegex(ValueError, "untrusted_manifest"):
            gpu_kit.verify(self.root, "9b", digest[:-1])
