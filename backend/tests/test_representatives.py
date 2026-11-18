import unittest

from repositories.calls import call_list_overlay
from repositories.representatives import (
    fold_representative_name,
    name_taken_in_company,
    representative_call_stats,
    representative_is_active,
    resolve_representative_name,
    upload_representative_status,
)


class RepresentativeNameTests(unittest.TestCase):
    def test_folded_names_conflict_inside_one_company_only(self):
        self.assertEqual(fold_representative_name("  Aslı   Hanım "), fold_representative_name("ASLI HANİM"))
        self.assertEqual(fold_representative_name("İrem"), fold_representative_name("irem"))
        records = [
            {"companyId": "sirket-a", "representativeId": "R-001", "name": "Aslı Hanım"},
            {"companyId": "sirket-b", "representativeId": "R-009", "name": "Aslı Hanım"},
        ]
        self.assertTrue(name_taken_in_company(records, "sirket-a", "aslı hanım"))
        self.assertFalse(name_taken_in_company(records, "sirket-a", "aslı hanım", ignore_id="R-001"))
        self.assertFalse(name_taken_in_company(records, "sirket-c", "Aslı Hanım"))

    def test_missing_active_flag_stays_selectable(self):
        self.assertTrue(representative_is_active({"name": "Aslı"}))
        self.assertFalse(representative_is_active({"name": "Aslı", "isActive": False}))
        records = [
            {"representativeId": "R-001", "isActive": representative_is_active({"name": "Aslı"})},
            {"representativeId": "R-002", "isActive": representative_is_active({"isActive": False})},
        ]
        active = [item["representativeId"] for item in records if item["isActive"]]
        self.assertEqual(active, ["R-001"])

    def test_average_uses_only_final_scores_and_skips_deleting(self):
        calls = [
            {
                "companyId": "sirket-a",
                "representativeId": "R-001",
                "processingStatus": "Completed",
                "evaluationStatus": "Final",
                "currentScore": 80,
                "roleRevision": 1,
                "evaluationRoleRevision": 1,
            },
            {
                "companyId": "sirket-a",
                "representativeId": "R-001",
                "processingStatus": "Completed",
                "evaluationStatus": "Provisional",
                "currentScore": 10,
            },
            {
                "companyId": "sirket-a",
                "representativeId": "R-001",
                "processingStatus": "Deleting",
                "evaluationStatus": "Final",
                "currentScore": 100,
            },
            {
                "companyId": "sirket-a",
                "representativeId": "R-001",
                "processingStatus": "Completed",
                "evaluationStatus": "Final",
                "currentScore": None,
            },
            {
                "companyId": "sirket-b",
                "representativeId": "R-001",
                "processingStatus": "Completed",
                "evaluationStatus": "Final",
                "currentScore": 0,
            },
        ]
        stats = representative_call_stats(calls, "R-001", "sirket-a")
        self.assertEqual(stats["callCount"], 3)
        self.assertEqual(stats["averageScore"], 80)
        empty = representative_call_stats([], "R-001", "sirket-a")
        self.assertEqual(empty["callCount"], 0)
        self.assertIsNone(empty["averageScore"])

    def test_upload_rejects_missing_or_inactive_and_keeps_both_names(self):
        self.assertEqual(upload_representative_status(None), "missing")
        self.assertEqual(upload_representative_status({"name": "Aslı", "isActive": False}), "inactive")
        self.assertEqual(upload_representative_status({"name": "Aslı"}), "ok")
        accepted = {
            "representativeId": "R-001",
            "representativeName": resolve_representative_name(None, "Aslı Yılmaz", "R-001"),
        }
        self.assertTrue(accepted["representativeId"])
        self.assertEqual(accepted["representativeName"], "Aslı Yılmaz")

    def test_legacy_call_defaults_name_activity_and_override(self):
        self.assertTrue(representative_is_active({}))
        self.assertEqual(resolve_representative_name(None, None, "T-01"), "T-01")
        self.assertEqual(resolve_representative_name(None, "Aslı", "T-01"), "Aslı")
        overlay = call_list_overlay(
            {"representativeId": "T-01", "currentScore": 50},
        )
        self.assertIsNone(overlay["representativeName"])
        self.assertFalse(overlay["isManuallyOverridden"])
        self.assertIsNone(overlay["originalScore"])
        self.assertEqual(overlay["finalScore"], 50)


if __name__ == "__main__":
    unittest.main()
