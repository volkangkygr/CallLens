import unittest
from datetime import datetime, timezone

from services.performance import RepresentativeNotFound, build_performance
from services.processing_time import processing_durations


def item(question_id, version, ai_answer, decision=None):
    return {
        "questionId": question_id,
        "questionVersion": version,
        "aiAnswer": ai_answer,
        "reviewerDecision": decision,
    }


def call(
    call_id,
    representative_id,
    call_date,
    score,
    items,
    status="Completed",
    evaluation_status="Final",
    role_revision=1,
    evaluation_revision=1,
    company_id="sirket-a",
):
    evaluation = None
    if evaluation_status is not None:
        evaluation = {
            "roleRevision": evaluation_revision,
            "status": evaluation_status,
            "currentScore": score,
            "items": items,
        }
    return {
        "companyId": company_id,
        "callId": call_id,
        "representativeId": representative_id,
        "callDate": call_date,
        "processingStatus": status,
        "roleRevision": role_revision,
        "evaluation": evaluation,
    }


def representative(representative_id, name, company_id="sirket-a"):
    return {
        "companyId": company_id,
        "representativeId": representative_id,
        "name": name,
    }


REPS = [
    representative("T-01", "Ayşe"),
    representative("T-02", "Mehmet"),
]


class EligibilityTests(unittest.TestCase):
    def test_only_current_final_calls_enter_the_average(self):
        calls = [
            call("C-001", "T-01", "2026-11-01", 60, [item("S-001", 1, "Yes"), item("S-002", 1, "No")]),
            call("C-002", "T-01", "2026-11-01", 100, [item("S-001", 1, "Yes")]),
            call("C-003", "T-01", "2026-11-02", 80, [item("S-001", 1, "Yes"), item("S-002", 1, "No")]),
            call(
                "C-004",
                "T-01",
                "2026-11-02",
                75,
                [item("S-001", 1, "Yes")],
                evaluation_status="Provisional",
            ),
            call("C-005", "T-01", "2026-11-03", 50, [], status="Failed", evaluation_status=None),
            call("C-006", "T-01", "2026-11-03", None, [], status="Role Review", evaluation_status=None),
            call("C-007", "T-01", "2026-11-03", 100, [item("S-001", 1, "Yes")], status="Pending"),
            call("C-008", "T-01", "2026-11-03", 100, [item("S-001", 1, "Yes")], status="Processing"),
            call(
                "C-009",
                "T-01",
                "2026-11-04",
                0,
                [item("S-001", 1, "No")],
                status="Deleting",
                evaluation_status="Final",
            ),
            call(
                "C-010",
                "T-01",
                "2026-11-04",
                100,
                [item("S-001", 1, "Yes")],
                role_revision=2,
                evaluation_revision=1,
            ),
        ]
        report = build_performance("sirket-a", calls, REPS, None)
        self.assertEqual(report["companyAverage"], 80)
        self.assertEqual(report["companyEligibleCallCount"], 3)
        self.assertEqual(
            [point["callId"] for point in report["calls"]],
            ["C-001", "C-002", "C-003"],
        )

    def test_same_date_calls_stay_separate(self):
        calls = [
            call("C-001", "T-01", "2026-11-01", 60, [item("S-001", 1, "No")]),
            call("C-002", "T-01", "2026-11-01", 100, [item("S-001", 1, "Yes")]),
        ]
        report = build_performance("sirket-a", calls, REPS, "T-01")
        self.assertEqual(
            [(point["callId"], point["callDate"], point["currentScore"]) for point in report["calls"]],
            [("C-001", "2026-11-01", 60), ("C-002", "2026-11-01", 100)],
        )

    def test_question_versions_are_not_combined(self):
        calls = [
            call("C-001", "T-01", "2026-11-01", 100, [item("S-001", 1, "Yes")]),
            call("C-002", "T-01", "2026-11-02", 0, [item("S-001", 1, "No")]),
            call("C-003", "T-01", "2026-11-03", 100, [item("S-001", 2, "Yes")]),
        ]
        report = build_performance("sirket-a", calls, REPS, None)
        by_label = {criterion["label"]: criterion["success"] for criterion in report["criteria"]}
        self.assertEqual(by_label["S-001 / v1"], (1 / 2) * 100)
        self.assertEqual(by_label["S-001 / v2"], 100)
        self.assertNotIn("S-001", by_label)

    def test_reviewer_decision_is_the_effective_criterion_answer(self):
        calls = [
            call("C-001", "T-01", "2026-11-01", 100, [item("S-001", 1, "No", "Yes")]),
        ]
        report = build_performance("sirket-a", calls, REPS, None)
        self.assertEqual(report["criteria"][0]["success"], 100)

    def test_company_average_weights_calls_not_representatives(self):
        calls = [
            call("C-001", "T-01", "2026-11-01", 100, [item("S-001", 1, "Yes")]),
            call("C-002", "T-01", "2026-11-02", 100, [item("S-001", 1, "Yes")]),
            call("C-003", "T-02", "2026-11-02", 0, [item("S-001", 1, "No")]),
        ]
        report = build_performance("sirket-a", calls, REPS, None)
        self.assertEqual(report["companyAverage"], 200 / 3)
        rows = {row["representativeId"]: row for row in report["representatives"]}
        self.assertEqual(rows["T-01"]["average"], 100)
        self.assertEqual(rows["T-02"]["average"], 0)
        self.assertEqual(rows["T-01"]["eligibleCallCount"], 2)

    def test_selected_representative_filters_series_without_changing_company_average(self):
        calls = [
            call("C-001", "T-01", "2026-11-01", 80, [item("S-001", 1, "Yes")]),
            call("C-002", "T-02", "2026-11-01", 40, [item("S-001", 1, "No")]),
        ]
        report = build_performance("sirket-a", calls, REPS, "T-01")
        self.assertEqual(report["companyAverage"], 60)
        self.assertEqual([point["callId"] for point in report["calls"]], ["C-001"])
        self.assertEqual(report["criteria"][0]["success"], 100)

    def test_empty_company_returns_no_average(self):
        calls = [
            call(
                "C-001",
                "T-01",
                "2026-11-01",
                75,
                [item("S-001", 1, "Yes")],
                evaluation_status="Provisional",
            )
        ]
        report = build_performance("sirket-a", calls, REPS, None)
        self.assertIsNone(report["companyAverage"])
        self.assertEqual(report["companyEligibleCallCount"], 0)
        self.assertEqual(report["calls"], [])
        self.assertEqual(report["criteria"], [])
        self.assertIsNone(report["representatives"][0]["average"])
        self.assertIsNone(report["representatives"][1]["average"])

    def test_other_company_records_are_ignored(self):
        calls = [
            call("C-001", "T-01", "2026-11-01", 80, [item("S-001", 1, "Yes")]),
            call(
                "C-001",
                "B-01",
                "2026-11-01",
                0,
                [item("S-001", 1, "No")],
                company_id="sirket-b",
            ),
        ]
        representatives = REPS + [representative("B-01", "Diğer", "sirket-b")]
        report = build_performance("sirket-a", calls, representatives, None)
        self.assertEqual(report["companyAverage"], 80)
        self.assertEqual([row["representativeId"] for row in report["representatives"]], ["T-01", "T-02"])
        with self.assertRaises(RepresentativeNotFound):
            build_performance("sirket-a", calls, representatives, "B-01")


class TimingTests(unittest.TestCase):
    def test_queue_active_and_end_to_end_are_separate(self):
        accepted = datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc)
        started = datetime(2026, 11, 15, 10, 2, tzinfo=timezone.utc)
        finished = datetime(2026, 11, 15, 10, 12, tzinfo=timezone.utc)
        durations = processing_durations(accepted, started, finished)
        self.assertEqual(durations["queueWaitSeconds"], 120)
        self.assertEqual(durations["activeSeconds"], 600)
        self.assertEqual(durations["endToEndSeconds"], 720)

    def test_missing_speech_start_omits_queue_and_active(self):
        accepted = datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc)
        finished = datetime(2026, 11, 15, 10, 5, tzinfo=timezone.utc)
        durations = processing_durations(accepted, None, finished)
        self.assertEqual(durations, {"endToEndSeconds": 300})
