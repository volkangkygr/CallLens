import unittest
from datetime import datetime, timedelta, timezone

from repositories.tasks import (
    choose_claim,
    is_speech_stage,
    is_stale_timestamp,
    write_gate,
)

NOW = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
FRESH = NOW - timedelta(seconds=20)
STALE = NOW - timedelta(seconds=181)


def task(**overrides):
    base = {
        "taskId": "task-1",
        "companyId": "sirket-a",
        "callId": "C-001",
        "state": "Pending",
        "stage": None,
        "roleRevision": 1,
        "ownerId": None,
        "createdAt": FRESH,
        "lastUpdated": FRESH,
    }
    base.update(overrides)
    return base


class QueueSelectionTests(unittest.TestCase):
    def test_speech_stage_accepts_new_and_speech_tasks(self):
        self.assertTrue(is_speech_stage(None))
        self.assertTrue(is_speech_stage("speech"))
        self.assertFalse(is_speech_stage("evaluation"))

    def test_missing_timestamp_is_stale(self):
        self.assertTrue(is_stale_timestamp(None, NOW))
        self.assertFalse(is_stale_timestamp(FRESH, NOW))
        self.assertTrue(is_stale_timestamp(STALE, NOW))

    def test_oldest_pending_speech_task_is_claimed(self):
        older = task(taskId="old", createdAt=STALE, lastUpdated=STALE)
        newer = task(taskId="new", callId="C-002", createdAt=FRESH, lastUpdated=FRESH)
        evaluation = task(
            taskId="eval",
            callId="C-003",
            stage="evaluation",
            createdAt=STALE - timedelta(hours=1),
        )
        chosen = choose_claim([], [newer, evaluation, older], "worker-a", NOW)
        self.assertEqual(chosen["taskId"], "old")

    def test_pending_without_created_at_uses_last_updated(self):
        dated = task(taskId="dated", createdAt=None, lastUpdated=FRESH)
        older = task(taskId="older", createdAt=None, lastUpdated=STALE)
        chosen = choose_claim([], [dated, older], "worker-a", NOW)
        self.assertEqual(chosen["taskId"], "older")

    def test_fresh_active_task_blocks_the_slot(self):
        active = task(state="Active", stage="speech", ownerId="worker-b", lastUpdated=FRESH)
        pending = task(taskId="waiting", callId="C-002")
        self.assertEqual(choose_claim([active], [pending], "worker-a", NOW), "busy")

    def test_stale_active_task_is_reclaimed_before_pending(self):
        active = task(
            taskId="stuck",
            state="Active",
            stage="speech",
            ownerId="worker-b",
            lastUpdated=STALE,
        )
        pending = task(taskId="waiting", callId="C-002", createdAt=STALE)
        chosen = choose_claim([active], [pending], "worker-a", NOW)
        self.assertEqual(chosen["taskId"], "stuck")

    def test_owner_keeps_its_active_task(self):
        active = task(state="Active", stage="speech", ownerId="worker-a", lastUpdated=FRESH)
        chosen = choose_claim([active], [], "worker-a", NOW)
        self.assertEqual(chosen["taskId"], "task-1")

    def test_evaluation_active_task_holds_the_slot(self):
        active = task(
            state="Active",
            stage="evaluation",
            ownerId="worker-b",
            lastUpdated=STALE,
        )
        pending = task(taskId="waiting", callId="C-002")
        self.assertEqual(choose_claim([active], [pending], "worker-a", NOW), "busy")

    def test_no_speech_work_returns_none(self):
        evaluation = task(stage="evaluation")
        self.assertIsNone(choose_claim([], [evaluation], "worker-a", NOW))


class WriteGateTests(unittest.TestCase):
    def test_matching_active_task_can_write(self):
        gate = write_gate(
            task(state="Active", ownerId="worker-a"),
            {"companyId": "sirket-a", "roleRevision": 1, "processingStatus": "Processing"},
            owner_id="worker-a",
            company_id="sirket-a",
            call_id="C-001",
            role_revision=1,
        )
        self.assertEqual(gate, "ok")

    def test_deleting_call_invalidates_the_task(self):
        gate = write_gate(
            task(state="Active", ownerId="worker-a"),
            {"companyId": "sirket-a", "roleRevision": 1, "processingStatus": "Deleting"},
            owner_id="worker-a",
            company_id="sirket-a",
            call_id="C-001",
            role_revision=1,
        )
        self.assertEqual(gate, "invalidate")

    def test_role_mismatch_invalidates_the_task(self):
        gate = write_gate(
            task(state="Active", ownerId="worker-a", roleRevision=1),
            {"companyId": "sirket-a", "roleRevision": 2, "processingStatus": "Processing"},
            owner_id="worker-a",
            company_id="sirket-a",
            call_id="C-001",
            role_revision=1,
        )
        self.assertEqual(gate, "invalidate")

    def test_missing_call_invalidates_the_task(self):
        gate = write_gate(
            task(state="Active", ownerId="worker-a"),
            None,
            owner_id="worker-a",
            company_id="sirket-a",
            call_id="C-001",
            role_revision=1,
        )
        self.assertEqual(gate, "invalidate")

    def test_other_owner_discards_the_result(self):
        gate = write_gate(
            task(state="Active", ownerId="worker-b"),
            {"companyId": "sirket-a", "roleRevision": 1, "processingStatus": "Processing"},
            owner_id="worker-a",
            company_id="sirket-a",
            call_id="C-001",
            role_revision=1,
        )
        self.assertEqual(gate, "discard")

    def test_invalidated_task_is_discarded(self):
        gate = write_gate(
            task(state="Invalidated", ownerId="worker-a"),
            {"companyId": "sirket-a", "roleRevision": 1, "processingStatus": "Processing"},
            owner_id="worker-a",
            company_id="sirket-a",
            call_id="C-001",
            role_revision=1,
        )
        self.assertEqual(gate, "discard")


if __name__ == "__main__":
    unittest.main()
