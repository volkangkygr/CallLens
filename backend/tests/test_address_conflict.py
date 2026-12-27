import unittest

from services.address_conflict import (
    apply_address_conflicts,
    has_asr_name_conflict,
)
from schemas.evaluation import PreparedItem


class AddressConflictTests(unittest.TestCase):
    def test_murat_burak_conflict_requires_two_rep_hits(self):
        segments = [
            {"speakerLabel": "SPEAKER_00", "text": "İsmim Murat."},
            {"speakerLabel": "SPEAKER_01", "text": "Peki Burak Bey."},
            {"speakerLabel": "SPEAKER_01", "text": "Burak Bey tekrar arayın."},
        ]
        roles = {"SPEAKER_00": "Customer", "SPEAKER_01": "Representative"}
        self.assertTrue(has_asr_name_conflict(segments, roles))

    def test_rep_honorific_spelling_variant_triggers_conflict(self):
        segments = [
            {"speakerLabel": "SPEAKER_00", "text": "Nasılsınız Akif Bey?"},
            {"speakerLabel": "SPEAKER_00", "text": "Mail adresi Akif Bey."},
            {"speakerLabel": "SPEAKER_00", "text": "Açık Bey, onaylıyor musunuz?"},
        ]
        roles = {"SPEAKER_00": "Representative", "SPEAKER_01": "Customer"}
        self.assertTrue(has_asr_name_conflict(segments, roles))

    def test_single_wrong_honorific_is_ignored(self):
        segments = [
            {"speakerLabel": "SPEAKER_00", "text": "İsmim Murat."},
            {"speakerLabel": "SPEAKER_01", "text": "Burak Bey iyi günler."},
        ]
        roles = {"SPEAKER_00": "Customer", "SPEAKER_01": "Representative"}
        self.assertFalse(has_asr_name_conflict(segments, roles))

    def test_apply_overrides_listed_questions_only(self):
        segments = [
            {"speakerLabel": "SPEAKER_00", "text": "İsmim Murat."},
            {"speakerLabel": "SPEAKER_01", "text": "Burak Bey."},
            {"speakerLabel": "SPEAKER_01", "text": "Burak Bey."},
        ]
        roles = {"SPEAKER_00": "Customer", "SPEAKER_01": "Representative"}
        items = (
            PreparedItem("S-001", 1, "Yes", "ok", (), False, None),
            PreparedItem("S-003", 1, "No", "kaba", (("SEG-001", "x"),), False, None),
        )
        updated = apply_address_conflicts(items, segments, roles, frozenset({"S-003"}))
        self.assertEqual(updated[0].ai_answer, "Yes")
        self.assertEqual(updated[1].ai_answer, "Unresolved")
        self.assertEqual(updated[1].uncertainty_code, "asr_name_conflict")


if __name__ == "__main__":
    unittest.main()