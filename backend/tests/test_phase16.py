import unittest
from datetime import datetime, timezone

from repositories.performance import _telemetry_fields
from services.performance import build_performance
from services.processing_time import (
    NFR10_ACTIVE_SECONDS,
    call_duration_update,
    cleared_duration_update,
    processing_durations,
)
from services.review_rules import deletion_call_update, role_call_update
from services.scoring import ScoredItem, calibration_counts, current_score, score_answers
from services.talk_metrics import cleared_talk_metrics, stored_talk_metrics, talk_metrics


ROLES = {"SPEAKER_00": "Customer", "SPEAKER_01": "Representative"}
REPS = [{"companyId": "sirket-a", "representativeId": "T-01", "name": "Ayşe"}]


def segment(label, start, end):
    return {"speakerLabel": label, "startTime": start, "endTime": end, "text": "örnek"}


def final_call(call_id, **fields):
    payload = {
        "companyId": "sirket-a",
        "callId": call_id,
        "representativeId": "T-01",
        "callDate": "2026-11-01",
        "processingStatus": "Completed",
        "roleRevision": 1,
        "evaluation": {
            "roleRevision": 1,
            "status": "Final",
            "currentScore": 80,
            "items": [],
        },
    }
    payload.update(fields)
    return payload


class TalkMetricTests(unittest.TestCase):
    def test_overlap_is_counted_once_and_silence_is_internal(self):
        metrics = talk_metrics(
            [
                segment("SPEAKER_01", 0, 10),
                segment("SPEAKER_00", 8, 12),
                segment("SPEAKER_01", 16, 18),
            ],
            ROLES,
        )
        self.assertEqual(metrics["representativeTalkSeconds"], 12)
        self.assertEqual(metrics["customerTalkSeconds"], 4)
        self.assertEqual(metrics["recordingDurationSeconds"], 18)
        self.assertEqual(metrics["overlapSeconds"], 2)
        self.assertEqual(metrics["silenceSeconds"], 4)
        self.assertEqual(metrics["longestSilenceSeconds"], 4)
        self.assertEqual(metrics["firstResponseSeconds"], 0)
        self.assertEqual(metrics["turnCount"], 3)
        shares = {item["speakerLabel"]: item["share"] for item in metrics["speakerShares"]}
        self.assertAlmostEqual(shares["SPEAKER_01"], 12 / 16)
        self.assertAlmostEqual(shares["SPEAKER_00"], 4 / 16)

    def test_same_speaker_overlap_is_not_double_counted(self):
        metrics = talk_metrics(
            [segment("SPEAKER_01", 0, 5), segment("SPEAKER_01", 2, 6)],
            {"SPEAKER_01": "Representative", "SPEAKER_00": "Customer"},
        )
        self.assertEqual(metrics["representativeTalkSeconds"], None)
        self.assertEqual(metrics["overlapSeconds"], 0)
        self.assertEqual(metrics["turnCount"], 1)
        self.assertEqual(metrics["speakerShares"][0]["seconds"], 6)

    def test_customer_overlap_and_three_speaker_overlap_count_once(self):
        roles = {
            "SPEAKER_00": "Customer",
            "SPEAKER_01": "Representative",
            "SPEAKER_02": "Customer",
        }
        metrics = talk_metrics(
            [
                segment("SPEAKER_01", 0, 10),
                segment("SPEAKER_00", 0, 10),
                segment("SPEAKER_02", 0, 10),
            ],
            roles,
        )
        self.assertEqual(metrics["overlapSeconds"], 10)
        self.assertEqual(metrics["representativeTalkSeconds"], 10)
        self.assertEqual(metrics["customerTalkSeconds"], 10)
        self.assertEqual(metrics["firstResponseSeconds"], 0)
        self.assertAlmostEqual(sum(item["share"] for item in metrics["speakerShares"]), 1)

    def test_role_review_keeps_label_durations_only(self):
        metrics = talk_metrics(
            [segment("SPEAKER_00", 1, 4), segment("SPEAKER_01", 6, 9)],
            None,
        )
        self.assertIsNone(metrics["representativeTalkSeconds"])
        self.assertIsNone(metrics["customerTalkSeconds"])
        self.assertIsNone(metrics["firstResponseSeconds"])
        self.assertEqual(metrics["silenceSeconds"], 2)
        self.assertEqual(metrics["longestSilenceSeconds"], 2)
        self.assertEqual(metrics["turnCount"], 2)
        self.assertEqual(len(metrics["speakerShares"]), 2)

    def test_first_response_is_the_representative_start(self):
        metrics = talk_metrics(
            [segment("SPEAKER_00", 0, 3), segment("SPEAKER_01", 5, 8)],
            ROLES,
        )
        self.assertEqual(metrics["firstResponseSeconds"], 5)
        self.assertEqual(metrics["silenceSeconds"], 2)
        self.assertEqual(metrics["representativeTalkSeconds"], 3)

    def test_invalid_and_empty_segments_do_not_invent_role_time(self):
        metrics = talk_metrics(
            [segment("SPEAKER_00", 5, 1), {"speakerLabel": "SPEAKER_00", "startTime": True}],
            ROLES,
        )
        self.assertEqual(metrics["turnCount"], 0)
        self.assertEqual(metrics["speakerShares"], [])
        self.assertEqual(metrics["silenceSeconds"], 0)
        self.assertIsNone(metrics["representativeTalkSeconds"])

    def test_cleared_metrics_are_absent_for_old_calls(self):
        self.assertTrue(all(value is None for value in cleared_talk_metrics().values()))
        stored = stored_talk_metrics({})
        self.assertIsNone(stored["turnCount"])
        self.assertIsNone(stored["speakerShares"])
        self.assertIsNone(stored["overlapSeconds"])
        kept = stored_talk_metrics(
            {"turnCount": 2, "speakerShares": [], "overlapSeconds": 0, "silenceSeconds": -1}
        )
        self.assertEqual(kept["turnCount"], 2)
        self.assertEqual(kept["speakerShares"], [])
        self.assertEqual(kept["overlapSeconds"], 0)
        self.assertIsNone(kept["silenceSeconds"])


class DurationCopyTests(unittest.TestCase):
    def test_completed_call_copies_task_durations_without_scanning(self):
        accepted = datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc)
        started = datetime(2026, 11, 15, 10, 2, tzinfo=timezone.utc)
        finished = datetime(2026, 11, 15, 10, 12, tzinfo=timezone.utc)
        copied = call_duration_update(processing_durations(accepted, started, finished))
        self.assertEqual(
            copied,
            {
                "queueWaitSeconds": 120.0,
                "activeSeconds": 600.0,
                "endToEndSeconds": 720.0,
            },
        )

    def test_missing_active_time_is_cleared_on_the_call(self):
        accepted = datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc)
        finished = datetime(2026, 11, 15, 10, 5, tzinfo=timezone.utc)
        copied = call_duration_update(processing_durations(accepted, None, finished))
        self.assertIsNone(copied["queueWaitSeconds"])
        self.assertIsNone(copied["activeSeconds"])
        self.assertEqual(copied["endToEndSeconds"], 300.0)
        self.assertEqual(set(cleared_duration_update()), set(copied))
        self.assertTrue(all(value is None for value in cleared_duration_update().values()))


class CalibrationTests(unittest.TestCase):
    def test_counters_ignore_confirmations_and_keep_the_score_formula(self):
        items = [
            ScoredItem("Yes", "No", True),
            ScoredItem("Yes", "Yes", False),
            ScoredItem("No", None, False),
            ScoredItem("Unresolved", "Yes", True),
            ScoredItem("Unresolved", None, False),
        ]
        counts = calibration_counts(items)
        self.assertEqual(counts["aiYesNoCount"], 3)
        self.assertEqual(counts["reviewerOverrideCount"], 1)
        self.assertEqual(counts["uncertaintyCount"], 2)
        self.assertEqual(counts["humanResolvedCount"], 1)
        self.assertEqual(score_answers(["Yes", "Yes", "No", "No"]), 50)
        self.assertEqual(current_score(items[:4]), 50)
        self.assertEqual(score_answers(["Yes", "Yes", "Yes", "Yes", "No"]), 80)

    def test_company_agreement_deviation_and_median_stay_out_of_the_rubric(self):
        changed = final_call(
            "C-001",
            originalScore=100,
            aiYesNoCount=4,
            reviewerOverrideCount=1,
            uncertaintyCount=1,
            humanResolvedCount=0,
            activeSeconds=1000,
        )
        changed["evaluation"]["currentScore"] = 80
        steady = final_call(
            "C-002",
            callDate="2026-11-02",
            originalScore=50,
            aiYesNoCount=2,
            reviewerOverrideCount=0,
            uncertaintyCount=0,
            humanResolvedCount=1,
            activeSeconds=100,
        )
        steady["evaluation"]["currentScore"] = 50
        legacy = final_call("C-003", callDate="2026-11-03")
        legacy["evaluation"]["currentScore"] = 60
        provisional = final_call("C-004", activeSeconds=50, processingStatus="Completed")
        provisional["evaluation"]["status"] = "Provisional"
        deleting = final_call("C-005", processingStatus="Deleting", activeSeconds=5)
        other = final_call(
            "C-009",
            companyId="sirket-b",
            activeSeconds=30,
            aiYesNoCount=9,
            reviewerOverrideCount=9,
            uncertaintyCount=0,
            humanResolvedCount=0,
            originalScore=0,
        )
        report = build_performance(
            "sirket-a",
            [changed, steady, legacy, provisional, deleting, other],
            REPS,
            None,
        )
        self.assertEqual(report["companyAverage"], (80 + 50 + 60) / 3)
        self.assertEqual(report["calibrationCallCount"], 2)
        self.assertAlmostEqual(report["decisionAgreementRate"], (5 / 6) * 100)
        self.assertEqual(report["changedItemCount"], 1)
        self.assertEqual(report["averageScoreDeviation"], -10)
        self.assertEqual(report["measuredCallCount"], 3)
        self.assertAlmostEqual(report["averageActiveSeconds"], (1000 + 100 + 50) / 3)
        self.assertEqual(report["nfr10ThresholdSeconds"], NFR10_ACTIVE_SECONDS)
        self.assertEqual(report["nfr10ExceededCount"], 1)

    def test_average_active_seconds_and_unmeasured_company_stay_empty(self):
        first = final_call("C-001", activeSeconds=100, processingStatus="Pending")
        second = final_call("C-002", activeSeconds=900, processingStatus="Failed")
        report = build_performance("sirket-a", [first, second], REPS, None)
        self.assertEqual(report["measuredCallCount"], 2)
        self.assertEqual(report["averageActiveSeconds"], 500)
        self.assertEqual(report["nfr10ExceededCount"], 0)
        self.assertEqual(report["calibrationCallCount"], 0)
        self.assertIsNone(report["decisionAgreementRate"])
        self.assertEqual(report["changedItemCount"], 0)
        self.assertIsNone(report["averageScoreDeviation"])
        self.assertIsNone(report["companyAverage"])

    def test_telemetry_reader_drops_bool_and_partial_counters(self):
        parsed = _telemetry_fields(
            {
                "originalScore": 80,
                "aiYesNoCount": 4,
                "reviewerOverrideCount": True,
                "activeSeconds": 12.5,
                "queueWaitSeconds": -1,
            }
        )
        self.assertEqual(parsed["originalScore"], 80)
        self.assertEqual(parsed["aiYesNoCount"], 4)
        self.assertIsNone(parsed["reviewerOverrideCount"])
        self.assertEqual(parsed["activeSeconds"], 12.5)
        self.assertIsNone(parsed["queueWaitSeconds"])
        self.assertIsNone(parsed["humanResolvedCount"])

    def test_role_change_and_deletion_clear_telemetry(self):
        roles = role_call_update(2, ROLES)
        deletion = deletion_call_update()
        for patch in (roles, deletion):
            self.assertIsNone(patch["representativeTalkSeconds"])
            self.assertIsNone(patch["speakerShares"])
            self.assertIsNone(patch["aiYesNoCount"])
            self.assertIsNone(patch["reviewerOverrideCount"])
            self.assertIsNone(patch["activeSeconds"])
            self.assertIsNone(patch["queueWaitSeconds"])
            self.assertIsNone(patch["endToEndSeconds"])
        self.assertIsNone(roles["currentScore"])
        self.assertIsNone(roles["originalScore"])
        self.assertEqual(deletion["processingStatus"], "Deleting")


if __name__ == "__main__":
    unittest.main()
