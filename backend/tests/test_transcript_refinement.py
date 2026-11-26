import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.config import GEMINI_MODEL_FALLBACKS, Settings
from schemas.transcript import RefinedLine, RefinedTranscript
from services.transcript_refinement import (
    ROLE_ASSIGNMENT_RULES,
    SENTENCE_INTEGRITY_RULE,
    ZERO_HALLUCINATION_RULE,
    build_refinement_prompt,
    prepare_groq_segments,
    refine_transcript,
    stored_segments_from_refinement,
)
import workers.speech as speech
from workers.evaluation import EvaluationRejected, GeminiJsonResult, _generation_config
from workers.speech import groq_upload_command


TURNS = [
    {"start": 0.0, "end": 1.2, "speaker": "SPEAKER_00"},
    {"start": 1.2, "end": 2.4, "speaker": "SPEAKER_01"},
]


def _refined(lines: list[RefinedLine]) -> RefinedTranscript:
    return RefinedTranscript(lines=lines)


class TranscriptRefinementTests(unittest.TestCase):
    def test_flag_defaults_off(self):
        self.assertFalse(Settings.model_fields["enable_llm_transcript_refinement"].default)

    def test_groq_upload_is_one_lightweight_piece_without_silence_trim(self):
        command = groq_upload_command("ffmpeg", "in.wav", "out.mp3")
        self.assertNotIn("-af", command)
        self.assertEqual(command[command.index("-ac") + 1], "1")
        self.assertEqual(command[command.index("-ar") + 1], "16000")
        self.assertEqual(command[command.index("-b:a") + 1], "64k")
        self.assertEqual(command[-1], "out.mp3")
        self.assertNotIn("silenceremove", command)
        self.assertNotIn("segment", command)
        self.assertNotIn("highpass", command)
        self.assertNotIn("loudnorm", command)

    def test_flag_off_keeps_the_diarization_wav(self):
        with (
            patch.object(speech.settings, "enable_llm_transcript_refinement", False),
            patch.object(speech, "_encode_groq_upload") as encode,
        ):
            selected, extra = speech._select_groq_media(Path("call.mp3"), Path("norm.wav"))
        self.assertEqual(selected, Path("norm.wav"))
        self.assertIsNone(extra)
        encode.assert_not_called()

    def test_small_supported_original_skips_ffmpeg_for_groq(self):
        source = Path("call.mp3")
        with (
            patch.object(speech.settings, "enable_llm_transcript_refinement", True),
            patch.object(speech, "_groq_source_size", return_value=6 * 1024 * 1024),
            patch.object(speech, "_encode_groq_upload") as encode,
        ):
            selected, extra = speech._select_groq_media(source, Path("norm.wav"))
        self.assertEqual(selected, source)
        self.assertIsNone(extra)
        encode.assert_not_called()

    def test_oversize_original_is_compressed_for_groq(self):
        encoded = Path("/tmp/groq-temp.mp3")
        source = Path("call.mp3")
        with (
            patch.object(speech.settings, "enable_llm_transcript_refinement", True),
            patch.object(speech, "_groq_source_size", return_value=26 * 1024 * 1024),
            patch.object(speech, "_encode_groq_upload", return_value=encoded) as encode,
        ):
            selected, extra = speech._select_groq_media(source, Path("norm.wav"))
        self.assertEqual(selected, encoded)
        self.assertEqual(extra, encoded)
        encode.assert_called_once_with(source)

    def test_high_no_speech_segment_stays_in_the_llm_input(self):
        prepared = prepare_groq_segments(
            [
                {
                    "id": 4,
                    "start": 0.0,
                    "end": 1.0,
                    "text": "alo",
                    "no_speech_prob": 0.99,
                }
            ]
        )
        self.assertEqual(prepared, [{"id": 4, "start": 0.0, "end": 1.0, "text": "alo"}])

    def test_prompt_forbids_text_that_is_not_in_groq(self):
        prompt = build_refinement_prompt(
            [{"id": 1, "start": 0.0, "end": 1.0, "text": "buyurun"}],
            TURNS,
        )
        self.assertIn(ZERO_HALLUCINATION_RULE, prompt)
        self.assertIn(SENTENCE_INTEGRITY_RULE, prompt)
        self.assertIn(ROLE_ASSIGNMENT_RULES, prompt)
        self.assertIn("Halk Bankası Genel Müdürlükten arıyorum", prompt)
        self.assertIn("PYANNOTE_TURNS_JSON", prompt)

    def test_split_question_answer_matches_stored_segment_shape(self):
        groq = [
            {"id": 1, "start": 0.0, "end": 1.1, "text": "Size mi ait"},
            {"id": 2, "start": 1.2, "end": 2.2, "text": "Hayır bana ait değil"},
        ]
        parsed = _refined(
            [
                RefinedLine(
                    start=0.0,
                    end=1.1,
                    speaker="Temsilci",
                    text="Size mi ait?",
                    groq_ids=[1],
                ),
                RefinedLine(
                    start=1.2,
                    end=2.2,
                    speaker="Müşteri 1",
                    text="Hayır, bana ait değil.",
                    groq_ids=[2],
                ),
            ]
        )
        segments = stored_segments_from_refinement(parsed, groq, TURNS)
        self.assertIsNotNone(segments)
        assert segments is not None
        self.assertEqual(
            [item["segmentId"] for item in segments],
            ["SEG-001", "SEG-002"],
        )
        self.assertEqual(segments[0]["speakerLabel"], "Temsilci")
        self.assertEqual(segments[1]["speakerLabel"], "Müşteri 1")
        self.assertEqual(segments[0]["order"], 1)

    def test_missing_groq_id_is_rejected(self):
        groq = [
            {"id": 1, "start": 0.0, "end": 1.0, "text": "alo"},
            {"id": 2, "start": 1.0, "end": 2.0, "text": "evet"},
        ]
        parsed = _refined(
            [
                RefinedLine(
                    start=0.0,
                    end=1.0,
                    speaker="Temsilci",
                    text="alo",
                    groq_ids=[1],
                )
            ]
        )
        self.assertIsNone(stored_segments_from_refinement(parsed, groq, TURNS))

    def test_added_sentence_is_rejected(self):
        groq = [{"id": 1, "start": 0.0, "end": 1.0, "text": "alo"}]
        parsed = _refined(
            [
                RefinedLine(
                    start=0.0,
                    end=1.0,
                    speaker="Temsilci",
                    text="Merhaba iyi günler hoş geldiniz size nasıl yardımcı olabilirim alo",
                    groq_ids=[1],
                )
            ]
        )
        self.assertIsNone(stored_segments_from_refinement(parsed, groq, TURNS))

    def test_single_speaker_is_rejected(self):
        groq = [
            {"id": 1, "start": 0.0, "end": 1.0, "text": "alo"},
            {"id": 2, "start": 1.0, "end": 2.0, "text": "buyurun"},
        ]
        parsed = _refined(
            [
                RefinedLine(start=0.0, end=1.0, speaker="Temsilci", text="alo", groq_ids=[1]),
                RefinedLine(start=1.0, end=2.0, speaker="Temsilci", text="buyurun", groq_ids=[2]),
            ]
        )
        self.assertIsNone(stored_segments_from_refinement(parsed, groq, TURNS))

    def test_pyannote_label_is_rejected(self):
        groq = [{"id": 1, "start": 0.0, "end": 1.0, "text": "alo"}]
        parsed = _refined(
            [
                RefinedLine(
                    start=0.0,
                    end=1.0,
                    speaker="SPEAKER_00",
                    text="alo",
                    groq_ids=[1],
                )
            ]
        )
        self.assertIsNone(stored_segments_from_refinement(parsed, groq, TURNS))

    def test_bank_opening_is_representative(self):
        groq = [
            {"id": 1, "start": 0.0, "end": 2.0, "text": "Halk Bankası Genel Müdürlükten arıyorum"},
            {"id": 2, "start": 2.0, "end": 3.0, "text": "Buyurun"},
        ]
        parsed = _refined(
            [
                RefinedLine(
                    start=0.0,
                    end=2.0,
                    speaker="Temsilci",
                    text="Halk Bankası Genel Müdürlükten arıyorum.",
                    groq_ids=[1],
                ),
                RefinedLine(
                    start=2.0,
                    end=3.0,
                    speaker="Müşteri 1",
                    text="Buyurun.",
                    groq_ids=[2],
                ),
            ]
        )
        segments = stored_segments_from_refinement(parsed, groq, TURNS)
        self.assertIsNotNone(segments)
        assert segments is not None
        self.assertEqual(segments[0]["speakerLabel"], "Temsilci")

    def test_flag_off_does_not_call_gemini(self):
        with (
            patch("services.transcript_refinement.settings") as settings,
            patch("services.transcript_refinement.generate_json") as generate,
        ):
            settings.enable_llm_transcript_refinement = False
            result = refine_transcript("C-001", [{"text": "alo", "start": 0, "end": 1}], TURNS)
        self.assertIsNone(result)
        generate.assert_not_called()

    def test_refinement_gemini_config_matches_lite_and_flash_expectations(self):
        fast = _generation_config(
            "gemini-3.5-flash",
            RefinedTranscript,
            disable_thinking=True,
        )
        plain = _generation_config("gemini-3.5-flash", RefinedTranscript)
        lite_35 = _generation_config(
            "gemini-3.5-flash-lite",
            RefinedTranscript,
            disable_thinking=True,
        )
        lite_25 = _generation_config(
            "gemini-2.5-flash-lite",
            RefinedTranscript,
            disable_thinking=True,
        )
        eval_lite_25 = _generation_config("gemini-2.5-flash-lite", RefinedTranscript)
        self.assertIsNone(fast.thinking_config.thinking_budget)
        self.assertEqual(fast.thinking_config.thinking_level, "MINIMAL")
        self.assertEqual(plain.thinking_config.thinking_level, "LOW")
        self.assertIsNone(plain.thinking_config.thinking_budget)
        self.assertIsNone(lite_35.thinking_config)
        self.assertIsNone(lite_25.thinking_config)
        self.assertEqual(eval_lite_25.thinking_config.thinking_budget, 0)
        self.assertIsNone(eval_lite_25.thinking_config.thinking_level)

    def test_refinement_generation_config_never_sets_budget_and_level_together(self):
        for model in (
            "gemini-3.5-flash",
            "gemini-3.5-flash-lite",
            "gemini-2.5-flash-lite",
        ):
            cfg = _generation_config(model, RefinedTranscript, disable_thinking=True)
            thinking = cfg.thinking_config
            if thinking is None:
                continue
            has_budget = thinking.thinking_budget is not None
            has_level = thinking.thinking_level is not None
            self.assertFalse(has_budget and has_level)

    def test_refine_transcript_uses_evaluation_gemini_model_and_fallbacks(self):
        with (
            patch("services.transcript_refinement.settings") as settings,
            patch("services.transcript_refinement.generate_json") as generate,
        ):
            settings.enable_llm_transcript_refinement = True
            settings.gemini_api_key = "secret"
            settings.gemini_model = "gemini-3.5-flash"
            settings.transcript_refinement_budget_seconds = 40
            refined = RefinedTranscript(
                lines=[
                    RefinedLine(
                        start=0.0,
                        end=1.0,
                        speaker="Temsilci",
                        text="alo",
                        groq_ids=[0],
                    ),
                    RefinedLine(
                        start=1.2,
                        end=2.2,
                        speaker="Müşteri 1",
                        text="evet",
                        groq_ids=[1],
                    ),
                ]
            )
            generate.return_value = GeminiJsonResult(refined, "gemini-3.5-flash")
            segments = refine_transcript(
                "C-021",
                [
                    {"start": 0.0, "end": 1.0, "text": "alo"},
                    {"start": 1.2, "end": 2.2, "text": "evet"},
                ],
                TURNS,
            )
        self.assertIsNotNone(segments)
        generate.assert_called_once()
        args = generate.call_args.args
        kwargs = generate.call_args.kwargs
        self.assertEqual(args[3], "gemini-3.5-flash")
        self.assertNotIn("fallback_models", kwargs)
        self.assertTrue(kwargs["disable_thinking"])
        self.assertEqual(kwargs["budget_seconds"], 40)
        self.assertEqual(kwargs["budget_error_category"], "refinement_timeout")

    def test_refinement_budget_timeout_logs_and_returns_none(self):
        with (
            patch("services.transcript_refinement.settings") as settings,
            patch("services.transcript_refinement.generate_json") as generate,
            patch("services.transcript_refinement.log_stage") as log_stage,
        ):
            settings.enable_llm_transcript_refinement = True
            settings.gemini_api_key = "secret"
            settings.gemini_model = "gemini-3.5-flash"
            settings.transcript_refinement_budget_seconds = 40
            generate.side_effect = EvaluationRejected(
                "refinement_timeout",
                "GeminiBudget",
                "timeout",
            )
            result = refine_transcript(
                "C-022",
                [
                    {"start": 0.0, "end": 1.0, "text": "alo"},
                    {"start": 1.2, "end": 2.2, "text": "evet"},
                ],
                TURNS,
            )
        self.assertIsNone(result)
        end_calls = [c for c in log_stage.call_args_list if c.args[1] == "transcript_refinement"]
        self.assertTrue(end_calls)
        self.assertEqual(end_calls[-1].kwargs.get("error_category"), "refinement_timeout")

    def test_refinement_fallback_order_matches_evaluation(self):
        from workers.evaluation import _fallback_models

        self.assertEqual(
            _fallback_models("gemini-3.5-flash"),
            GEMINI_MODEL_FALLBACKS,
        )
        self.assertEqual(len(GEMINI_MODEL_FALLBACKS), 3)
        self.assertIn("gemini-3.6-flash", GEMINI_MODEL_FALLBACKS)

    def test_groq_multipart_omits_prompt_and_word_timestamps(self):
        with tempfile.NamedTemporaryFile(suffix=".wav") as handle:
            handle.write(b"RIFF")
            handle.flush()
            body, _content_type = speech._groq_multipart_body(
                Path(handle.name),
                {
                    "model": "whisper-large-v3",
                    "language": "tr",
                    "response_format": "verbose_json",
                    "temperature": "0",
                },
            )
        self.assertNotIn(b'name="prompt"', body)
        self.assertNotIn(b"timestamp_granularities", body)

    def test_wav_groq_body_keeps_wav_content_type(self):
        with tempfile.NamedTemporaryFile(suffix=".wav") as handle:
            handle.write(b"RIFF")
            handle.flush()
            body, _content_type = speech._groq_multipart_body(Path(handle.name), {"model": "whisper-large-v3"})
        self.assertIn(b"Content-Type: audio/wav\r\n", body)


if __name__ == "__main__":
    unittest.main()
