import unittest
from datetime import datetime, timezone

from services.performance import (
    InvalidPerformanceDate,
    RepresentativeNotFound,
    build_performance,
)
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
    csat_score=None,
    csat_count=None,
    csat_mismatch=None,
):
    evaluation = None
    if evaluation_status is not None:
        evaluation = {
            "roleRevision": evaluation_revision,
            "status": evaluation_status,
            "currentScore": score,
            "items": items,
        }
    payload = {
        "companyId": company_id,
        "callId": call_id,
        "representativeId": representative_id,
        "callDate": call_date,
        "processingStatus": status,
        "roleRevision": role_revision,
        "evaluation": evaluation,
    }
    if csat_score is not None:
        payload["csatScore"] = csat_score
    if csat_count is not None:
        payload["csatCount"] = csat_count
    if csat_mismatch is not None:
        payload["csatMismatchFlag"] = csat_mismatch
    return payload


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


class CsatMetricTests(unittest.TestCase):
    def test_vote_weighted_average_stays_outside_the_rubric(self):
        calls = [
            call(
                "C-001",
                "T-01",
                "2026-11-01",
                100,
                [item("S-001", 1, "Yes")],
                csat_score=5,
                csat_count=1,
            ),
            call(
                "C-002",
                "T-01",
                "2026-11-02",
                0,
                [item("S-001", 1, "No")],
                csat_score=1,
                csat_count=3,
            ),
            call(
                "C-003",
                "T-01",
                "2026-11-03",
                40,
                [item("S-001", 1, "No")],
                evaluation_status="Provisional",
                csat_score=5,
                csat_count=1,
            ),
        ]
        report = build_performance("sirket-a", calls, REPS, None)
        self.assertEqual(report["companyAverage"], 50)
        self.assertEqual(report["companyEligibleCallCount"], 2)
        self.assertEqual(report["companyCsatAverage"], 2.6)
        self.assertEqual(report["companyCsatVoteCount"], 5)
        self.assertEqual(report["companyCsatRatedCallCount"], 3)
        row = report["representatives"][0]
        self.assertEqual(row["representativeId"], "T-01")
        self.assertEqual(row["average"], 50)
        self.assertEqual(row["csatAverage"], 2.6)
        self.assertEqual(row["csatVoteCount"], 5)
        self.assertEqual(row["csatRatedCallCount"], 3)
        filtered = build_performance("sirket-a", calls, REPS, "T-02")
        self.assertEqual(filtered["companyCsatAverage"], 2.6)
        self.assertEqual(filtered["companyAverage"], 50)

    def test_representative_without_votes_has_no_csat_average(self):
        calls = [
            call(
                "C-001",
                "T-01",
                "2026-11-01",
                80,
                [item("S-001", 1, "Yes")],
                csat_score=4,
                csat_count=2,
            ),
            call("C-002", "T-02", "2026-11-01", 60, [item("S-001", 1, "Yes")]),
        ]
        report = build_performance("sirket-a", calls, REPS, None)
        rows = {row["representativeId"]: row for row in report["representatives"]}
        self.assertIsNone(rows["T-02"]["csatAverage"])
        self.assertEqual(rows["T-02"]["csatVoteCount"], 0)
        self.assertEqual(rows["T-02"]["csatRatedCallCount"], 0)
        self.assertEqual(rows["T-02"]["csatMismatchCount"], 0)
        self.assertEqual(rows["T-02"]["average"], 60)
        self.assertEqual(rows["T-01"]["csatAverage"], 4)

    def test_deleting_call_is_left_out_of_csat(self):
        calls = [
            call(
                "C-001",
                "T-01",
                "2026-11-01",
                80,
                [item("S-001", 1, "Yes")],
                csat_score=5,
                csat_count=2,
            ),
            call(
                "C-002",
                "T-01",
                "2026-11-02",
                0,
                [item("S-001", 1, "No")],
                status="Deleting",
                csat_score=1,
                csat_count=10,
                csat_mismatch=True,
            ),
        ]
        report = build_performance("sirket-a", calls, REPS, None)
        self.assertEqual(report["companyAverage"], 80)
        self.assertEqual(report["companyCsatAverage"], 5)
        self.assertEqual(report["companyCsatVoteCount"], 2)
        self.assertEqual(report["companyCsatRatedCallCount"], 1)
        self.assertEqual(report["companyCsatMismatchCount"], 0)
        self.assertEqual(report["representatives"][0]["csatVoteCount"], 2)
        self.assertEqual(report["representatives"][0]["csatMismatchCount"], 0)

    def test_mismatch_count_ignores_missing_and_false_flags(self):
        calls = [
            call(
                "C-001",
                "T-01",
                "2026-11-01",
                90,
                [item("S-001", 1, "Yes")],
                csat_score=1,
                csat_count=1,
                csat_mismatch=True,
            ),
            call(
                "C-002",
                "T-01",
                "2026-11-02",
                90,
                [item("S-001", 1, "Yes")],
                csat_score=5,
                csat_count=1,
                csat_mismatch=False,
            ),
            call(
                "C-003",
                "T-02",
                "2026-11-02",
                40,
                [item("S-001", 1, "No")],
                csat_score=2,
                csat_count=2,
            ),
        ]
        report = build_performance("sirket-a", calls, REPS, None)
        rows = {row["representativeId"]: row for row in report["representatives"]}
        self.assertEqual(rows["T-01"]["csatMismatchCount"], 1)
        self.assertEqual(rows["T-01"]["csatRatedCallCount"], 2)
        self.assertEqual(rows["T-01"]["csatAverage"], 3)
        self.assertEqual(rows["T-02"]["csatMismatchCount"], 0)
        self.assertEqual(rows["T-02"]["csatVoteCount"], 2)
        self.assertEqual(report["companyCsatMismatchCount"], 1)

    def test_legacy_call_without_csat_fields_stays_unrated(self):
        legacy = call("C-001", "T-01", "2026-11-01", 80, [item("S-001", 1, "Yes")])
        broken = call("C-002", "T-01", "2026-11-02", 100, [item("S-001", 1, "Yes")])
        broken["csatCount"] = True
        broken["csatScore"] = True
        broken["csatMismatchFlag"] = "yes"
        counted_without_score = call(
            "C-003",
            "T-01",
            "2026-11-03",
            100,
            [item("S-001", 1, "Yes")],
            csat_count=4,
        )
        other_company = call(
            "C-009",
            "B-01",
            "2026-11-01",
            0,
            [item("S-001", 1, "No")],
            company_id="sirket-b",
            csat_score=1,
            csat_count=9,
            csat_mismatch=True,
        )
        report = build_performance(
            "sirket-a",
            [legacy, broken, counted_without_score, other_company],
            REPS + [representative("B-01", "Diğer", "sirket-b")],
            None,
        )
        self.assertEqual(report["companyAverage"], 280 / 3)
        self.assertIsNone(report["companyCsatAverage"])
        self.assertEqual(report["companyCsatVoteCount"], 0)
        self.assertEqual(report["companyCsatRatedCallCount"], 0)
        self.assertEqual(report["companyCsatMismatchCount"], 0)
        self.assertIsNone(report["representatives"][0]["csatAverage"])
        self.assertEqual(report["representatives"][0]["csatVoteCount"], 0)


class DateWindowTests(unittest.TestCase):
    def _sample(self):
        inside_start = call(
            "C-001",
            "T-01",
            "2026-11-01",
            60,
            [item("S-001", 1, "Yes"), item("S-002", 1, "No")],
            csat_score=2,
            csat_count=1,
            csat_mismatch=True,
        )
        inside_start.update(
            {
                "originalScore": 100,
                "aiYesNoCount": 2,
                "reviewerOverrideCount": 1,
                "uncertaintyCount": 0,
                "humanResolvedCount": 0,
                "activeSeconds": 100,
                "recordingDurationSeconds": 180,
            }
        )
        inside_end = call(
            "C-002",
            "T-01",
            "2026-11-15",
            100,
            [item("S-001", 1, "Yes")],
            csat_score=5,
            csat_count=1,
        )
        inside_end.update(
            {
                "originalScore": 100,
                "aiYesNoCount": 1,
                "reviewerOverrideCount": 0,
                "uncertaintyCount": 0,
                "humanResolvedCount": 0,
                "activeSeconds": 300,
                "recordingDurationSeconds": 240,
            }
        )
        other_rep = call(
            "C-003",
            "T-02",
            "2026-11-15",
            80,
            [item("S-001", 2, "Yes"), item("S-002", 2, "No")],
        )
        other_rep["activeSeconds"] = 1200
        other_rep["recordingDurationSeconds"] = 360
        before = call("C-004", "T-01", "2026-10-31", 0, [item("S-001", 1, "No")])
        before.update({"csatScore": 1, "csatCount": 4, "activeSeconds": 10})
        after = call("C-005", "T-02", "2026-11-16", 40, [item("S-001", 1, "No")])
        provisional = call(
            "C-006",
            "T-01",
            "2026-11-15",
            0,
            [item("S-001", 1, "Unresolved")],
            evaluation_status="Provisional",
        )
        undated = call("C-007", "T-01", "not-a-date", 100, [item("S-001", 1, "Yes")])
        undated["activeSeconds"] = 40
        return [inside_start, inside_end, other_rep, before, after, provisional, undated]

    def test_bounds_are_inclusive_and_keep_the_existing_average(self):
        calls = self._sample()
        open_report = build_performance("sirket-a", calls, REPS, None)
        self.assertEqual(open_report["companyAverage"], (60 + 100 + 80 + 0 + 40 + 100) / 6)
        window = build_performance("sirket-a", calls, REPS, None, "2026-11-01", "2026-11-15")
        self.assertEqual(window["companyAverage"], 80)
        self.assertEqual(window["companyEligibleCallCount"], 3)
        self.assertEqual([point["callId"] for point in window["calls"]], ["C-001", "C-002", "C-003"])
        self.assertEqual(
            [(row["questionId"], row["version"]) for row in window["criteria"]],
            [("S-001", 1), ("S-001", 2), ("S-002", 1), ("S-002", 2)],
        )
        self.assertEqual(window["companyCsatAverage"], 3.5)
        self.assertEqual(window["companyCsatVoteCount"], 2)
        self.assertEqual(window["calibrationCallCount"], 2)
        self.assertEqual(window["changedItemCount"], 1)
        self.assertEqual(window["measuredCallCount"], 3)
        self.assertAlmostEqual(window["averageActiveSeconds"], (100 + 300 + 1200) / 3)
        self.assertEqual(window["nfr10ExceededCount"], 1)
        self.assertEqual(window["recordingMeasuredCallCount"], 3)
        self.assertAlmostEqual(window["averageRecordingDurationSeconds"], (180 + 240 + 360) / 3)
        selected = build_performance("sirket-a", calls, REPS, "T-01", "2026-11-01", "2026-11-15")
        self.assertEqual(selected["companyAverage"], 80)
        self.assertEqual([point["callId"] for point in selected["calls"]], ["C-001", "C-002"])
        self.assertEqual(
            [row["questionId"] for row in selected["criteria"] if row["version"] == 1],
            ["S-001", "S-002"],
        )

    def test_empty_window_returns_null_averages(self):
        report = build_performance(
            "sirket-a",
            self._sample(),
            REPS,
            None,
            "2026-12-01",
            "2026-12-31",
        )
        self.assertIsNone(report["companyAverage"])
        self.assertEqual(report["companyEligibleCallCount"], 0)
        self.assertIsNone(report["companyCsatAverage"])
        self.assertEqual(report["companyCsatVoteCount"], 0)
        self.assertEqual(report["criteria"], [])
        self.assertEqual(report["calls"], [])
        self.assertEqual(report["calibrationCallCount"], 0)
        self.assertIsNone(report["decisionAgreementRate"])
        self.assertIsNone(report["averageScoreDeviation"])
        self.assertEqual(report["measuredCallCount"], 0)
        self.assertIsNone(report["averageActiveSeconds"])
        self.assertIsNone(report["representatives"][0]["average"])
        self.assertIsNone(report["representatives"][0]["csatAverage"])
        inverted = build_performance(
            "sirket-a",
            self._sample(),
            REPS,
            None,
            "2026-11-15",
            "2026-11-01",
        )
        self.assertIsNone(inverted["companyAverage"])
        self.assertIsNone(inverted["companyCsatAverage"])
        self.assertIsNone(inverted["averageActiveSeconds"])

    def test_a_real_zero_score_inside_the_window_stays_zero(self):
        only = call("C-010", "T-01", "2026-11-02", 0, [item("S-001", 1, "No")])
        report = build_performance("sirket-a", [only], REPS, None, "2026-11-02", "2026-11-02")
        self.assertEqual(report["companyAverage"], 0)
        self.assertEqual(report["criteria"][0]["success"], 0)

    def test_invalid_date_is_rejected(self):
        with self.assertRaises(InvalidPerformanceDate):
            build_performance("sirket-a", [], REPS, None, "2026-02-31", None)
        with self.assertRaises(InvalidPerformanceDate):
            build_performance("sirket-a", [], REPS, None, None, "19.11.2026")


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


class CallDocumentSummaryTests(unittest.TestCase):
    def test_final_score_on_the_call_document_stays_eligible_without_items(self):
        from repositories.performance import _evaluation_from_call

        evaluation = _evaluation_from_call(
            {"evaluationStatus": "Final", "currentScore": 80},
            1,
        )
        report = build_performance(
            "sirket-a",
            [
                {
                    "companyId": "sirket-a",
                    "callId": "C-001",
                    "representativeId": "T-01",
                    "callDate": "2026-11-01",
                    "processingStatus": "Completed",
                    "roleRevision": 1,
                    "evaluation": evaluation,
                }
            ],
            REPS,
            None,
        )
        self.assertEqual(report["companyAverage"], 80)
        self.assertEqual(report["criteria"], [])
        self.assertIsNone(_evaluation_from_call({}, 1))
        self.assertIsNone(
            _evaluation_from_call({"evaluationStatus": "Final", "currentScore": True}, 1)[
                "currentScore"
            ]
        )
