import json
import unittest
from unittest.mock import patch

from repositories.tasks import TaskWork
from schemas.evaluation import (
    EvidenceQuote,
    ModelEvaluation,
    QuestionResult,
    SpeakerRoleAssignment,
    TranscriptCorrection,
)
from services.scoring import ScoredItem, current_score, evaluation_status, original_score
from pydantic import ValidationError

from core.config import GEMINI_MODEL_FALLBACKS, GEMINI_THINKING_LEVEL, Settings
from services.evaluation import process_evaluation
from workers.evaluation import (
    EvaluationRejected,
    EvaluationResult,
    GeminiJsonResult,
    assess_model_output,
    build_prompt,
    describe_failure,
    normalize_questions,
    normalize_segments,
    request_model_evaluation,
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


def _mock_gemini_settings(
    settings,
    *,
    timeout: int = 90,
    groq_api_key: str = "",
) -> None:
    settings.gemini_timeout_seconds = timeout
    settings.evaluation_gemini_timeout_seconds = 30
    settings.gemini_api_key = ""
    settings.evaluation_gemini_budget_seconds = 150
    settings.groq_api_key = groq_api_key
    settings.groq_chat_model = "openai/gpt-oss-120b"
    settings.groq_chat_fallback_model = "qwen/qwen3.8-27b"


def _switch_models(
    failures: list[BaseException],
    seen: list[dict] | None = None,
    *,
    groq_api_key: str = "",
):
    questions = [QUESTIONS[0]]
    payload = model([("S-001", "Yes")])
    calls = seen if seen is not None else []

    def generate_content(**kwargs):
        calls.append(kwargs)
        if len(calls) <= len(failures):
            raise failures[len(calls) - 1]

        class Response:
            parsed = payload
            text = None

        return Response()

    with (
        patch("google.genai.Client") as client,
        patch("workers.evaluation.settings") as settings,
    ):
        _mock_gemini_settings(settings, timeout=90, groq_api_key=groq_api_key)
        client.return_value.models.generate_content.side_effect = generate_content
        result = request_model_evaluation(
            SEGMENTS,
            questions,
            "secret-key",
            "gemini-3.5-flash",
        )
    return result, calls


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
    def test_prompt_asks_for_one_short_explanation(self):
        prompt = build_prompt(SEGMENTS, QUESTIONS)
        self.assertIn("tek Türkçe cümle", prompt)
        self.assertIn("en fazla 15 kelime", prompt)
        self.assertIn("alıntıyı tekrar etmesin", prompt)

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

    def test_customer_segment_and_inexact_quote_are_kept(self):
        payload = model([("S-001", "Yes")])
        payload.items[0].evidence[0].segmentId = "SEG-002"
        payload.items[0].evidence[0].quote = "Faturami kontrol eder misiniz"
        assessment = assess_model_output(payload, SEGMENTS, [QUESTIONS[0]])
        self.assertEqual(assessment.kind, "ready")
        self.assertEqual(
            assessment.evaluation.items[0].evidence[0],
            ("SEG-002", "Faturamı kontrol eder misiniz?"),
        )
        long_text = "Müşteri " + ("hakaret " * 80)
        long_segments = [
            dict(SEGMENTS[0]),
            dict(SEGMENTS[1], text=long_text),
        ]
        payload.items[0].evidence[0].quote = "bu alıntı segmentte yok"
        assessment = assess_model_output(payload, long_segments, [QUESTIONS[0]])
        self.assertEqual(
            assessment.evaluation.items[0].evidence[0][1],
            long_text[:240],
        )

    def test_unknown_segment_id_becomes_unresolved(self):
        payload = model([("S-001", "Yes")])
        payload.items[0].evidence[0].segmentId = "SEG-404"
        assessment = assess_model_output(payload, SEGMENTS, [QUESTIONS[0]])
        self.assertEqual(assessment.kind, "ready")
        item = assessment.evaluation.items[0]
        self.assertEqual(item.ai_answer, "Unresolved")
        self.assertEqual(item.uncertainty_code, "evidence_invalid")
        self.assertTrue(item.uncertainty_flag)

    def test_yes_without_evidence_becomes_unresolved(self):
        payload = model([("S-001", "Yes")])
        payload.items[0].evidence = []
        assessment = assess_model_output(payload, SEGMENTS, [QUESTIONS[0]])
        item = assessment.evaluation.items[0]
        self.assertEqual(item.ai_answer, "Unresolved")
        self.assertEqual(item.uncertainty_code, "evidence_missing")
        self.assertEqual(assessment.evaluation.status, "Provisional")

    def test_all_evidence_invalid_completes_provisional_without_score(self):
        answers = [(f"S-00{index}", "Yes") for index in range(1, 6)]
        payload = model(answers)
        for item in payload.items:
            item.evidence[0].segmentId = "SEG-404"
        assessment = assess_model_output(payload, SEGMENTS, QUESTIONS)
        self.assertEqual(assessment.kind, "ready")
        prepared = assessment.evaluation
        self.assertEqual(prepared.status, "Provisional")
        self.assertIsNone(prepared.current_score)
        self.assertIsNone(prepared.original_score)

    def test_quote_with_collapsed_whitespace_uses_the_transcript_slice(self):
        payload = model([("S-001", "Yes")])
        payload.items[0].evidence[0].quote = "size   nasıl yardımcı olabilirim"
        assessment = assess_model_output(payload, SEGMENTS, [QUESTIONS[0]])
        self.assertEqual(assessment.kind, "ready")
        self.assertEqual(
            assessment.evaluation.items[0].evidence[0][1],
            "size nasıl yardımcı olabilirim",
        )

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

    def test_confirmed_role_map_completes_when_inference_is_unresolved(self):
        confirmed = {"SPEAKER_00": "Customer", "SPEAKER_01": "Representative"}
        answers = [(f"S-00{index}", "Yes") for index in range(1, 6)]
        payload = model(
            answers,
            roles=[
                SpeakerRoleAssignment(speakerLabel="SPEAKER_00", role="Unresolved"),
                SpeakerRoleAssignment(speakerLabel="SPEAKER_01", role="Unresolved"),
            ],
        )
        assessment = assess_model_output(payload, SEGMENTS, QUESTIONS, confirmed)
        self.assertEqual(assessment.kind, "ready")
        self.assertIsNotNone(assessment.evaluation)
        self.assertEqual(assessment.evaluation.speaker_roles, confirmed)
        prompt = build_prompt(SEGMENTS, QUESTIONS, confirmed)
        self.assertIn("Onaylı roller:", prompt)
        self.assertIn("SPEAKER_00|Customer", prompt)
        self.assertIn("SPEAKER_01|Representative", prompt)
        self.assertNotIn("ilgili etikete Unresolved yaz", prompt)

        from services.evaluation import process_evaluation

        work = TaskWork(
            task_id="task-c003",
            company_id="sirket-a",
            call_id="C-003",
            role_revision=2,
            audio_path="storage/audio/sirket-a/C-003.mp3",
            owner_id="worker",
            stage="evaluation",
        )
        with (
            patch("services.evaluation.load_call_inputs", return_value=(SEGMENTS, QUESTIONS, confirmed)),
            patch(
                "services.evaluation.request_model_evaluation",
                return_value=EvaluationResult(payload, "gemini-3.5-flash"),
            ) as request,
            patch("services.evaluation.save_completed_evaluation", return_value=True) as save,
            patch("services.evaluation.complete_role_review") as role_review,
            patch("services.evaluation.settings") as settings,
        ):
            settings.gemini_api_key = "test-key"
            settings.gemini_model = "gemini-3.5-flash"
            process_evaluation(work)
        request.assert_called_once_with(
            SEGMENTS,
            QUESTIONS,
            "test-key",
            "gemini-3.5-flash",
            confirmed,
            call_id="C-003",
        )
        role_review.assert_not_called()
        save.assert_called_once()
        prepared = save.call_args.args[1]
        self.assertEqual(prepared.speaker_roles, confirmed)
        self.assertEqual(prepared.status, "Final")

    def test_repeated_hallucination_segments_are_shortened_for_the_model(self):
        repeated = []
        for index in range(1, 7):
            repeated.append(
                {
                    "segmentId": f"SEG-{index:03d}",
                    "speakerLabel": "SPEAKER_00" if index % 2 else "SPEAKER_01",
                    "text": "Altyazı M.K.",
                    "order": index,
                }
            )
        prompt = build_prompt(repeated, QUESTIONS)
        self.assertEqual(prompt.count("Altyazı M.K."), 2)
        self.assertIn("SEG-001|SPEAKER_00|Altyazı M.K.", prompt)
        self.assertIn("SEG-002|SPEAKER_01|Altyazı M.K.", prompt)
        self.assertNotIn("SEG-003|", prompt)
        self.assertNotIn("SEG-006|", prompt)

    def test_internal_repetition_is_shortened_without_changing_the_stored_text(self):
        original = "Merhaba. Merhaba. Merhaba."
        segments = [dict(SEGMENTS[0], text=original), SEGMENTS[1]]
        prompt = build_prompt(segments, QUESTIONS)
        self.assertIn("SEG-001|SPEAKER_00|Merhaba.", prompt)
        self.assertNotIn("Merhaba. Merhaba.", prompt)
        self.assertIn("Faturamı kontrol eder misiniz?", prompt)
        self.assertEqual(segments[0]["text"], original)

    def test_two_short_repeats_stay_in_the_prompt(self):
        segments = [
            {"segmentId": "SEG-001", "speakerLabel": "SPEAKER_00", "text": "tamam", "order": 1},
            {"segmentId": "SEG-002", "speakerLabel": "SPEAKER_01", "text": "tamam", "order": 2},
        ]
        prompt = build_prompt(segments, QUESTIONS)
        self.assertIn("SEG-001|SPEAKER_00|tamam", prompt)
        self.assertIn("SEG-002|SPEAKER_01|tamam", prompt)

    def test_six_questions_keep_each_explanation_compact(self):
        questions = QUESTIONS + [
            {"questionId": "S-006", "text": "Temsilci bekletmeden devam etti mi?", "version": 1}
        ]
        prompt = build_prompt(SEGMENTS, questions)
        self.assertIn("tek Türkçe cümle", prompt)
        self.assertIn("en fazla 8 kelime", prompt)
        self.assertIn("alıntıyı tekrar etmesin", prompt)
        self.assertNotIn("en fazla 15 kelime", prompt)

    def test_failure_detail_reports_status_timeout_or_schema_without_secrets(self):
        class ApiFailure(Exception):
            def __init__(self) -> None:
                self.code = 503
                self.status = "UNAVAILABLE"
                super().__init__("AIzaSySECRETKEY1234567890 " + ("Merhaba " * 40))

        error_type, detail = describe_failure(ApiFailure())
        self.assertEqual(error_type, "ApiFailure")
        self.assertEqual(detail, "HTTP_503_UNAVAILABLE")
        self.assertNotIn("AIza", detail)
        self.assertNotIn("Merhaba", detail)
        self.assertNotIn(" ", detail)

        timeout_type, timeout_detail = describe_failure(TimeoutError("read timed out"))
        self.assertEqual(timeout_type, "TimeoutError")
        self.assertEqual(timeout_detail, "timeout")

        try:
            ModelEvaluation.model_validate(
                {
                    "speakerRoles": "gizli transkript AIzaSySECRETKEY1234567890",
                    "items": [],
                }
            )
        except ValidationError as error:
            schema_type, schema_detail = describe_failure(error)
        else:
            self.fail("expected a validation error")
        self.assertEqual(schema_type, "ValidationError")
        self.assertTrue(schema_detail.startswith("schema_"))
        self.assertNotIn("gizli", schema_detail)
        self.assertNotIn("AIza", schema_detail)
        self.assertNotIn(" ", schema_detail)

    def test_gemini_client_uses_configured_timeout_and_short_retries(self):
        self.assertEqual(Settings.model_fields["gemini_model"].default, "gemini-3.5-flash-lite")
        self.assertEqual(Settings.model_fields["gemini_timeout_seconds"].default, 120)
        self.assertEqual(Settings.model_fields["evaluation_gemini_timeout_seconds"].default, 30)
        questions = QUESTIONS + [
            {"questionId": "S-006", "text": "Temsilci bekletmeden devam etti mi?", "version": 1}
        ]
        payload = model([("S-001", "Yes")])
        seen: list[dict] = []

        def generate_content(**kwargs):
            seen.append(kwargs)
            if len(seen) == 1:
                raise TimeoutError("timed out")

            class Response:
                parsed = payload
                text = None

            return Response()

        with (
            patch("google.genai.Client") as client,
            patch("workers.evaluation.settings") as settings,
        ):
            _mock_gemini_settings(settings, timeout=120)
            client.return_value.models.generate_content.side_effect = generate_content
            result = request_model_evaluation(
                SEGMENTS,
                questions,
                "secret-key",
                "gemini-3.5-flash",
            )
        self.assertEqual(result.output.items[0].questionId, "S-001")
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0]["model"], "gemini-3.5-flash")
        self.assertEqual(seen[1]["model"], GEMINI_MODEL_FALLBACKS[0])
        http_options = client.call_args.kwargs["http_options"]
        self.assertEqual(http_options.timeout, 30_000)
        self.assertEqual(http_options.retry_options.attempts, 1)
        self.assertEqual(http_options.retry_options.initial_delay, 0.5)
        self.assertEqual(http_options.retry_options.max_delay, 2.0)
        self.assertIn(408, http_options.retry_options.http_status_codes)
        self.assertIn(504, http_options.retry_options.http_status_codes)
        self.assertNotIn(400, http_options.retry_options.http_status_codes)
        self.assertNotIn(429, http_options.retry_options.http_status_codes)
        schema = client.return_value.models.generate_content.call_args.kwargs["config"].response_schema
        schema_text = str(schema.model_json_schema())
        self.assertIn("8 kelime", schema_text)
        self.assertNotIn("15 kelime", schema_text)
        thinking = client.return_value.models.generate_content.call_args.kwargs["config"].thinking_config
        self.assertEqual(GEMINI_THINKING_LEVEL, "LOW")
        self.assertEqual(thinking.thinking_level, "LOW")
        self.assertIsNone(thinking.thinking_budget)
        self.assertIsNone(thinking.include_thoughts)

    def test_gemini_log_line_records_model_attempt_and_outcome(self):
        questions = [QUESTIONS[0]]
        payload = model([("S-001", "Yes")])

        def generate_content(**kwargs):
            if kwargs["model"] == "gemini-3.5-flash":
                raise TimeoutError("timed out")

            class Response:
                parsed = payload
                text = None

            return Response()

        logged: list[dict] = []

        def capture(call_id: str, **fields):
            logged.append({"callId": call_id, **fields})

        with (
            patch("google.genai.Client") as client,
            patch("workers.evaluation.settings") as settings,
            patch("workers.evaluation.log_gemini_attempt", side_effect=capture),
        ):
            _mock_gemini_settings(settings, timeout=120)
            client.return_value.models.generate_content.side_effect = generate_content
            request_model_evaluation(
                SEGMENTS,
                questions,
                "secret-key",
                "gemini-3.5-flash",
                call_id="C-LOG",
            )
        self.assertEqual(len(logged), 2)
        self.assertEqual(logged[0]["callId"], "C-LOG")
        self.assertEqual(logged[0]["model"], "gemini-3.5-flash")
        self.assertEqual(logged[0]["attempt"], 1)
        self.assertEqual(logged[0]["outcome"], "timeout")
        self.assertEqual(logged[1]["attempt"], 2)
        self.assertEqual(logged[1]["model"], GEMINI_MODEL_FALLBACKS[0])
        self.assertEqual(logged[1]["outcome"], "ok")
        self.assertIn("duration_ms", logged[0])

    def test_timeout_exhausts_model_chain_then_fails(self):
        questions = [QUESTIONS[0]]
        seen: list[dict] = []

        def generate_content(**kwargs):
            seen.append(kwargs)
            raise TimeoutError("timed out")

        with (
            patch("google.genai.Client") as client,
            patch("workers.evaluation.settings") as settings,
        ):
            _mock_gemini_settings(settings, timeout=120)
            client.return_value.models.generate_content.side_effect = generate_content
            with self.assertRaises(EvaluationRejected) as caught:
                request_model_evaluation(
                    SEGMENTS,
                    questions,
                    "secret-key",
                    "gemini-3.5-flash",
                )
        expected_calls = 1 + len(GEMINI_MODEL_FALLBACKS)
        self.assertEqual(len(seen), expected_calls)
        self.assertEqual(caught.exception.error_detail, "timeout")

    def test_evaluation_failed_log_names_the_exception_without_the_transcript(self):
        work = TaskWork(
            task_id="task-c005",
            company_id="sirket-a",
            call_id="C-005",
            role_revision=1,
            audio_path="storage/audio/sirket-a/C-005.wav",
            owner_id="worker",
            stage="evaluation",
        )
        secret = "AIzaSySECRETKEY1234567890"
        with (
            patch(
                "services.evaluation.load_call_inputs",
                side_effect=TimeoutError(f"timed out {secret} Merhaba fatura"),
            ),
            patch("services.evaluation.fail_evaluation", return_value="failed"),
            patch("services.evaluation.log_stage") as stage_log,
            self.assertLogs("services.evaluation", level="ERROR") as logs,
        ):
            process_evaluation(work)
        end = stage_log.call_args_list[-1]
        self.assertEqual(end.kwargs["event"], "end")
        self.assertEqual(end.kwargs["error_category"], "evaluation_failed")
        self.assertEqual(end.kwargs["error_type"], "TimeoutError")
        self.assertEqual(end.kwargs["error_detail"], "timeout")
        self.assertIsNotNone(end.kwargs["duration_ms"])
        recorded = " ".join(logs.output)
        self.assertIn("errorCategory=evaluation_failed", recorded)
        self.assertIn("errorType=TimeoutError", recorded)
        self.assertIn("errorDetail=timeout", recorded)
        self.assertNotIn(secret, recorded)
        self.assertNotIn("Merhaba", recorded)
        self.assertNotIn(secret, str(end.kwargs))

    def test_resource_exhausted_falls_back_to_flash_once(self):
        class Exhausted(Exception):
            def __init__(self) -> None:
                self.code = 429
                self.status = "RESOURCE_EXHAUSTED"
                super().__init__("429 RESOURCE_EXHAUSTED")

        questions = [QUESTIONS[0]]
        payload = model([("S-001", "Yes")])
        seen: list[dict] = []

        def generate_content(**kwargs):
            seen.append(kwargs)
            if len(seen) == 1:
                raise Exhausted()

            class Response:
                parsed = payload
                text = None

            return Response()

        with (
            patch("google.genai.Client") as client,
            patch("workers.evaluation.settings") as settings,
        ):
            _mock_gemini_settings(settings, timeout=90)
            client.return_value.models.generate_content.side_effect = generate_content
            result = request_model_evaluation(
                SEGMENTS,
                questions,
                "secret-key",
                "gemini-3.5-flash",
            )
        self.assertEqual(result.output.items[0].questionId, "S-001")
        self.assertIn("gemini-3.6-flash", GEMINI_MODEL_FALLBACKS)
        self.assertEqual(len(GEMINI_MODEL_FALLBACKS), 3)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0]["model"], "gemini-3.5-flash")
        self.assertEqual(seen[1]["model"], "gemini-3.5-flash-lite")
        self.assertEqual(seen[0]["contents"], seen[1]["contents"])
        self.assertIs(seen[0]["config"].response_schema, seen[1]["config"].response_schema)
        http_options = client.call_args.kwargs["http_options"]
        self.assertEqual(http_options.timeout, 30_000)
        self.assertEqual(http_options.retry_options.attempts, 1)
        primary = seen[0]["config"].thinking_config
        fallback = seen[1]["config"].thinking_config
        self.assertEqual(primary.thinking_level, "LOW")
        self.assertIsNone(primary.thinking_budget)
        self.assertEqual(fallback.thinking_level, "LOW")
        self.assertIsNone(fallback.thinking_budget)

    def test_not_found_falls_back_to_flash_lite_once(self):
        class Missing(Exception):
            def __init__(self) -> None:
                self.code = 404
                self.status = "NOT_FOUND"
                super().__init__("404 NOT_FOUND")

        result, seen = _switch_models([Missing()])
        self.assertEqual(result.output.items[0].questionId, "S-001")
        self.assertEqual(
            [call["model"] for call in seen],
            ["gemini-3.5-flash", GEMINI_MODEL_FALLBACKS[0]],
        )
        self.assertEqual(seen[0]["contents"], seen[1]["contents"])
        self.assertIs(seen[0]["config"].response_schema, seen[1]["config"].response_schema)

    def test_retired_fallback_continues_to_the_next_model(self):
        class Exhausted(Exception):
            def __init__(self) -> None:
                self.code = 429
                self.status = "RESOURCE_EXHAUSTED"
                super().__init__("429 RESOURCE_EXHAUSTED")

        class Missing(Exception):
            def __init__(self) -> None:
                self.code = 404
                self.status = "NOT_FOUND"
                super().__init__("404 NOT_FOUND. gemini-2.5-flash")

        result, seen = _switch_models([Exhausted(), Missing()])
        self.assertEqual(result.output.items[0].questionId, "S-001")
        self.assertEqual(
            [call["model"] for call in seen],
            ["gemini-3.5-flash", GEMINI_MODEL_FALLBACKS[0], GEMINI_MODEL_FALLBACKS[1]],
        )
        for call in seen:
            thinking = call["config"].thinking_config
            self.assertEqual(thinking.thinking_level, "LOW")
            self.assertIsNone(thinking.thinking_budget)

    def test_exhausted_chain_reaches_last_fallback_model(self):
        class Exhausted(Exception):
            def __init__(self) -> None:
                self.code = 429
                self.status = "RESOURCE_EXHAUSTED"
                super().__init__("429 RESOURCE_EXHAUSTED")

        failures = [Exhausted() for _ in GEMINI_MODEL_FALLBACKS]
        result, seen = _switch_models(failures)
        self.assertEqual(result.output.items[0].questionId, "S-001")
        self.assertEqual(
            [call["model"] for call in seen],
            ["gemini-3.5-flash", *GEMINI_MODEL_FALLBACKS],
        )
        self.assertEqual(result.model, GEMINI_MODEL_FALLBACKS[-1])
        for call in seen:
            thinking = call["config"].thinking_config
            self.assertEqual(thinking.thinking_level, "LOW")
            self.assertIsNone(thinking.thinking_budget)
        self.assertEqual(seen[-1]["model"], GEMINI_MODEL_FALLBACKS[-1])

    def test_primary_name_is_skipped_in_the_fallback_chain(self):
        class Missing(Exception):
            def __init__(self) -> None:
                self.code = 404
                self.status = "NOT_FOUND"
                super().__init__("404 NOT_FOUND")

        questions = [QUESTIONS[0]]
        payload = model([("S-001", "Yes")])
        seen: list[dict] = []

        def generate_content(**kwargs):
            seen.append(kwargs)
            if len(seen) == 1:
                raise Missing()

            class Response:
                parsed = payload
                text = None

            return Response()

        with (
            patch("google.genai.Client") as client,
            patch("workers.evaluation.settings") as settings,
        ):
            _mock_gemini_settings(settings, timeout=90)
            client.return_value.models.generate_content.side_effect = generate_content
            result = request_model_evaluation(
                SEGMENTS,
                questions,
                "secret-key",
                "gemini-3.5-flash-lite",
            )
        self.assertEqual(result.output.items[0].questionId, "S-001")
        self.assertEqual(
            [call["model"] for call in seen],
            ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
        )

    def test_model_switch_stops_when_the_second_fallback_is_also_unavailable(self):
        class Missing(Exception):
            def __init__(self) -> None:
                self.code = 404
                self.status = "NOT_FOUND"
                super().__init__("404 NOT_FOUND")

        seen: list[dict] = []
        failures = [Missing() for _ in range(1 + len(GEMINI_MODEL_FALLBACKS))]
        with self.assertRaises(EvaluationRejected) as caught:
            _switch_models(failures, seen)
        self.assertEqual(
            [call["model"] for call in seen],
            ["gemini-3.5-flash", *GEMINI_MODEL_FALLBACKS],
        )
        self.assertEqual(len(seen), 1 + len(GEMINI_MODEL_FALLBACKS))
        self.assertEqual(caught.exception.category, "evaluation_failed")
        self.assertEqual(caught.exception.error_detail, "HTTP_404_NOT_FOUND")

    def test_other_client_errors_do_not_switch_models(self):
        class Invalid(Exception):
            def __init__(self) -> None:
                self.code = 400
                self.status = "INVALID_ARGUMENT"
                super().__init__("400 INVALID_ARGUMENT")

        seen: list[dict] = []
        with self.assertRaises(EvaluationRejected) as caught:
            _switch_models([Invalid()], seen)
        self.assertEqual([call["model"] for call in seen], ["gemini-3.5-flash"])
        self.assertEqual(caught.exception.error_detail, "HTTP_400_INVALID_ARGUMENT")

    def test_server_errors_fall_back_to_the_next_model(self):
        class Unavailable(Exception):
            def __init__(self, code: int, status: str) -> None:
                self.code = code
                self.status = status
                super().__init__(f"{code} {status}")

        for code, status in (
            (503, "UNAVAILABLE"),
            (504, "DEADLINE_EXCEEDED"),
            (500, "INTERNAL"),
        ):
            result, seen = _switch_models([Unavailable(code, status)])
            self.assertEqual(result.output.items[0].questionId, "S-001")
            self.assertEqual(
                [call["model"] for call in seen],
                ["gemini-3.5-flash", GEMINI_MODEL_FALLBACKS[0]],
            )

    def test_server_error_falls_back_for_schema_json(self):
        from pydantic import BaseModel

        from workers.evaluation import generate_json

        class Note(BaseModel):
            text: str

        class Unavailable(Exception):
            def __init__(self) -> None:
                self.code = 503
                self.status = "UNAVAILABLE"
                super().__init__("503 UNAVAILABLE")

        seen: list[dict] = []

        def generate_content(**kwargs):
            seen.append(kwargs)
            if len(seen) == 1:
                raise Unavailable()

            class Response:
                parsed = Note(text="kısa not")
                text = None

            return Response()

        with (
            patch("google.genai.Client") as client,
            patch("workers.evaluation.settings") as settings,
        ):
            _mock_gemini_settings(settings, timeout=90)
            client.return_value.models.generate_content.side_effect = generate_content
            parsed = generate_json("özet", Note, "secret-key", "gemini-3.5-flash")
        self.assertEqual(parsed.value.text, "kısa not")
        http_options = client.call_args.kwargs["http_options"]
        self.assertEqual(http_options.timeout, 90_000)
        self.assertEqual(http_options.retry_options.attempts, 3)
        self.assertEqual(
            [call["model"] for call in seen],
            ["gemini-3.5-flash", GEMINI_MODEL_FALLBACKS[0]],
        )

    def test_three_speakers_with_one_representative_are_ready(self):
        segments = [
            dict(SEGMENTS[0]),
            dict(SEGMENTS[1]),
            {
                "segmentId": "SEG-003",
                "order": 3,
                "speakerLabel": "SPEAKER_02",
                "startTime": 2.0,
                "endTime": 3.0,
                "text": "ben de buradayım",
            },
        ]
        self.assertIsNotNone(normalize_segments(segments))
        payload = model(
            [("S-001", "Yes")],
            roles=[
                SpeakerRoleAssignment(speakerLabel="SPEAKER_00", role="Representative"),
                SpeakerRoleAssignment(speakerLabel="SPEAKER_01", role="Customer"),
                SpeakerRoleAssignment(speakerLabel="SPEAKER_02", role="Customer"),
            ],
        )
        assessment = assess_model_output(payload, segments, [QUESTIONS[0]])
        self.assertEqual(assessment.kind, "ready")
        self.assertEqual(
            assessment.evaluation.speaker_roles,
            {
                "SPEAKER_00": "Representative",
                "SPEAKER_01": "Customer",
                "SPEAKER_02": "Customer",
            },
        )
        two_agents = model(
            [("S-001", "Yes")],
            roles=[
                SpeakerRoleAssignment(speakerLabel="SPEAKER_00", role="Representative"),
                SpeakerRoleAssignment(speakerLabel="SPEAKER_01", role="Representative"),
                SpeakerRoleAssignment(speakerLabel="SPEAKER_02", role="Customer"),
            ],
        )
        review = assess_model_output(two_agents, segments, [QUESTIONS[0]])
        self.assertEqual(review.kind, "role_review")
        no_agent = model(
            [("S-001", "Yes")],
            roles=[
                SpeakerRoleAssignment(speakerLabel="SPEAKER_00", role="Customer"),
                SpeakerRoleAssignment(speakerLabel="SPEAKER_01", role="Customer"),
                SpeakerRoleAssignment(speakerLabel="SPEAKER_02", role="Customer"),
            ],
        )
        self.assertEqual(assess_model_output(no_agent, segments, [QUESTIONS[0]]).kind, "role_review")
        prompt = build_prompt(segments, [QUESTIONS[0]])
        self.assertIn("Fazla konuşmacı Customer olur", prompt)

    def test_invalid_segment_id_does_not_retry_gemini(self):
        bad = model([(f"S-00{index}", "Yes") for index in range(1, 6)])
        bad.items[0].evidence[0].segmentId = "SEG-404"
        prompt = build_prompt(SEGMENTS, QUESTIONS, corrective=True)
        self.assertIn(
            "tam bir Representative ve en az bir Customer",
            prompt,
        )
        prompt_rules = build_prompt(SEGMENTS, QUESTIONS)
        self.assertIn("Transkript ASR çıktısıdır", prompt_rules)
        self.assertIn("Yes yanıtında en az bir gerçek segmentId zorunludur", prompt_rules)
        self.assertIn("Yokluk kaynaklı No", prompt_rules)
        self.assertIn("Yalnızca Representative etiketli segmentlerdeki davranışları puanla", prompt_rules)
        self.assertIn("temsilcinin kendi adını söylemesi kanıt sayılmaz", prompt_rules)
        self.assertIn("alıntıda geçmeyen bilgiyi yazma", prompt_rules)
        self.assertNotIn("transcriptCorrections", prompt_rules)
        work = TaskWork(
            task_id="task-c007",
            company_id="sirket-a",
            call_id="C-007",
            role_revision=1,
            audio_path="storage/audio/sirket-a/C-007.wav",
            owner_id="worker",
            stage="evaluation",
        )
        with (
            patch("services.evaluation.load_call_inputs", return_value=(SEGMENTS, QUESTIONS, None)),
            patch(
                "services.evaluation.request_model_evaluation",
                return_value=EvaluationResult(bad, "gemini-3.5-flash"),
            ) as request,
            patch("services.evaluation.save_completed_evaluation", return_value=True) as save,
            patch("services.evaluation.fail_evaluation") as fail,
            patch("services.evaluation.settings") as settings,
        ):
            settings.gemini_api_key = "test-key"
            settings.gemini_model = "gemini-3.5-flash"
            process_evaluation(work)
        request.assert_called_once()
        fail.assert_not_called()
        save.assert_called_once()

    def test_transcript_corrections_sanitized_on_assess(self):
        payload = model([("S-001", "Yes")])
        payload.transcriptCorrections = [
            TranscriptCorrection(
                segmentId="SEG-002",
                original="kontrol",
                corrected="kontrol et",
                reason="Bağlamda inceleme istendi.",
            ),
            TranscriptCorrection(
                segmentId="SEG-404",
                original="olmayan",
                corrected="metin",
                reason="",
            ),
        ]
        assessment = assess_model_output(payload, SEGMENTS, [QUESTIONS[0]])
        self.assertEqual(assessment.kind, "ready")
        corrections = assessment.evaluation.transcript_corrections
        self.assertEqual(len(corrections), 1)
        self.assertEqual(corrections[0].segment_id, "SEG-002")
        self.assertEqual(corrections[0].corrected, "kontrol et")

    def test_invalid_transcript_correction_span_dropped(self):
        payload = model([("S-001", "Yes")])
        payload.transcriptCorrections = [
            TranscriptCorrection(
                segmentId="SEG-002",
                original="olmayan kelime",
                corrected="düzeltme",
                reason="",
            )
        ]
        assessment = assess_model_output(payload, SEGMENTS, [QUESTIONS[0]])
        self.assertEqual(assessment.evaluation.transcript_corrections, ())

    def test_invalid_segment_id_on_single_question_still_completes(self):
        bad = model([(f"S-00{index}", "Yes") for index in range(1, 6)])
        for item in bad.items:
            item.evidence[0].segmentId = "SEG-404"
        work = TaskWork(
            task_id="task-c007b",
            company_id="sirket-a",
            call_id="C-007",
            role_revision=1,
            audio_path="storage/audio/sirket-a/C-007.wav",
            owner_id="worker",
            stage="evaluation",
        )
        with (
            patch("services.evaluation.load_call_inputs", return_value=(SEGMENTS, QUESTIONS, None)),
            patch(
                "services.evaluation.request_model_evaluation",
                return_value=EvaluationResult(bad, "gemini-3.5-flash"),
            ) as request,
            patch("services.evaluation.save_completed_evaluation", return_value=True) as save,
            patch("services.evaluation.fail_evaluation", return_value="failed") as fail,
            patch("services.evaluation.settings") as settings,
        ):
            settings.gemini_api_key = "test-key"
            settings.gemini_model = "gemini-3.5-flash"
            process_evaluation(work)
        request.assert_called_once()
        save.assert_called_once()
        fail.assert_not_called()

    def test_timeout_rejection_is_not_retried(self):
        work = TaskWork(
            task_id="task-c006",
            company_id="sirket-a",
            call_id="C-006",
            role_revision=1,
            audio_path="storage/audio/sirket-a/C-006.wav",
            owner_id="worker",
            stage="evaluation",
        )
        with (
            patch("services.evaluation.load_call_inputs", return_value=(SEGMENTS, QUESTIONS, None)),
            patch(
                "services.evaluation.request_model_evaluation",
                side_effect=EvaluationRejected("evaluation_failed", "TimeoutError", "timeout"),
            ) as request,
            patch("services.evaluation.fail_evaluation", return_value="failed") as fail,
            patch("services.evaluation.settings") as settings,
        ):
            settings.gemini_api_key = "test-key"
            settings.gemini_model = "gemini-3.5-flash"
            process_evaluation(work)
        request.assert_called_once()
        fail.assert_called_once()

    def test_assess_model_output_stores_evaluation_model(self):
        payload = model([("S-001", "Yes")])
        assessment = assess_model_output(
            payload,
            SEGMENTS,
            [QUESTIONS[0]],
            evaluation_model="gemini-3.1-flash-lite",
        )
        self.assertEqual(assessment.evaluation.evaluation_model, "gemini-3.1-flash-lite")

    def test_evaluation_gemini_budget_raises_before_next_model(self):
        from workers.evaluation import _ensure_gemini_budget

        with patch("workers.evaluation.time.perf_counter", return_value=200.0):
            with self.assertRaises(EvaluationRejected) as caught:
                _ensure_gemini_budget(0.0, 150, budget_error_category="evaluation_failed")
        self.assertEqual(caught.exception.category, "evaluation_failed")
        self.assertEqual(caught.exception.error_detail, "timeout")

    def test_settings_expose_gemini_budgets(self):
        loaded = Settings(_env_file=None)
        self.assertEqual(loaded.transcript_refinement_budget_seconds, 100)
        self.assertEqual(loaded.transcript_refinement_timeout_seconds, 30)
        self.assertEqual(loaded.evaluation_gemini_timeout_seconds, 30)
        self.assertEqual(loaded.evaluation_gemini_budget_seconds, 150)
        self.assertEqual(loaded.gemini_model, "gemini-3.5-flash-lite")
        self.assertEqual(loaded.groq_chat_model, "openai/gpt-oss-120b")
        self.assertEqual(loaded.groq_chat_fallback_model, "qwen/qwen3.8-27b")

    def test_exhausted_gemini_chain_uses_groq_when_configured(self):
        class Exhausted(Exception):
            def __init__(self) -> None:
                self.code = 429
                self.status = "RESOURCE_EXHAUSTED"
                super().__init__("429 RESOURCE_EXHAUSTED")

        payload = model([("S-001", "Yes")])
        failures = [Exhausted() for _ in range(1 + len(GEMINI_MODEL_FALLBACKS))]
        with (
            patch("workers.groq_evaluation.groq_model_listed", return_value=True) as listed,
            patch(
                "workers.groq_evaluation.request_groq_model_evaluation",
                return_value=(payload, "openai/gpt-oss-120b"),
            ) as groq_eval,
        ):
            result, seen = _switch_models(failures, groq_api_key="groq-test")
        self.assertTrue(result.evaluation_fallback_used)
        self.assertEqual(result.model, "openai/gpt-oss-120b")
        listed.assert_called_once()
        groq_eval.assert_called_once()
        self.assertEqual(len(seen), 1 + len(GEMINI_MODEL_FALLBACKS))

    def test_groq_ring_skipped_when_client_error_is_not_switchable(self):
        class Invalid(Exception):
            def __init__(self) -> None:
                self.code = 400
                self.status = "INVALID_ARGUMENT"
                super().__init__("400 INVALID_ARGUMENT")

        with patch("workers.groq_evaluation.request_groq_model_evaluation") as groq_eval:
            with self.assertRaises(EvaluationRejected):
                _switch_models([Invalid()])
        groq_eval.assert_not_called()

    def test_groq_ring_skipped_when_gemini_chain_times_out(self):
        seen: list[dict] = []
        with patch("workers.groq_evaluation.request_groq_model_evaluation") as groq_eval:
            with self.assertRaises(EvaluationRejected) as caught:
                _switch_models([TimeoutError("timed out") for _ in range(4)], seen)
        groq_eval.assert_not_called()
        self.assertEqual(caught.exception.error_detail, "timeout")

    def test_groq_ring_requires_model_in_list(self):
        class Missing(Exception):
            def __init__(self) -> None:
                self.code = 404
                self.status = "NOT_FOUND"
                super().__init__("404 NOT_FOUND")

        failures = [Missing() for _ in range(1 + len(GEMINI_MODEL_FALLBACKS))]
        with (
            patch("workers.groq_evaluation.groq_model_listed", return_value=False) as listed,
            patch("workers.groq_evaluation.request_groq_model_evaluation") as groq_eval,
        ):
            with self.assertRaises(EvaluationRejected) as caught:
                _switch_models(failures, groq_api_key="groq-test")
        listed.assert_called_once()
        groq_eval.assert_not_called()
        self.assertEqual(caught.exception.error_detail, "not_listed")

    def test_groq_chat_body_uses_json_object_and_schema(self):
        from workers.groq_evaluation import _chat_body

        body = _chat_body("prompt", ModelEvaluation, "openai/gpt-oss-120b")
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(body["model"], "openai/gpt-oss-120b")
        self.assertIn("JSON şeması", body["messages"][0]["content"])
        self.assertEqual(body["messages"][1]["content"], "prompt")

    def test_assess_model_output_stores_groq_fallback_flag(self):
        payload = model([("S-001", "Yes")])
        assessment = assess_model_output(
            payload,
            SEGMENTS,
            [QUESTIONS[0]],
            evaluation_model="openai/gpt-oss-120b",
            evaluation_fallback_used=True,
        )
        self.assertTrue(assessment.evaluation.evaluation_fallback_used)

    def test_groq_chat_switches_to_fallback_on_http_429(self):
        from workers.evaluation import EvaluationRejected
        from workers.groq_evaluation import request_groq_model_evaluation

        payload = model([("S-001", "Yes")])

        def complete(prompt, schema, api_key, model, **kwargs):
            if model == "openai/gpt-oss-120b":
                raise EvaluationRejected("evaluation_failed", "GroqHttp", "HTTP_429")
            return payload

        with (
            patch("workers.groq_evaluation.groq_model_listed", return_value=True),
            patch("workers.groq_evaluation._complete_groq_chat", side_effect=complete) as calls,
            patch("workers.groq_evaluation.settings") as groq_settings,
        ):
            groq_settings.groq_chat_fallback_model = "qwen/qwen3.8-27b"
            result, used = request_groq_model_evaluation(
                "p",
                ModelEvaluation,
                "key",
                "openai/gpt-oss-120b",
            )
        self.assertEqual(used, "qwen/qwen3.8-27b")
        self.assertEqual(result.items[0].questionId, "S-001")
        self.assertEqual([c.args[3] for c in calls.call_args_list], ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"])

    def test_groq_chat_does_not_switch_on_http_400(self):
        from workers.evaluation import EvaluationRejected
        from workers.groq_evaluation import request_groq_model_evaluation

        with (
            patch("workers.groq_evaluation.groq_model_listed", return_value=True),
            patch(
                "workers.groq_evaluation._complete_groq_chat",
                side_effect=EvaluationRejected("evaluation_failed", "GroqHttp", "HTTP_400"),
            ),
            patch("workers.groq_evaluation.settings") as groq_settings,
        ):
            groq_settings.groq_chat_fallback_model = "qwen/qwen3.8-27b"
            with self.assertRaises(EvaluationRejected) as caught:
                request_groq_model_evaluation(
                    "p",
                    ModelEvaluation,
                    "key",
                    "openai/gpt-oss-120b",
                )
        self.assertEqual(caught.exception.error_detail, "HTTP_400")

    def test_extract_last_json_object_strips_reasoning_prefix(self):
        from workers.groq_evaluation import extract_last_json_object

        wrapped = (
            'thinking step...\n'
            '{"speakerRoles":[], "items":[], "escalationRisk": false}\n'
        )
        good = json.dumps(
            {
                "speakerRoles": [
                    {"speakerLabel": "SPEAKER_00", "role": "Representative"},
                    {"speakerLabel": "SPEAKER_01", "role": "Customer"},
                ],
                "items": [],
            }
        )
        text = f"reasoning noise\n{good}"
        extracted = extract_last_json_object(text)
        self.assertEqual(json.loads(extracted), json.loads(good))
        self.assertEqual(extract_last_json_object(wrapped), '{"speakerRoles":[], "items":[], "escalationRisk": false}')

    def test_log_groq_attempt_records_rate_limit_headers(self):
        from core.pipeline_log import log_groq_attempt

        logged: list[str] = []

        def capture(message: str) -> None:
            logged.append(message)

        with patch("core.pipeline_log.logger.info", side_effect=capture):
            log_groq_attempt(
                "C-LOG",
                model="openai/gpt-oss-120b",
                attempt=1,
                duration_ms=12,
                outcome="ok",
                ratelimit_remaining_tokens="9000",
                ratelimit_limit_tokens="12000",
                retry_after="2",
            )
        self.assertEqual(len(logged), 1)
        line = logged[0]
        self.assertIn("stage=groq", line)
        self.assertIn("x-ratelimit-remaining-tokens=9000", line)
        self.assertIn("x-ratelimit-limit-tokens=12000", line)
        self.assertIn("retry-after=2", line)


if __name__ == "__main__":
    unittest.main()
