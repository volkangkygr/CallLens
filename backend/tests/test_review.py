import unittest

from services.review_rules import (
    AI_FIELDS,
    advance_role_revision,
    apply_item_decision,
    deletion_call_update,
    evaluation_task_body,
    item_decision_update,
    normalize_role_assignments,
    open_task_ids,
    role_call_update,
    role_change_allowed,
)
from services.scoring import ScoredItem, current_score, evaluation_status, original_score

LABELS = {"SPEAKER_00", "SPEAKER_01"}


class FlagClosureTests(unittest.TestCase):
    def test_reviewer_yes_closes_a_flagged_answer(self):
        items = [
            ScoredItem("Yes", "Yes", True),
            ScoredItem("No", None, False),
        ]
        self.assertEqual(evaluation_status(items), "Final")
        self.assertEqual(current_score(items), 50)
        self.assertEqual(original_score(items), 50)

    def test_flag_without_a_decision_stays_provisional(self):
        items = [ScoredItem("Yes", None, True)]
        self.assertEqual(evaluation_status(items), "Provisional")
        self.assertEqual(current_score(items), 100)

    def test_unresolved_yes_decision_reaches_eighty_and_keeps_the_original(self):
        items = [
            ScoredItem("Yes", None, False),
            ScoredItem("Yes", None, False),
            ScoredItem("Yes", None, False),
            ScoredItem("No", None, False),
            ScoredItem("Unresolved", "Yes", True),
        ]
        self.assertEqual(original_score(items), 75)
        self.assertEqual(current_score(items), 80)
        self.assertEqual(evaluation_status(items), "Final")


class DecisionPatchTests(unittest.TestCase):
    def test_decision_patch_leaves_ai_fields_untouched(self):
        item = {
            "aiAnswer": "No",
            "explanation": "Karşılama duyulmuyor.",
            "evidence": [{"segmentId": "SEG-001", "quote": "merhaba"}],
            "uncertaintyFlag": True,
            "reviewReason": "İnceleme gerekli.",
            "reviewerDecision": None,
            "originalScore": 75,
        }
        patch = item_decision_update("Yes", "uid-1")
        self.assertEqual(set(patch), {"reviewerDecision", "decidedBy"})
        self.assertTrue(set(patch).isdisjoint(AI_FIELDS))
        updated = apply_item_decision(item, "Yes", "uid-1", "2026-11-15T12:00:00+00:00")
        for field in AI_FIELDS:
            self.assertEqual(updated[field], item[field])
        self.assertEqual(updated["originalScore"], item["originalScore"])
        self.assertEqual(updated["reviewerDecision"], "Yes")
        self.assertEqual(updated["decidedBy"], "uid-1")


class RoleChangeTests(unittest.TestCase):
    def test_one_customer_and_one_representative_are_required(self):
        assigned = normalize_role_assignments(
            LABELS,
            {"SPEAKER_00": "Customer", "SPEAKER_01": "Representative"},
        )
        self.assertEqual(
            assigned,
            {"SPEAKER_00": "Customer", "SPEAKER_01": "Representative"},
        )
        self.assertIsNone(
            normalize_role_assignments(
                LABELS,
                {"SPEAKER_00": "Customer", "SPEAKER_01": "Customer"},
            )
        )
        self.assertIsNone(
            normalize_role_assignments(
                LABELS,
                {"SPEAKER_00": "Representative", "SPEAKER_02": "Customer"},
            )
        )
        self.assertIsNone(normalize_role_assignments({"SPEAKER_00"}, {"SPEAKER_00": "Customer"}))

    def test_one_representative_and_several_customers_are_valid(self):
        labels = {"SPEAKER_00", "SPEAKER_01", "SPEAKER_02"}
        assigned = normalize_role_assignments(
            labels,
            {
                "SPEAKER_00": "Representative",
                "SPEAKER_01": "Customer",
                "SPEAKER_02": "Customer",
            },
        )
        self.assertEqual(
            assigned,
            {
                "SPEAKER_00": "Representative",
                "SPEAKER_01": "Customer",
                "SPEAKER_02": "Customer",
            },
        )
        self.assertIsNone(
            normalize_role_assignments(
                labels,
                {
                    "SPEAKER_00": "Representative",
                    "SPEAKER_01": "Representative",
                    "SPEAKER_02": "Customer",
                },
            )
        )
        self.assertIsNone(
            normalize_role_assignments(
                labels,
                {
                    "SPEAKER_00": "Customer",
                    "SPEAKER_01": "Customer",
                    "SPEAKER_02": "Customer",
                },
            )
        )
        self.assertTrue(role_change_allowed("Role Review", "evaluation", labels))
        self.assertFalse(
            role_change_allowed(
                "Completed",
                "evaluation",
                {"SPEAKER_00", "SPEAKER_01", "SPEAKER_02", "SPEAKER_03", "SPEAKER_04"},
            )
        )

    def test_role_change_needs_a_saved_two_speaker_transcript(self):
        self.assertTrue(role_change_allowed("Role Review", "evaluation", LABELS))
        self.assertTrue(role_change_allowed("Completed", "evaluation", LABELS))
        self.assertTrue(role_change_allowed("Failed", "evaluation", LABELS))
        self.assertFalse(role_change_allowed("Failed", "speech", LABELS))
        self.assertFalse(role_change_allowed("Failed", None, LABELS))
        self.assertFalse(role_change_allowed("Pending", "evaluation", LABELS))
        self.assertFalse(role_change_allowed("Processing", "speech", LABELS))
        self.assertFalse(role_change_allowed("Deleting", "evaluation", LABELS))
        self.assertFalse(role_change_allowed("Completed", "evaluation", {"SPEAKER_00"}))

    def test_confirmed_roles_queue_evaluation_and_clear_the_score(self):
        self.assertEqual(advance_role_revision(1), 2)
        self.assertIsNone(advance_role_revision(None))
        roles = {"SPEAKER_00": "Representative", "SPEAKER_01": "Customer"}
        call = role_call_update(2, roles)
        self.assertEqual(call["roleRevision"], 2)
        self.assertEqual(call["confirmedRoleMap"], roles)
        self.assertEqual(call["speakerRoles"], roles)
        self.assertEqual(call["processingStatus"], "Pending")
        self.assertEqual(call["processingStage"], "evaluation")
        self.assertIsNone(call["currentScore"])
        self.assertIsNone(call["evaluationStatus"])
        self.assertNotIn("segments", call)
        self.assertNotIn("notes", call)
        task = evaluation_task_body("sirket-a", "C-001", "task-2", 2)
        self.assertEqual(task["stage"], "evaluation")
        self.assertEqual(task["state"], "Pending")
        self.assertEqual(task["roleRevision"], 2)
        self.assertNotEqual(task["stage"], "speech")


class DeletionTests(unittest.TestCase):
    def test_deletion_clears_the_score_and_invalidates_open_tasks(self):
        update = deletion_call_update()
        self.assertEqual(update["processingStatus"], "Deleting")
        self.assertIsNone(update["currentScore"])
        self.assertIsNone(update["evaluationStatus"])
        tasks = [
            {"taskId": "open", "state": "Pending"},
            {"taskId": "active", "state": "Active"},
            {"taskId": "done", "state": "Completed"},
            {"taskId": "failed", "state": "Failed"},
        ]
        self.assertEqual(open_task_ids(tasks), ["open", "active"])


if __name__ == "__main__":
    unittest.main()
