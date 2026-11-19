import unittest

from pydantic import ValidationError

from repositories.calls import summary_payload
from schemas.calls import CallSummaryResponse
from schemas.evaluation import ModelEvaluation
from services.audio_files import MAX_AUDIO_BYTES, MSG_DURATION, MSG_FORMAT, MSG_SIZE
from services.bulk_upload import metadata_rejection, partition_upload_metadata
from services.call_signals import call_signal_view
from services.coaching import (
    NO_FINALS,
    NO_SIGNAL,
    build_coaching_prompt,
    cached_coaching_summary,
    plan_coaching,
)
from services.scoring import KnockoutItem, current_score, knockout_failed
from workers.evaluation import assess_model_output, normalize_questions


def _model(sentiment=None, escalation=False):
    from schemas.evaluation import EvidenceQuote, QuestionResult, SpeakerRoleAssignment

    return ModelEvaluation(
        speakerRoles=[
            SpeakerRoleAssignment(speakerLabel="SPEAKER_00", role="Representative"),
            SpeakerRoleAssignment(speakerLabel="SPEAKER_01", role="Customer"),
        ],
        items=[
            QuestionResult(
                questionId="S-001",
                aiAnswer="Yes",
                explanation="Temsilci karşıladı.",
                evidence=[EvidenceQuote(segmentId="SEG-001", quote="Merhaba")],
                uncertaintyFlag=False,
                reviewReason="",
            ),
            QuestionResult(
                questionId="S-002",
                aiAnswer="No",
                explanation="Kimlik sorulmadı.",
                evidence=[EvidenceQuote(segmentId="SEG-001", quote="Merhaba")],
                uncertaintyFlag=False,
                reviewReason="",
            ),
        ],
        sentiment=sentiment,
        escalationRisk=escalation,
    )


SEGMENTS = [
    {"segmentId": "SEG-001", "speakerLabel": "SPEAKER_00", "text": "Merhaba", "order": 1},
    {"segmentId": "SEG-002", "speakerLabel": "SPEAKER_01", "text": "Fatura", "order": 2},
]


class KnockoutTests(unittest.TestCase):
    def test_knockout_no_flags_the_call_without_changing_the_score(self):
        scored = [
            KnockoutItem(False, "Yes", None),
            KnockoutItem(True, "No", None),
        ]
        from services.scoring import ScoredItem

        plain = [ScoredItem(item.ai_answer, item.reviewer_decision, False) for item in scored]
        self.assertTrue(knockout_failed(scored))
        self.assertEqual(current_score(plain), 50)

    def test_reviewer_yes_clears_a_knockout_failure(self):
        self.assertFalse(knockout_failed([KnockoutItem(True, "No", "Yes")]))

    def test_missing_knockout_field_is_not_a_failure(self):
        self.assertFalse(knockout_failed([KnockoutItem(False, "No", None)]))

    def test_assessment_keeps_score_and_marks_knockout(self):
        questions = [
            {"questionId": "S-001", "text": "Karşılama", "version": 1},
            {"questionId": "S-002", "text": "Kimlik", "version": 1, "knockout": True},
        ]
        prepared = assess_model_output(_model(), SEGMENTS, questions).evaluation
        self.assertEqual(prepared.current_score, 50)
        self.assertTrue(prepared.knockout_failed)
        kept = normalize_questions(questions)
        self.assertTrue(kept[1]["knockout"])
        self.assertNotIn("knockout", kept[0])
        self.assertIsNone(prepared.sentiment)
        self.assertFalse(prepared.escalation_risk)


class SentimentTests(unittest.TestCase):
    def test_missing_sentiment_fields_do_not_fail_validation(self):
        payload = ModelEvaluation.model_validate(
            {
                "speakerRoles": [
                    {"speakerLabel": "SPEAKER_00", "role": "Representative"},
                    {"speakerLabel": "SPEAKER_01", "role": "Customer"},
                ],
                "items": [
                    {
                        "questionId": "S-001",
                        "aiAnswer": "Unresolved",
                        "explanation": "Dayanak yok.",
                        "evidence": [],
                        "uncertaintyFlag": True,
                        "reviewReason": "Eksik.",
                    }
                ],
            }
        )
        self.assertIsNone(payload.sentiment)
        self.assertFalse(payload.escalationRisk)

    def test_unknown_sentiment_becomes_empty_instead_of_failing(self):
        payload = ModelEvaluation.model_validate(
            {
                "speakerRoles": [],
                "items": [],
                "sentiment": "happy",
                "escalationRisk": "yes",
            }
        )
        self.assertIsNone(payload.sentiment)
        self.assertFalse(payload.escalationRisk)

    def test_known_sentiment_and_risk_are_kept(self):
        prepared = assess_model_output(
            _model("angry", True),
            SEGMENTS,
            [
                {"questionId": "S-001", "text": "Karşılama", "version": 1},
                {"questionId": "S-002", "text": "Kimlik", "version": 1},
            ],
        ).evaluation
        self.assertEqual(prepared.sentiment, "angry")
        self.assertTrue(prepared.escalation_risk)
        self.assertFalse(prepared.knockout_failed)

    def test_old_call_document_defaults(self):
        view = call_signal_view({})
        self.assertFalse(view["knockoutFailed"])
        self.assertIsNone(view["sentiment"])
        self.assertFalse(view["escalationRisk"])
        self.assertIsNone(call_signal_view({"sentiment": "happy"})["sentiment"])


class CoachingCacheTests(unittest.TestCase):
    def test_unchanged_source_ids_skip_a_new_prompt(self):
        calls = [
            {
                "callId": "C-002",
                "callDate": "2026-02-01",
                "processingStatus": "Completed",
                "evaluationStatus": "Final",
                "csatLastComment": "iptal edeceğim",
            }
        ]
        stored = "Selamlamayı kısalt.\nKimliği başta sor.\nKapanışı netleştir."
        plan = plan_coaching(stored, ["C-002"], calls, [{"callId": "C-002", "title": "Kimlik", "answer": "No"}])
        self.assertTrue(plan.cached)
        self.assertIsNone(plan.prompt)
        self.assertEqual(plan.source_ids, ("C-002",))

    def test_changed_source_set_builds_a_prompt_without_transcript(self):
        calls = [
            {
                "callId": "C-003",
                "callDate": "2026-03-01",
                "processingStatus": "Completed",
                "evaluationStatus": "Final",
                "csatLastComment": "çok bekledim",
            }
        ]
        rows = [
            {"callId": "C-003", "title": "Kimlik doğrulama", "answer": "No"},
            {"callId": "C-003", "title": "Veda", "answer": "Yes"},
            {"callId": "C-009", "title": "Eski çağrı", "answer": "No"},
        ]
        plan = plan_coaching("eski özet", ["C-002"], calls, rows)
        self.assertFalse(plan.cached)
        self.assertIsNotNone(plan.prompt)
        self.assertIn("Kimlik doğrulama", plan.prompt)
        self.assertNotIn("Eski çağrı", plan.prompt)
        self.assertNotIn("segment", plan.prompt.casefold())
        self.assertIsNone(cached_coaching_summary("eski özet", ["C-002"], ["C-003"]))

    def test_no_final_calls_stay_local(self):
        plan = plan_coaching(None, None, [{"callId": "C-001", "processingStatus": "Pending"}], [])
        self.assertEqual(plan.actions, (NO_FINALS,))
        self.assertIsNone(plan.prompt)

    def test_final_calls_without_a_signal_do_not_need_a_prompt(self):
        calls = [
            {
                "callId": "C-004",
                "callDate": "2026-01-01",
                "processingStatus": "Completed",
                "evaluationStatus": "Final",
            }
        ]
        plan = plan_coaching(None, None, calls, [{"callId": "C-004", "title": "Veda", "answer": "Yes"}])
        self.assertEqual(plan.actions, (NO_SIGNAL,))
        self.assertIsNone(plan.prompt)
        prompt = build_coaching_prompt([("Kimlik", 2)], [])
        self.assertNotIn("transkript metni", prompt.casefold())


class BulkUploadTests(unittest.TestCase):
    def test_metadata_rejects_format_size_and_duration_in_order(self):
        queued, rejected = partition_upload_metadata(
            [
                {"filename": "a.mp3", "sizeBytes": 100, "durationSeconds": 30},
                {"filename": "b.aac", "sizeBytes": 100, "durationSeconds": 30},
                {"filename": "c.wav", "sizeBytes": MAX_AUDIO_BYTES + 1, "durationSeconds": 10},
                {"filename": "d.mp3", "sizeBytes": 100, "durationSeconds": 601},
            ]
        )
        self.assertEqual([item["filename"] for item in queued], ["a.mp3"])
        self.assertEqual(
            [item["detail"] for item in rejected],
            [MSG_FORMAT, MSG_SIZE, MSG_DURATION],
        )

    def test_summary_payload_keeps_badge_fields(self):
        payload = summary_payload(
            "C-008",
            {
                "processingStatus": "Completed",
                "processingStage": "evaluation",
                "evaluationStatus": "Final",
                "currentScore": 50,
                "isManuallyOverridden": True,
                "knockoutFailed": True,
                "sentiment": "angry",
                "escalationRisk": True,
            },
        )
        parsed = CallSummaryResponse.model_validate(payload)
        self.assertEqual(parsed.manualOverrideCount, 1)
        self.assertTrue(parsed.knockoutFailed)
        self.assertEqual(parsed.sentiment, "angry")
        self.assertTrue(parsed.escalationRisk)
        quiet = CallSummaryResponse.model_validate(
            summary_payload("C-009", {"processingStatus": "Completed"})
        )
        self.assertIsNone(quiet.manualOverrideCount)
        self.assertFalse(quiet.knockoutFailed)
        self.assertIsNone(quiet.sentiment)
        self.assertFalse(quiet.escalationRisk)
        cleared = CallSummaryResponse.model_validate(
            summary_payload(
                "C-010",
                {"processingStatus": "Completed", "isManuallyOverridden": False},
            )
        )
        self.assertEqual(cleared.manualOverrideCount, 0)

    def test_exact_size_limit_is_accepted(self):
        self.assertIsNone(metadata_rejection("tam.wav", MAX_AUDIO_BYTES, 600))

    def test_invalid_sentiment_schema_still_constructs(self):
        try:
            ModelEvaluation.model_validate({"speakerRoles": [], "items": [], "sentiment": "angry"})
        except ValidationError:
            self.fail("geçerli duygu reddedildi")


if __name__ == "__main__":
    unittest.main()
