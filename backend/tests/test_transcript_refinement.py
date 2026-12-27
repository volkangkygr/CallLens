import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.config import TRANSCRIPT_REFINEMENT_MODELS, Settings
from schemas.transcript import RefinedLine, RefinedTranscript
from services.transcript_refinement import (
    NAME_RULE,
    PHONETIC_REPAIR_RULE,
    PROFANITY_RULE,
    SPEAKER_TIME_RULE,
    TRUNCATION_RULE,
    ZERO_HALLUCINATION_RULE,
    build_refinement_prompt,
    prepare_source_segments,
    refine_transcript,
    stored_segments_from_refinement,
)
import workers.speech as speech
from workers.evaluation import EvaluationRejected, GeminiJsonResult, _generation_config
from workers.speech import groq_upload_command


SOURCE = [
    {
        "speakerLabel": "SPEAKER_00",
        "startTime": 0.0,
        "endTime": 1.1,
        "text": "Size mi ait",
    },
    {
        "speakerLabel": "SPEAKER_01",
        "startTime": 1.2,
        "endTime": 2.2,
        "text": "Hayır bana ait değil",
    },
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

    def test_groq_upload_uses_normalized_wav_under_size_cap(self):
        with (
            patch.object(speech, "_groq_source_size", return_value=1024),
            patch.object(speech, "_encode_groq_upload") as encode,
        ):
            selected, extra = speech._select_groq_media(Path("call.mp3"), Path("norm.wav"))
        self.assertEqual(selected, Path("norm.wav"))
        self.assertIsNone(extra)
        encode.assert_not_called()

    def test_groq_upload_uses_normalized_wav_for_small_original(self):
        source = Path("call.mp3")
        def _size(path: Path) -> int:
            return 6 * 1024 * 1024 if path == Path("norm.wav") else 0

        with (
            patch.object(speech, "_groq_source_size", side_effect=_size),
            patch.object(speech, "_encode_groq_upload") as encode,
        ):
            selected, extra = speech._select_groq_media(source, Path("norm.wav"))
        self.assertEqual(selected, Path("norm.wav"))
        self.assertIsNone(extra)
        encode.assert_not_called()

    def test_oversize_normalized_is_compressed_for_groq(self):
        encoded = Path("/tmp/groq-temp.mp3")
        source = Path("call.mp3")
        def _size(path: Path) -> int:
            return 26 * 1024 * 1024 if path == Path("norm.wav") else 0

        with (
            patch.object(speech, "_groq_source_size", side_effect=_size),
            patch.object(speech, "_encode_groq_upload", return_value=encoded) as encode,
        ):
            selected, extra = speech._select_groq_media(source, Path("norm.wav"))
        self.assertEqual(selected, encoded)
        self.assertEqual(extra, encoded)
        encode.assert_called_once_with(source)

    def test_source_segments_keep_speaker_and_time(self):
        prepared = prepare_source_segments(
            [
                {
                    "speakerLabel": "SPEAKER_00",
                    "startTime": 0.0,
                    "endTime": 1.0,
                    "text": "alo",
                }
            ]
        )
        self.assertEqual(
            prepared,
            [
                {
                    "id": 1,
                    "speakerLabel": "SPEAKER_00",
                    "startTime": 0.0,
                    "endTime": 1.0,
                    "text": "alo",
                }
            ],
        )

    def test_prompt_repairs_speech_without_changing_roles_or_names(self):
        prompt = build_refinement_prompt(prepare_source_segments(SOURCE))
        self.assertIn(ZERO_HALLUCINATION_RULE, prompt)
        self.assertIn(PHONETIC_REPAIR_RULE, prompt)
        self.assertIn(TRUNCATION_RULE, prompt)
        self.assertIn(PROFANITY_RULE, prompt)
        self.assertIn(NAME_RULE, prompt)
        self.assertIn(SPEAKER_TIME_RULE, prompt)
        self.assertIn("SEGMENTS_JSON", prompt)
        self.assertNotIn("Halk Bankası", prompt)
        self.assertNotIn("PYANNOTE_TURNS_JSON", prompt)

    def test_text_edit_keeps_speaker_and_timestamps(self):
        source = prepare_source_segments(SOURCE)
        parsed = _refined(
            [
                RefinedLine(id=1, text="Size mi ait?"),
                RefinedLine(id=2, text="Hayır, bana ait değil."),
            ]
        )
        segments = stored_segments_from_refinement(parsed, source)
        self.assertIsNotNone(segments)
        assert segments is not None
        self.assertEqual(segments[0]["speakerLabel"], "SPEAKER_00")
        self.assertEqual(segments[1]["speakerLabel"], "SPEAKER_01")
        self.assertEqual(segments[0]["startTime"], 0.0)
        self.assertEqual(segments[0]["endTime"], 1.1)
        self.assertEqual(segments[1]["startTime"], 1.2)
        self.assertEqual(segments[1]["endTime"], 2.2)
        self.assertEqual(segments[0]["text"], "Size mi ait?")
        self.assertEqual(segments[0]["segmentId"], "SEG-001")

    def test_missing_source_id_is_rejected(self):
        source = prepare_source_segments(SOURCE)
        parsed = _refined([RefinedLine(id=1, text="Size mi ait?")])
        self.assertIsNone(stored_segments_from_refinement(parsed, source))

    def test_added_sentence_is_rejected(self):
        source = prepare_source_segments(
            [
                {
                    "speakerLabel": "SPEAKER_00",
                    "startTime": 0.0,
                    "endTime": 1.0,
                    "text": "alo",
                },
                {
                    "speakerLabel": "SPEAKER_01",
                    "startTime": 1.0,
                    "endTime": 2.0,
                    "text": "evet",
                },
            ]
        )
        parsed = _refined(
            [
                RefinedLine(
                    id=1,
                    text="Merhaba iyi günler hoş geldiniz size nasıl yardımcı olabilirim alo",
                ),
                RefinedLine(id=2, text="evet"),
            ]
        )
        self.assertIsNone(stored_segments_from_refinement(parsed, source))

    def test_flag_off_does_not_call_gemini(self):
        with (
            patch("services.transcript_refinement.settings") as settings,
            patch("services.transcript_refinement.generate_json") as generate,
        ):
            settings.enable_llm_transcript_refinement = False
            result = refine_transcript("C-001", SOURCE)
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

    def test_refine_transcript_uses_lite_chain_and_short_timeout(self):
        with (
            patch("services.transcript_refinement.settings") as settings,
            patch("services.transcript_refinement.generate_json") as generate,
        ):
            settings.enable_llm_transcript_refinement = True
            settings.gemini_api_key = "secret"
            settings.transcript_refinement_budget_seconds = 100
            settings.transcript_refinement_timeout_seconds = 30
            refined = RefinedTranscript(
                lines=[
                    RefinedLine(id=1, text="Size mi ait?"),
                    RefinedLine(id=2, text="Hayır, bana ait değil."),
                ]
            )
            generate.return_value = GeminiJsonResult(refined, TRANSCRIPT_REFINEMENT_MODELS[0])
            segments = refine_transcript("C-021", SOURCE)
        self.assertIsNotNone(segments)
        generate.assert_called_once()
        args = generate.call_args.args
        kwargs = generate.call_args.kwargs
        self.assertEqual(args[3], TRANSCRIPT_REFINEMENT_MODELS[0])
        self.assertEqual(kwargs["fallback_models"], TRANSCRIPT_REFINEMENT_MODELS[1:])
        self.assertEqual(
            kwargs["fallback_models"],
            ("gemini-3.1-flash-lite", "gemini-2.5-flash-lite"),
        )
        self.assertTrue(kwargs["disable_thinking"])
        self.assertEqual(kwargs["budget_seconds"], 100)
        self.assertEqual(kwargs["timeout_seconds"], 30)
        self.assertEqual(kwargs["retry_attempts"], 1)
        self.assertEqual(kwargs["budget_error_category"], "refinement_timeout")
        assert segments is not None
        self.assertEqual(segments[0]["speakerLabel"], "SPEAKER_00")
        self.assertEqual(segments[0]["startTime"], 0.0)

    def test_refinement_budget_timeout_logs_and_returns_none(self):
        with (
            patch("services.transcript_refinement.settings") as settings,
            patch("services.transcript_refinement.generate_json") as generate,
            patch("services.transcript_refinement.log_stage") as log_stage,
        ):
            settings.enable_llm_transcript_refinement = True
            settings.gemini_api_key = "secret"
            settings.transcript_refinement_budget_seconds = 100
            settings.transcript_refinement_timeout_seconds = 30
            generate.side_effect = EvaluationRejected(
                "refinement_timeout",
                "GeminiBudget",
                "timeout",
            )
            result = refine_transcript("C-022", SOURCE)
        self.assertIsNone(result)
        end_calls = [c for c in log_stage.call_args_list if c.args[1] == "transcript_refinement"]
        self.assertTrue(end_calls)
        self.assertEqual(end_calls[-1].kwargs.get("error_category"), "refinement_timeout")

    def test_refinement_chain_is_separate_from_evaluation(self):
        from core.config import GEMINI_MODEL_FALLBACKS
        from workers.evaluation import _fallback_models

        self.assertEqual(
            _fallback_models("gemini-3.5-flash"),
            GEMINI_MODEL_FALLBACKS,
        )
        self.assertEqual(
            TRANSCRIPT_REFINEMENT_MODELS,
            (
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
                "gemini-2.5-flash-lite",
            ),
        )
        self.assertNotIn("gemini-2.5-flash-lite", GEMINI_MODEL_FALLBACKS)
        self.assertEqual(
            Settings.model_fields["transcript_refinement_timeout_seconds"].default,
            30,
        )
        self.assertEqual(
            Settings.model_fields["transcript_refinement_budget_seconds"].default,
            100,
        )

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
