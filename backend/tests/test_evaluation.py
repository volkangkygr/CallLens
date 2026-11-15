import unittest

from schemas.evaluation import EvidenceQuote, ModelEvaluation, QuestionResult, SpeakerRoleAssignment
from services.scoring import ScoredItem, current_score, evaluation_status, original_score
from workers.evaluation import (
    EvaluationRejected,
    assess_model_output,
    normalize_questions,
    normalize_segments,
)


SEGMENTS = [
    {
        "segmentId": "SEG-001",
        "speakerLabel": "SPEAKER_00",
        "text": "Merhaba, size nasıl yardımcı olabilirim?",
        "order": 1,
    },
    {
        "segmentId": "SEG-002",
        "speakerLabel": "SPEAKER_01",
        "text": "Faturamı kontrol eder misiniz?",
        "order": 2,
    },
]

QUESTIONS = [
    {"questionId": "S-001", "text": "Temsilci karşıladı mı?", "version": 1},
    {"questionId": "S-002", "text": "Temsilci kimliği doğruladı mı?", "version": 1},
    {"questionId": "S-003", "text": "Temsilci çözümü açıkladı mı?", "version": 2},
    {"questionId": "S-004", "text": "Temsilci veda etti mi?", "version": 1},
    {"questionId": "S-005", "text": "Temsilci kaydı özetledi mi?", "version": 1},
]


def item(question_id: str, answer: str, flagged: bool = False, reason: str = "") -> QuestionResult:
    evidence = []
    if answer in {"Yes", "No"}:
        evidence.append(EvidenceQuote(segmentId="SEG-001", quote="size nasıl yardımcı olabilirim"))
    if answer == "Unresolved" and not reason:
        reason = "Dökümde karşılık yok."
        flagged = True
    if flagged and not reason:
        reason = "İnceleme gerekli."
    return QuestionResult(
        questionId=question_id,
        aiAnswer=answer,
        explanation="Temsilcinin ifadesine göre değerlendirildi.",
        evidence=evidence,
        uncertaintyFlag=flagged,
        reviewReason=reason,
    )


def model(answers: list[tuple[str, str]], roles=None, flagged: set[str] | None = None) -> ModelEvaluation:
    flagged = flagged or set()
    assignments = roles or [
        SpeakerRoleAssignment(speakerLabel="SPEAKER_00", role="Representative"),
        SpeakerRoleAssignment(speakerLabel="SPEAKER_01", role="Customer"),
    ]
    return ModelEvaluation(
        speakerRoles=assignments,
        items=[item(question_id, answer, question_id in flagged) for question_id, answer in answers],
    )


class ScoringTests(unittest.TestCase):
    def test_four_yes_and_one_no_score_eighty(self):
        items = [
            ScoredItem("Yes", None, False),
            ScoredItem("Yes", None, False),
            ScoredItem("Yes", None, False),
            ScoredItem("Yes", None, False),
            ScoredItem("No", None, False),
        ]
        self.assertEqual(original_score(items), 80)
        self.assertEqual(current_score(items), 80)
        self.assertEqual(evaluation_status(items), "Final")

    def test_unresolved_answer_stays_out_of_the_denominator(self):
        items = [
            ScoredItem("Yes", None, False),
            ScoredItem("Yes", None, False),
            ScoredItem("Yes", None, False),
            ScoredItem("No", None, False),
            ScoredItem("Unresolved", None, True),
        ]
        self.assertEqual(original_score(items), 75)
        self.assertEqual(current_score(items), 75)
        self.assertEqual(evaluation_status(items), "Provisional")

    def test_flagged_definite_answer_stays_provisional(self):
        items = [
            ScoredItem("Yes", None, True),
            ScoredItem("No", None, False),
        ]
        self.assertEqual(current_score(items), 50)
        self.assertEqual(evaluation_status(items), "Provisional")

    def test_reviewer_decision_changes_only_the_current_score(self):
        items = [ScoredItem("No", "Yes", False)]
        self.assertEqual(original_score(items), 0)
        self.assertEqual(current_score(items), 100)
        self.assertEqual(evaluation_status(items), "Final")

    def test_no_answered_question_has_no_score(self):
        items = [ScoredItem("Unresolved", None, True)]
        self.assertIsNone(original_score(items))
        self.assertIsNone(current_score(items))
        self.assertNotEqual(original_score(items), 0)


class ModelOutputTests(unittest.TestCase):
    def test_complete_yes_no_set_is_final(self):
        answers = [(f"S-00{index}", "Yes") for index in range(1, 5)]
        answers.append(("S-005", "No"))
        assessment = assess_model_output(model(answers), SEGMENTS, QUESTIONS)
        self.assertEqual(assessment.kind, "ready")
        prepared = assessment.evaluation
        self.assertEqual(prepared.status, "Final")
        self.assertEqual(prepared.original_score, 80)
        self.assertEqual(prepared.current_score, 80)
        self.assertEqual(
            prepared.speaker_roles,
            {"SPEAKER_00": "Representative", "SPEAKER_01": "Customer"},
        )
        self.assertEqual(prepared.items[0].question_version, 1)
        self.assertEqual(prepared.items[2].question_version, 2)

    def test_unresolved_item_is_provisional_without_a_zero_score(self):
        answers = [
            ("S-001", "Yes"),
            ("S-002", "Yes"),
            ("S-003", "Yes"),
            ("S-004", "No"),
            ("S-005", "Unresolved"),
        ]
        assessment = assess_model_output(model(answers), SEGMENTS, QUESTIONS)
        prepared = assessment.evaluation
        self.assertEqual(prepared.status, "Provisional")
        self.assertEqual(prepared.original_score, 75)
        unresolved = prepared.items[4]
        self.assertTrue(unresolved.uncertainty_flag)
        self.assertEqual(unresolved.review_reason, "Dökümde karşılık yok.")

    def test_flagged_yes_keeps_the_evaluation_provisional(self):
        answers = [(f"S-00{index}", "Yes") for index in range(1, 6)]
        assessment = assess_model_output(
            model(answers, flagged={"S-002"}),
            SEGMENTS,
            QUESTIONS,
        )
        self.assertEqual(assessment.evaluation.status, "Provisional")
        self.assertEqual(assessment.evaluation.current_score, 100)

    def test_missing_question_is_rejected(self):
        answers = [(f"S-00{index}", "Yes") for index in range(1, 5)]
        with self.assertRaises(EvaluationRejected) as caught:
            assess_model_output(model(answers), SEGMENTS, QUESTIONS)
        self.assertEqual(caught.exception.category, "evaluation_failed")

    def test_duplicate_question_is_rejected(self):
        payload = model([("S-001", "Yes"), ("S-001", "No")])
        with self.assertRaises(EvaluationRejected) as caught:
            assess_model_output(payload, SEGMENTS, [QUESTIONS[0]])
        self.assertEqual(caught.exception.category, "evaluation_failed")

    def test_quote_outside_the_transcript_is_rejected(self):
        payload = model([("S-001", "Yes")])
        payload.items[0].evidence[0].quote = "bu cümle dökümde yok"
        questions = [QUESTIONS[0]]
        with self.assertRaises(EvaluationRejected) as caught:
            assess_model_output(payload, SEGMENTS, questions)
        self.assertEqual(caught.exception.category, "evaluation_failed")

    def test_single_role_goes_to_role_review(self):
        payload = model(
            [("S-001", "Yes")],
            roles=[
                SpeakerRoleAssignment(speakerLabel="SPEAKER_00", role="Representative"),
                SpeakerRoleAssignment(speakerLabel="SPEAKER_01", role="Unresolved"),
            ],
        )
        assessment = assess_model_output(payload, SEGMENTS, [QUESTIONS[0]])
        self.assertEqual(assessment.kind, "role_review")
        self.assertIsNone(assessment.evaluation)

    def test_transcript_without_two_speakers_is_not_evaluated(self):
        one_speaker = [dict(SEGMENTS[0]), dict(SEGMENTS[1], speakerLabel="SPEAKER_00")]
        self.assertIsNone(normalize_segments(one_speaker))
        self.assertIsNone(normalize_segments([]))
        self.assertEqual(normalize_questions([]), [])
        self.assertIsNone(normalize_questions([{"questionId": "S-001", "text": " ", "version": 1}]))

    def test_two_identical_roles_go_to_role_review(self):
        payload = model(
            [("S-001", "Yes")],
            roles=[
                SpeakerRoleAssignment(speakerLabel="SPEAKER_00", role="Representative"),
                SpeakerRoleAssignment(speakerLabel="SPEAKER_01", role="Representative"),
            ],
        )
        assessment = assess_model_output(payload, SEGMENTS, [QUESTIONS[0]])
        self.assertEqual(assessment.kind, "role_review")
        self.assertIsNone(assessment.evaluation)


if __name__ == "__main__":
    unittest.main()
