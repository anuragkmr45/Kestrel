"""Preserve approved multilingual labels across search and analytical validation."""

import re
import unittest

from apps.interactive.catalogue import (
    identifiers,
    member_hints,
    qualified,
    query_keys,
    references,
    requested_names,
    terms,
)
from apps.interactive.language import cues, folded, literal, word_tokens


class LocalizedNames(unittest.TestCase):
    def test_marks_stay_attached_to_exact_and_alias_names(self):
        self.assertEqual(terms("कुल_ऊर्जा। ऊर्जा"), ["कुल_ऊर्जा", "ऊर्जा", "कुल"])
        self.assertIn("plant_ऊर्जा", identifiers("Plant ऊर्जा।"))
        self.assertIn("सकल उत्पादन", requested_names("मासिक सकल उत्पादन।"))
        self.assertEqual(word_tokens("खपत।शाम॥शुल्क"), ["खपत", "शाम", "शुल्क"])
        self.assertIn("नोएडा-पश्चिम", member_hints("केवल नोएडा-पश्चिम।"))
        self.assertIn("शाम", member_hints("केवल शाम।"))
        self.assertNotIn("शा", member_hints("केवल शाम।"))

    def test_qualified_identifiers_keep_exact_spelling(self):
        q = "ऊर्जा.संयंत्र.मात्रा। ऊर्जा.संयंत्र.क्षेत्र॥ Ops.Meters.Rate"
        self.assertEqual(qualified(q), ["ऊर्जा.संयंत्र", "Ops.Meters"])
        self.assertEqual(
            list(references(q)),
            [
                ("ऊर्जा.संयंत्र", "मात्रा"),
                ("ऊर्जा.संयंत्र", "क्षेत्र"),
                ("Ops.Meters", "Rate"),
            ],
        )
        self.assertEqual(qualified("क" * 64 + ".मीटर"), [])

    def test_punctuation_separates_syntax_but_a_vowel_does_not(self):
        self.assertRegex(folded("कुल शुल्क।"), literal("शुल्क"))
        self.assertNotRegex(folded("मात्रा"), literal("मात्र"))
        self.assertNotRegex(folded("कर्मचारी"), literal("री"))
        self.assertEqual(cues("हर संयंत्र की कुल ऊर्जा।"), "each संयंत्र की sum ऊर्जा।")
        self.assertEqual(cues("अधिकतम।"), "max।")
        self.assertEqual(cues("कुली"), "कुली")

    def test_no_postgres_search_operators_or_orphan_marks(self):
        text = r"""ऊर्जा! | : & <-> * \\ ; “ ” _ ाे ३ नमूना_id"""
        self.assertEqual(query_keys(text), ["ऊर्जा", "३", "नमूना", "id"])
        self.assertFalse(re.search(r"[^\w\u0900-\u097f]", "".join(query_keys(text))))
        self.assertEqual(query_keys("केवल! ! : ( ) & | _ ाे"), ["केवल"])

    def test_search_caps_and_english_identifiers_remain(self):
        labels = " ".join(f"क्षेत्र{n}" for n in range(80))
        self.assertEqual(len(query_keys(labels)), 24)
        self.assertEqual(len(terms(labels)), 32)
        self.assertLessEqual(len(identifiers(labels)), 96)
        self.assertLessEqual(len(member_hints(labels)), 192)
        self.assertEqual(terms("Total_kWh kWh"), ["total_kwh", "kwh", "total"])
        self.assertIn("order_date", identifiers("Order date"))
