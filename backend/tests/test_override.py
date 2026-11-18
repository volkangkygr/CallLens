import unittest

from services.review_rules import (
    AI_FIELDS,
    OverrideReasonTooLong,
    clean_override_reason,
    clear_item_decision,
    manually_overridden,
    override_flag_update,
    revert_item_decisions,
    role_call_update,
)
from services.scoring import ScoredItem, current_score, evaluation_status, original_score


def _scored(items: list[dict]) -> list[ScoredItem]:
    return [
        ScoredItem(
            item["aiAnswer"],
            item.get("reviewerDecision"),
            item["uncertaintyFlag"],
        )
        for item in items
    ]


class OverrideTests(unittest.TestCase):
    def test_long_reason_is_rejected_without_touching_the_quote(self):
        with self.assertRaises(OverrideReasonTooLong):
            clean_override_reason("a" * 301)
        self.assertEqual(clean_override_reason("  kısa gerekçe  "), "kısa gerekçe")
        self.assertIsNone(clean_override_reason("   "))
        item = {
            "aiAnswer": "No",
            "explanation": "Karşılama yok.",
            "evidence": [{"segmentId": "SEG-001", "quote": "merhaba"}],
            "uncertaintyFlag": False,
            "reviewReason": "İnceleme gerekli.",
            "reviewerDecision": "Yes",
            "overrideReason": "Müşteri duyuluyor.",
        }
        cleared = clear_item_decision(item)
        for field in AI_FIELDS:
            self.assertEqual(cleared[field], item[field])
        self.assertEqual(cleared["evidence"][0]["quote"], "merhaba")
        self.assertIsNone(cleared["reviewerDecision"])
        self.assertIsNone(cleared["overrideReason"])

    def test_single_revert_keeps_the_other_decision(self):
        items = [
            {
                "questionId": "S-001",
                "aiAnswer": "No",
                "reviewerDecision": "Yes",
                "uncertaintyFlag": False,
                "evidence": [{"quote": "bir"}],
            },
            {
                "questionId": "S-002",
                "aiAnswer": "Yes",
                "reviewerDecision": "No",
                "uncertaintyFlag": False,
                "evidence": [{"quote": "iki"}],
            },
        ]
        reverted = revert_item_decisions(items, "S-001")
        self.assertIsNone(reverted[0]["reviewerDecision"])
        self.assertEqual(reverted[1]["reviewerDecision"], "No")
        self.assertEqual(reverted[0]["aiAnswer"], "No")
        self.assertEqual(reverted[0]["evidence"][0]["quote"], "bir")
        self.assertTrue(manually_overridden(reverted))
        self.assertEqual(override_flag_update(True, "uid-1", "stamp")["isManuallyOverridden"], True)

    def test_full_revert_restores_the_ai_score_and_reopens_a_flag(self):
        items = [
            {
                "questionId": "S-001",
                "aiAnswer": "Yes",
                "reviewerDecision": "No",
                "uncertaintyFlag": True,
            },
            {
                "questionId": "S-002",
                "aiAnswer": "No",
                "reviewerDecision": "Yes",
                "uncertaintyFlag": False,
            },
        ]
        reverted = revert_item_decisions(items, None)
        scored = _scored(reverted)
        self.assertFalse(manually_overridden(reverted))
        self.assertEqual(current_score(scored), original_score(scored))
        self.assertEqual(evaluation_status(scored), "Provisional")
        self.assertFalse(override_flag_update(False, None, None)["isManuallyOverridden"])
        self.assertIsNone(override_flag_update(False, None, None)["lastOverriddenBy"])
        cleared = role_call_update(2, {"SPEAKER_00": "Customer", "SPEAKER_01": "Representative"})
        self.assertIsNone(cleared["currentScore"])
        self.assertFalse(cleared["isManuallyOverridden"])
        self.assertIsNone(cleared["lastOverriddenAt"])


if __name__ == "__main__":
    unittest.main()
