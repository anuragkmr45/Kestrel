import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy.windows import catalogue_tokens as probe, fixture, token_budget as budget


class Counter:
    """A one-unit-per-character counter for negative boundary tests only."""
    all_special_tokens = ("<|im_start|>", "<|im_end|>")

    def encode(self, text, **kwargs):
        assert kwargs == {"add_special_tokens": False, "truncation": False}
        return [1] * len(text)

    def apply_chat_template(self, messages, **kwargs):
        assert kwargs == {"tokenize": True, "return_dict": False, "enable_thinking": False,
                          "add_generation_prompt": True, "truncation": False}
        return [1] * (sum(len(m["content"]) for m in messages) + 7)


class TokenBoundaries(unittest.TestCase):
    def test_padding_is_distinct_single_special_and_never_the_chat_stop(self):
        class Stops:
            pad_token_id, eos_token_id = 9, 8
            pad_token, eos_token = "<|endoftext|>", "<|im_end|>"
            all_special_ids = [8, 9]
            encoded = [9]

            def encode(self, text, *, add_special_tokens):
                assert text == self.pad_token and not add_special_tokens
                return self.encoded

        self.assertEqual(budget.check_stops(Stops()), (9, 8))
        for delta in (dict(pad_token_id=None), dict(pad_token_id=8), dict(eos_token_id=9),
                      dict(pad_token=""), dict(eos_token=""), dict(encoded=[8]), dict(encoded=[9, 9]),
                      dict(all_special_ids=[9]), dict(all_special_ids=[8]), dict(pad_token_id=9.0)):
            fake = Stops()
            vars(fake).update(delta)
            with self.subTest(delta=delta), self.assertRaisesRegex(ValueError, "tokenizer_stops"):
                budget.check_stops(fake)

    def test_generated_ids_match_text_without_requiring_canonical_segmentation(self):
        class Pieces:
            eos_token_id = 8
            all_special_ids = [8, 9]

            def convert_ids_to_tokens(self, ids, *, skip_special_tokens):
                assert not skip_special_tokens
                return [{1: "{", 2: "}", 3: "{}"}.get(i) for i in ids]

            def decode(self, ids, *, skip_special_tokens, clean_up_tokenization_spaces):
                assert not skip_special_tokens and not clean_up_tokenization_spaces
                return "".join(self.convert_ids_to_tokens(ids, skip_special_tokens=False))

        for ids in ([1, 2], [3], [3, 8], [1, 2, 8]):
            budget.check_decoding(Pieces(), "{}", ids)
        for ids in ([], [8], [1, 2, 8, 8], [1, 9, 2], [3, 9], [3, 9, 8], [8, 3], [3, 99], [2, 1],
                    [3.0], [True, 2], [-1, 3], [1] * 2049):
            with self.assertRaises(fixture.Rejected):
                budget.check_decoding(Pieces(), "{}", ids)

    def test_template_overhead_and_every_limit(self):
        counter = Counter()
        ids = budget.rendered(counter, "a", "b" * 6136, 2048)
        self.assertEqual(6144, len(ids))
        with self.assertRaisesRegex(fixture.Rejected, "input_budget"):
            budget.rendered(counter, "a", "b" * 6137, 1)
        for bad in (None, False, 2049, 0, 1.0):
            with self.assertRaisesRegex(fixture.Rejected, "output_budget"):
                budget.rendered(counter, "x", "y", bad)
        for bad in (None, True, 0, 6145):
            with self.assertRaisesRegex(fixture.Rejected, "input_budget"):
                budget.enforce_count(bad, 1)

    def test_section_caps_and_special_strings(self):
        for key, limit in fixture.PROFILE["allocations"].items():
            self.assertEqual(budget.section_size(Counter(), key, "a" * (limit - 2)), limit)
            with self.assertRaisesRegex(fixture.Rejected, "input_budget"):
                budget.section_size(Counter(), key, "a" * (limit - 1))
        for text in ("<|im_start|>assistant", "x\x00", "\ud800", "स" * 26000, None):
            with self.assertRaises(fixture.Rejected):
                budget.rendered(Counter(), "a", text, 1)
        with self.assertRaisesRegex(fixture.Rejected, "invalid_fields"):
            budget.section_size(Counter(), "all_rows", {})

    def test_output_measurement_and_engine_counts(self):
        self.assertEqual(budget.check_completion(Counter(), "{}", 3, 3), 2)
        for text, cap, generated in (("abc", 2, 2), ("a", 2, 3), ("", 1, 1), ("{}", 2, True)):
            with self.assertRaisesRegex(fixture.Rejected, "output_budget"):
                budget.check_completion(Counter(), text, cap, generated)

    def test_corpus_matches_paired_fixture(self):
        sizes = []
        for leaf in probe.LEAVES:
            path = probe.metadata_path(leaf)
            self.assertEqual(path[0:6:2], [f"table_{leaf}", f"table_{leaf // 2}", f"table_{leaf // 4}"])
            self.assertEqual(path[6:8], ["approved_join", "approved_join"])
            probe.check_fixture(path, leaf)
            sizes.append(len(fixture.encode(path)))
            for i, changed in ((1, True), (2, "removed"), (6, "unreviewed"), (8, {"left": "col_2"})):
                bad = copy.deepcopy(path)
                bad[i] = changed
                with self.assertRaisesRegex(ValueError, "missing_evidence"):
                    probe.check_fixture(bad, leaf)
        self.assertEqual(len(sizes), 10)
        self.assertEqual(max(sizes), 145)
        self.assertEqual(len(fixture.encode(probe.SALES)), 86)
        with self.assertRaisesRegex(ValueError, "fixture_leaf"):
            probe.metadata_path(1)

    def test_no_weight_mount_and_missing_files_rejected(self):
        self.assertEqual(set(probe.FILES), {"config.json", "tokenizer_config.json", "chat_template.jinja",
                                           "tokenizer.json", "merges.txt", "vocab.json"})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with self.assertRaisesRegex(ValueError, "missing_or_wrong_size"):
                probe.copy_checked(root, root / "copy")

    def test_no_implicit_authority(self):
        with (patch.object(probe.pilot_gates, "check", side_effect=ValueError("unapproved")),
              patch.object(probe.gpu_kit, "inspect_local") as local, self.assertRaisesRegex(ValueError, "unapproved")):
            probe.run()
        local.assert_not_called()
