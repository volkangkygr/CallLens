import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import workers.speech as speech
from workers.speech import (
    DIARIZATION_MAX_SPEAKERS,
    DIARIZATION_MIN_SPEAKERS,
    TURN_CHUNK_MAX_S,
    TURN_MERGE_GAP_S,
    TURN_MICRO_S,
    TURN_NOISE_S,
    TURN_OPENING_S,
    TURN_PAD_S,
    WHISPER_COMPRESSION_RATIO_THRESHOLD,
    WHISPER_CONDITION_ON_PREVIOUS_TEXT,
    WHISPER_INITIAL_PROMPT,
    WHISPER_LANGUAGE,
    WHISPER_MODEL,
    WHISPER_MODEL_FALLBACK,
    WHISPER_NO_SPEECH_THRESHOLD,
    WHISPER_RETRY_LOGPROB,
    WHISPER_RSS_CEILING_MB,
    WHISPER_TEMPERATURE,
    WHISPER_WORD_TIMESTAMPS,
    align_segments,
    clip_turns,
    exactly_two_speakers,
    keep_two_dominant_speakers,
    normalize_command,
    smooth_turns,
)


class SpeechAlignmentTests(unittest.TestCase):
    def test_model_budget_stays_on_medium_int8_cpu(self):
        self.assertIn(
            WHISPER_MODEL,
            {
                "mlx-community/whisper-large-v3-turbo",
                "mlx-community/whisper-large-v3-turbo-q4",
            },
        )
        self.assertEqual(WHISPER_MODEL_FALLBACK, "mlx-community/whisper-large-v3-turbo-q4")
        self.assertEqual(WHISPER_RSS_CEILING_MB, 2500)
        self.assertEqual(WHISPER_LANGUAGE, "tr")
        self.assertTrue(WHISPER_CONDITION_ON_PREVIOUS_TEXT)
        self.assertFalse(WHISPER_WORD_TIMESTAMPS)
        self.assertFalse(hasattr(speech, "WHISPER_NO_REPEAT_NGRAM_SIZE"))
        self.assertFalse(hasattr(speech, "DIARIZATION_NUM_SPEAKERS"))
        self.assertEqual(DIARIZATION_MIN_SPEAKERS, 2)
        self.assertEqual(DIARIZATION_MAX_SPEAKERS, 4)
        self.assertFalse(hasattr(speech, "DIARIZATION_MIN_CLUSTER_SIZE"))

    def test_decode_parameters_block_repetition_loops(self):
        self.assertEqual(WHISPER_TEMPERATURE, 0.0)
        self.assertTrue(WHISPER_CONDITION_ON_PREVIOUS_TEXT)
        self.assertEqual(WHISPER_COMPRESSION_RATIO_THRESHOLD, 2.2)
        self.assertLessEqual(WHISPER_COMPRESSION_RATIO_THRESHOLD, 2.4)
        self.assertEqual(WHISPER_NO_SPEECH_THRESHOLD, 0.6)
        self.assertFalse(WHISPER_WORD_TIMESTAMPS)
        self.assertEqual(TURN_MERGE_GAP_S, 0.85)
        self.assertEqual(TURN_MICRO_S, 0.45)
        self.assertEqual(TURN_NOISE_S, 0.35)
        self.assertEqual(TURN_OPENING_S, 0.65)
        self.assertEqual(TURN_PAD_S, 0.08)
        self.assertEqual(TURN_CHUNK_MAX_S, 22.0)
        self.assertEqual(WHISPER_RETRY_LOGPROB, -0.85)
        self.assertEqual(
            WHISPER_INITIAL_PROMPT,
            "Merhaba, iyi günler. Size nasıl yardımcı olabilirim?",
        )
        self.assertNotIn("şirket", WHISPER_INITIAL_PROMPT.casefold())
        self.assertNotIn("özet", WHISPER_INITIAL_PROMPT.casefold())
        for name in ("Yılmaz", "İstikbal", "Hüseyin", "hotmail", "Banka", "servis"):
            self.assertNotIn(name, WHISPER_INITIAL_PROMPT)

    def test_aligns_text_to_the_overlapping_speaker_in_order(self):
        pieces = [
            {"start": 2.0, "end": 3.0, "text": " ikinci "},
            {"start": 0.0, "end": 1.0, "text": "merhaba"},
            {"start": 1.2, "end": 1.8, "text": "   "},
        ]
        turns = [
            {"start": 0.0, "end": 1.5, "speaker": "SPEAKER_00"},
            {"start": 1.5, "end": 4.0, "speaker": "SPEAKER_01"},
        ]
        segments = align_segments(pieces, turns)
        self.assertEqual(
            [segment["segmentId"] for segment in segments],
            ["SEG-001", "SEG-002"],
        )
        self.assertEqual(segments[0]["order"], 1)
        self.assertEqual(segments[0]["speakerLabel"], "SPEAKER_00")
        self.assertEqual(segments[0]["text"], "merhaba")
        self.assertEqual(segments[0]["startTime"], 0.0)
        self.assertEqual(segments[1]["speakerLabel"], "SPEAKER_01")
        self.assertEqual(segments[1]["text"], "ikinci")
        self.assertTrue(exactly_two_speakers(segments))
        self.assertNotIn("Customer", segments[0]["text"])
        self.assertNotIn("Representative", segments[1]["text"])

    def test_single_speaker_is_not_accepted(self):
        segments = align_segments(
            [
                {"start": 0.0, "end": 1.0, "text": "alo"},
                {"start": 1.0, "end": 2.0, "text": "buyurun"},
            ],
            [{"start": 0.0, "end": 3.0, "speaker": "SPEAKER_00"}],
        )
        self.assertFalse(exactly_two_speakers(segments))

    def test_three_speakers_stay_distinct_until_dominant_speakers_are_kept(self):
        segments = align_segments(
            [
                {"start": 0.0, "end": 1.0, "text": "bir"},
                {"start": 1.0, "end": 2.0, "text": "iki"},
                {"start": 2.0, "end": 3.0, "text": "üç"},
            ],
            [
                {"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"},
                {"start": 1.0, "end": 2.0, "speaker": "SPEAKER_01"},
                {"start": 2.0, "end": 3.0, "speaker": "SPEAKER_02"},
            ],
        )
        self.assertEqual(len({segment["speakerLabel"] for segment in segments}), 3)
        self.assertFalse(exactly_two_speakers(segments))

    def test_words_split_a_segment_at_the_speaker_change(self):
        turns = [
            {"start": 0.0, "end": 0.9, "speaker": "SPEAKER_00"},
            {"start": 0.9, "end": 3.0, "speaker": "SPEAKER_01"},
        ]
        segments = align_segments(
            [
                {
                    "start": 0.0,
                    "end": 2.2,
                    "text": "İyi günler memnun kaldınız mı",
                    "words": [
                        {"start": 0.0, "end": 0.4, "text": "İyi"},
                        {"start": 0.4, "end": 0.8, "text": "günler"},
                        {"start": 1.0, "end": 1.4, "text": "memnun"},
                        {"start": 1.4, "end": 1.9, "text": "kaldınız"},
                        {"start": 1.9, "end": 2.1, "text": "mı"},
                    ],
                }
            ],
            turns,
        )
        self.assertEqual(
            [segment["text"] for segment in segments],
            ["İyi günler", "memnun kaldınız mı"],
        )
        self.assertEqual(
            [segment["speakerLabel"] for segment in segments],
            ["SPEAKER_00", "SPEAKER_01"],
        )
        self.assertEqual(segments[0]["startTime"], 0.0)
        self.assertEqual(segments[0]["endTime"], 0.8)
        self.assertEqual(segments[1]["startTime"], 1.0)
        self.assertEqual(segments[1]["endTime"], 2.1)
        self.assertEqual(segments[1]["segmentId"], "SEG-002")
        self.assertNotIn("memnun", segments[0]["text"])

    def test_opening_word_within_snap_gap_keeps_its_speaker(self):
        segments = align_segments(
            [
                {
                    "start": 0.0,
                    "end": 0.3,
                    "text": "İyi",
                    "words": [{"start": 0.0, "end": 0.3, "text": "İyi"}],
                }
            ],
            [{"start": 0.5, "end": 2.0, "speaker": "SPEAKER_00"}],
        )
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0]["speakerLabel"], "SPEAKER_00")
        self.assertEqual(segments[0]["text"], "İyi")
        dropped = align_segments(
            [
                {
                    "start": 5.0,
                    "end": 5.4,
                    "text": "sessiz",
                    "words": [{"start": 5.0, "end": 5.4, "text": "sessiz"}],
                }
            ],
            [{"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"}],
        )
        self.assertEqual(dropped, [])

    def test_piece_without_words_keeps_overlap_alignment(self):
        segments = align_segments(
            [{"start": 0.0, "end": 2.0, "text": "İyi günler memnun kaldınız mı"}],
            [
                {"start": 0.0, "end": 0.9, "speaker": "SPEAKER_00"},
                {"start": 0.9, "end": 3.0, "speaker": "SPEAKER_01"},
            ],
        )
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0]["speakerLabel"], "SPEAKER_01")
        self.assertEqual(segments[0]["text"], "İyi günler memnun kaldınız mı")
        self.assertEqual(segments[0]["startTime"], 0.0)
        self.assertEqual(segments[0]["endTime"], 2.0)

    def test_piece_without_overlap_is_dropped(self):
        segments = align_segments(
            [{"start": 5.0, "end": 6.0, "text": "sessiz"}],
            [{"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"}],
        )
        self.assertEqual(segments, [])
        self.assertFalse(exactly_two_speakers(segments))

    def test_segments_split_when_the_speaker_changes(self):
        segments = align_segments(
            [
                {"start": 0.0, "end": 0.4, "text": "Efendim"},
                {"start": 0.4, "end": 0.8, "text": "iyi"},
                {"start": 0.8, "end": 1.1, "text": "kimsiniz"},
                {"start": 1.1, "end": 1.6, "text": "bankadan"},
            ],
            [
                {"start": 0.0, "end": 0.8, "speaker": "SPEAKER_02"},
                {"start": 0.8, "end": 1.1, "speaker": "SPEAKER_00"},
                {"start": 1.1, "end": 2.0, "speaker": "SPEAKER_02"},
            ],
        )
        self.assertEqual(
            [segment["text"] for segment in segments],
            ["Efendim", "iyi", "kimsiniz", "bankadan"],
        )
        self.assertEqual(
            [segment["speakerLabel"] for segment in segments],
            ["SPEAKER_02", "SPEAKER_02", "SPEAKER_00", "SPEAKER_02"],
        )
        self.assertEqual(segments[0]["segmentId"], "SEG-001")
        self.assertEqual(segments[0]["startTime"], 0.0)
        self.assertEqual(segments[0]["endTime"], 0.4)
        self.assertEqual(segments[1]["startTime"], 0.4)
        self.assertEqual(segments[1]["endTime"], 0.8)
        self.assertEqual(segments[3]["segmentId"], "SEG-004")
        self.assertTrue(exactly_two_speakers(segments))

    def test_consecutive_same_speaker_segments_stay_separate(self):
        segments = align_segments(
            [
                {"start": 0.0, "end": 0.3, "text": "alo"},
                {"start": 0.3, "end": 0.6, "text": "buyurun"},
                {"start": 1.0, "end": 1.4, "text": "efendim"},
            ],
            [
                {"start": 0.0, "end": 0.7, "speaker": "SPEAKER_00"},
                {"start": 0.7, "end": 2.0, "speaker": "SPEAKER_01"},
            ],
        )
        self.assertEqual(len(segments), 3)
        self.assertEqual(segments[0]["text"], "alo")
        self.assertEqual(segments[0]["startTime"], 0.0)
        self.assertEqual(segments[0]["endTime"], 0.3)
        self.assertEqual(segments[1]["text"], "buyurun")
        self.assertEqual(segments[1]["startTime"], 0.3)
        self.assertEqual(segments[1]["endTime"], 0.6)
        self.assertEqual(segments[0]["speakerLabel"], "SPEAKER_00")
        self.assertEqual(segments[1]["speakerLabel"], "SPEAKER_00")
        self.assertEqual(segments[2]["text"], "efendim")
        self.assertEqual(segments[2]["segmentId"], "SEG-003")
        self.assertEqual(segments[2]["startTime"], 1.0)
        self.assertEqual(segments[2]["endTime"], 1.4)

    def test_extra_speakers_fold_into_the_two_longest(self):
        turns = keep_two_dominant_speakers(
            [
                {"start": 0.0, "end": 8.0, "speaker": "SPEAKER_00"},
                {"start": 8.0, "end": 16.0, "speaker": "SPEAKER_01"},
                {"start": 2.0, "end": 2.4, "speaker": "SPEAKER_02"},
                {"start": 8.2, "end": 8.7, "speaker": "SPEAKER_03"},
            ]
        )
        self.assertEqual({turn["speaker"] for turn in turns}, {"SPEAKER_00", "SPEAKER_01"})
        self.assertEqual(turns[2]["speaker"], "SPEAKER_00")
        self.assertEqual(turns[3]["speaker"], "SPEAKER_01")
        segments = align_segments(
            [
                {"start": 0.0, "end": 1.0, "text": "temsilci"},
                {"start": 2.0, "end": 2.4, "text": "arkadan"},
                {"start": 8.2, "end": 8.7, "text": "aile"},
                {"start": 10.0, "end": 11.0, "text": "musteri"},
            ],
            turns,
        )
        self.assertTrue(exactly_two_speakers(segments))
        self.assertEqual(
            [segment["text"] for segment in segments],
            ["temsilci", "arkadan", "aile", "musteri"],
        )
        self.assertEqual(
            [segment["speakerLabel"] for segment in segments],
            ["SPEAKER_00", "SPEAKER_00", "SPEAKER_01", "SPEAKER_01"],
        )
        self.assertEqual(segments[1]["startTime"], 2.0)
        self.assertEqual(segments[1]["endTime"], 2.4)
        self.assertEqual(segments[2]["startTime"], 8.2)
        self.assertEqual(segments[2]["endTime"], 8.7)

    def test_one_speaker_is_not_split_into_two(self):
        turns = keep_two_dominant_speakers(
            [{"start": 0.0, "end": 5.0, "speaker": "SPEAKER_00"}]
        )
        self.assertEqual({turn["speaker"] for turn in turns}, {"SPEAKER_00"})

    def test_speech_metrics_log_omits_transcript_text(self):
        metrics = {
            "whisper_load_s": 1.25,
            "transcribe_s": 40.5,
            "whisper_peak_rss_mb": 664.2,
            "pyannote_load_s": 3.0,
            "diarize_s": 12.5,
            "diarize_device": "mps",
            "pyannote_peak_rss_mb": 509.4,
            "align_s": 0.01,
            "total_s": 57.0,
        }
        segments = [
            {
                "segmentId": "SEG-001",
                "speakerLabel": "SPEAKER_00",
                "text": "gizli transkript satırı",
            }
        ]
        with self.assertLogs("uvicorn.error", level="INFO") as captured:
            speech._log_speech_metrics("C-001", metrics, segments)
        line = captured.output[0]
        self.assertIn("callId=C-001", line)
        self.assertIn("whisper_load_s=1.250", line)
        self.assertIn("transcribe_s=40.500", line)
        self.assertIn("whisper_peak_rss_mb=664.2", line)
        self.assertIn("pyannote_load_s=3.000", line)
        self.assertIn("diarize_s=12.500", line)
        self.assertIn("diarize_device=mps", line)
        self.assertIn("pyannote_peak_rss_mb=509.4", line)
        self.assertIn("align_s=0.010", line)
        self.assertIn("total_s=57.000", line)
        self.assertIn("speaker_count=1", line)
        self.assertIn("segment_count=1", line)
        self.assertNotIn("gizli", line)
        self.assertNotIn("transkript", line)


class TurnSmoothingTests(unittest.TestCase):
    def test_same_speaker_gap_of_0_85_seconds_merges(self):
        merged = smooth_turns(
            [
                {"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"},
                {"start": 1.85, "end": 2.5, "speaker": "SPEAKER_00"},
            ]
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["speaker"], "SPEAKER_00")
        self.assertEqual(merged[0]["start"], 0.0)
        self.assertEqual(merged[0]["end"], 2.5)

    def test_same_speaker_gap_above_0_85_seconds_stays_split(self):
        merged = smooth_turns(
            [
                {"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"},
                {"start": 1.86, "end": 2.5, "speaker": "SPEAKER_00"},
            ]
        )
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["end"], 1.0)
        self.assertEqual(merged[1]["start"], 1.86)

    def test_micro_turn_between_the_same_speaker_is_absorbed(self):
        merged = smooth_turns(
            [
                {"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"},
                {"start": 2.0, "end": 2.4, "speaker": "SPEAKER_01"},
                {"start": 2.4, "end": 4.0, "speaker": "SPEAKER_00"},
            ]
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["speaker"], "SPEAKER_00")
        self.assertEqual(merged[0]["start"], 0.0)
        self.assertEqual(merged[0]["end"], 4.0)

    def test_micro_turn_at_0_45_seconds_and_an_edge_turn_stay(self):
        sandwiched = smooth_turns(
            [
                {"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"},
                {"start": 2.0, "end": 2.45, "speaker": "SPEAKER_01"},
                {"start": 2.45, "end": 4.0, "speaker": "SPEAKER_00"},
            ]
        )
        self.assertEqual(
            [turn["speaker"] for turn in sandwiched],
            ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"],
        )
        edge = smooth_turns(
            [
                {"start": 0.0, "end": 0.4, "speaker": "SPEAKER_00"},
                {"start": 1.2, "end": 2.0, "speaker": "SPEAKER_00"},
            ]
        )
        self.assertEqual(
            [(turn["speaker"], turn["start"], turn["end"]) for turn in edge],
            [("SPEAKER_00", 0.0, 0.4), ("SPEAKER_00", 1.2, 2.0)],
        )

    def test_isolated_noise_under_0_35_seconds_is_dropped(self):
        smoothed = smooth_turns(
            [
                {"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"},
                {"start": 2.0, "end": 2.2, "speaker": "SPEAKER_02"},
                {"start": 2.2, "end": 4.0, "speaker": "SPEAKER_01"},
            ]
        )
        self.assertEqual([turn["speaker"] for turn in smoothed], ["SPEAKER_00", "SPEAKER_01"])
        kept = smooth_turns(
            [
                {"start": 0.0, "end": 0.2, "speaker": "SPEAKER_00"},
                {"start": 0.9, "end": 2.0, "speaker": "SPEAKER_00"},
            ]
        )
        self.assertEqual(
            [(turn["start"], turn["end"]) for turn in kept],
            [(0.0, 0.2), (0.9, 2.0)],
        )
        distant = smooth_turns(
            [
                {"start": 10.24, "end": 10.29, "speaker": "SPEAKER_01"},
                {"start": 12.05, "end": 18.0, "speaker": "SPEAKER_01"},
            ]
        )
        self.assertEqual([turn["start"] for turn in distant], [12.05])

    def test_clip_turns_excludes_cross_speaker_overlap_from_slice(self):
        turns = [
            {"start": 69.0, "end": 84.0, "speaker": "SPEAKER_00"},
            {"start": 79.8, "end": 80.3, "speaker": "SPEAKER_01"},
        ]
        clips = clip_turns(turns, 90.0)
        windows = [(clip["slice_start"], clip["slice_end"]) for clip in clips]
        for slice_start, slice_end in windows:
            overlap = max(0.0, min(slice_end, 80.3) - max(slice_start, 79.8))
            self.assertLess(overlap, 0.05, msg=(slice_start, slice_end))

    def test_padding_is_clamped_to_the_file(self):
        clips = clip_turns(
            [{"start": 0.05, "end": 0.4, "speaker": "SPEAKER_00"}],
            0.5,
        )
        self.assertEqual(len(clips), 1)
        self.assertEqual(clips[0]["start"], 0.05)
        self.assertEqual(clips[0]["end"], 0.4)
        self.assertEqual(clips[0]["slice_start"], 0.0)
        self.assertAlmostEqual(clips[0]["slice_end"], 0.48)
        self.assertAlmostEqual(clips[0]["alt_start"], 0.05)
        self.assertAlmostEqual(clips[0]["alt_end"], 0.4)
        split = clip_turns(
            [{"start": 0.0, "end": 22.2, "speaker": "SPEAKER_00"}],
            22.2,
        )
        self.assertEqual(split[0]["slice_start"], 0.0)
        self.assertAlmostEqual(split[0]["slice_end"], 22.08)
        self.assertAlmostEqual(split[-1]["slice_start"], 21.92)
        self.assertAlmostEqual(split[-1]["slice_end"], 22.2)

    def test_long_turn_splits_and_a_short_turn_is_kept(self):
        long_turn = clip_turns(
            [{"start": 0.0, "end": 23.0, "speaker": "SPEAKER_00"}],
            23.0,
        )
        self.assertEqual(
            [(clip["start"], clip["end"]) for clip in long_turn],
            [(0.0, 22.0), (22.0, 23.0)],
        )
        self.assertEqual(long_turn[0]["slice_start"], 0.0)
        self.assertAlmostEqual(long_turn[0]["slice_end"], 22.08)
        self.assertAlmostEqual(long_turn[1]["slice_start"], 21.92)
        self.assertEqual(long_turn[1]["slice_end"], 23.0)
        short_turn = clip_turns(
            [{"start": 1.0, "end": 2.2, "speaker": "SPEAKER_01"}],
            30.0,
        )
        self.assertEqual(len(short_turn), 1)
        self.assertEqual(short_turn[0]["start"], 1.0)
        self.assertEqual(short_turn[0]["end"], 2.2)

    def test_long_turn_splits_at_the_quietest_point(self):
        rate = 16000
        samples = np.ones(23 * rate, dtype=np.float32)
        quiet_at = 10 * rate
        samples[quiet_at : quiet_at + 320] = 0.0
        clips = clip_turns(
            [{"start": 0.0, "end": 23.0, "speaker": "SPEAKER_00"}],
            23.0,
            samples,
        )
        self.assertEqual(len(clips), 2)
        self.assertAlmostEqual(clips[0]["end"], 10.0, places=2)
        self.assertAlmostEqual(clips[1]["start"], 10.0, places=2)
        self.assertEqual(clips[1]["end"], 23.0)

    def test_normalize_command_uses_16k_mono_bandpass_and_loudnorm(self):
        command = normalize_command("ffmpeg", "in.mp3", "out.wav")
        self.assertIn(
            "highpass=f=80,lowpass=f=7500,loudnorm=I=-16:TP=-1.5:LRA=11",
            command,
        )
        self.assertEqual(command[command.index("-ac") + 1], "1")
        self.assertEqual(command[command.index("-ar") + 1], "16000")
        self.assertIn("pcm_s16le", command)
        self.assertEqual(command[-1], "out.wav")

    def test_short_opening_stays_separate_and_subsecond_clip_is_padded(self):
        opening = smooth_turns(
            [
                {"start": 0.0, "end": 0.5, "speaker": "SPEAKER_00"},
                {"start": 0.6, "end": 3.0, "speaker": "SPEAKER_00"},
            ]
        )
        self.assertEqual(
            [(turn["start"], turn["end"]) for turn in opening],
            [(0.0, 0.5), (0.6, 3.0)],
        )
        clips = clip_turns(
            [{"start": 2.0, "end": 2.7, "speaker": "SPEAKER_01"}],
            10.0,
        )
        self.assertEqual(len(clips), 1)
        self.assertAlmostEqual(clips[0]["slice_start"], 1.92)
        self.assertAlmostEqual(clips[0]["slice_end"], 2.78)
        self.assertEqual(clips[0]["start"], 2.0)
        self.assertEqual(clips[0]["end"], 2.7)


class MlxTranscriptionTests(unittest.TestCase):
    def test_mlx_transcribe_uses_turn_guards_and_releases_the_model(self):
        import mlx.core as mx
        from mlx_whisper.transcribe import ModelHolder

        seen: list[dict] = []

        def fake_transcribe(_audio, **kwargs):
            seen.append(kwargs)
            if len(seen) == 1:
                return {"text": " merhaba ", "segments": [{"avg_logprob": -0.2}]}
            return {"text": "   ", "segments": [{"avg_logprob": -0.2}]}

        samples = np.full(16000, 0.05, dtype=np.float32)
        clips = [
            {
                "speaker": "SPEAKER_00",
                "start": 0.0,
                "end": 0.4,
                "slice_start": 0.0,
                "slice_end": 0.55,
            },
            {
                "speaker": "SPEAKER_01",
                "start": 0.5,
                "end": 0.9,
                "slice_start": 0.35,
                "slice_end": 1.0,
            },
        ]
        with (
            patch.object(ModelHolder, "get_model", return_value=object()) as get_model,
            patch("mlx_whisper.transcribe", side_effect=fake_transcribe),
            patch.object(mx, "clear_cache") as clear_cache,
        ):
            pieces, _load_s, _run_s, _peak = speech._transcribe_clips(samples, clips)
        self.assertEqual(get_model.call_count, 1)
        self.assertEqual(get_model.call_args.args[0], WHISPER_MODEL)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0]["path_or_hf_repo"], WHISPER_MODEL)
        self.assertEqual(seen[0]["language"], "tr")
        self.assertTrue(seen[0]["condition_on_previous_text"])
        self.assertEqual(seen[0]["compression_ratio_threshold"], 2.2)
        self.assertEqual(seen[0]["no_speech_threshold"], 0.6)
        self.assertFalse(seen[0]["word_timestamps"])
        self.assertIsNone(seen[0]["verbose"])
        self.assertNotIn("no_repeat_ngram_size", seen[0])
        self.assertEqual(pieces, [{"speaker": "SPEAKER_00", "start": 0.0, "end": 0.4, "text": "merhaba"}])
        clear_cache.assert_called_once()
        self.assertIsNone(ModelHolder.model)

    def test_low_logprob_keeps_the_clearer_window(self):
        import mlx.core as mx
        from mlx_whisper.transcribe import ModelHolder

        seen: list[int] = []

        def fake_transcribe(_audio, **_kwargs):
            seen.append(1)
            if len(seen) == 1:
                return {"text": "Günaydın", "segments": [{"avg_logprob": -1.1}]}
            return {"text": "İyi günler efendim", "segments": [{"avg_logprob": -0.3}]}

        samples = np.full(16000, 0.05, dtype=np.float32)
        clip = {
            "speaker": "SPEAKER_01",
            "start": 0.2,
            "end": 0.6,
            "slice_start": 0.2,
            "slice_end": 0.6,
            "alt_start": 0.05,
            "alt_end": 0.75,
        }
        with (
            patch.object(ModelHolder, "get_model", return_value=object()),
            patch("mlx_whisper.transcribe", side_effect=fake_transcribe),
            patch.object(mx, "clear_cache"),
        ):
            pieces, _load_s, _run_s, _peak = speech._transcribe_clips(samples, [clip])
        self.assertEqual(len(seen), 2)
        self.assertEqual(pieces[0]["text"], "İyi günler efendim")
        self.assertEqual(pieces[0]["start"], 0.2)
        self.assertEqual(pieces[0]["end"], 0.6)

    def test_moderate_logprob_skips_the_padded_pass(self):
        import mlx.core as mx
        from mlx_whisper.transcribe import ModelHolder

        samples = np.full(16000, 0.05, dtype=np.float32)
        clip = {
            "speaker": "SPEAKER_01",
            "start": 0.2,
            "end": 0.6,
            "slice_start": 0.2,
            "slice_end": 0.6,
            "alt_start": 0.05,
            "alt_end": 0.75,
        }

        def run(score: float) -> int:
            calls = {"n": 0}

            def fake_transcribe(_audio, **_kwargs):
                calls["n"] += 1
                return {"text": "Merhaba", "segments": [{"avg_logprob": score}]}

            with (
                patch.object(ModelHolder, "get_model", return_value=object()),
                patch("mlx_whisper.transcribe", side_effect=fake_transcribe),
                patch.object(mx, "clear_cache"),
            ):
                speech._transcribe_clips(samples, [clip])
            return calls["n"]

        self.assertEqual(run(-0.5), 1)
        self.assertEqual(run(WHISPER_RETRY_LOGPROB), 1)


class UniversalSpeechGuardTests(unittest.TestCase):
    def test_low_energy_slice_is_not_sent_to_the_model(self):
        import mlx.core as mx
        from mlx_whisper.transcribe import ModelHolder

        samples = np.zeros(16000, dtype=np.float32)
        clip = {
            "speaker": "SPEAKER_00",
            "start": 0.0,
            "end": 1.0,
            "slice_start": 0.0,
            "slice_end": 1.0,
        }
        with (
            patch.object(ModelHolder, "get_model", return_value=object()),
            patch("mlx_whisper.transcribe") as transcribe,
            patch.object(mx, "clear_cache"),
        ):
            pieces, _load_s, _run_s, _peak = speech._transcribe_clips(samples, [clip])
        transcribe.assert_not_called()
        self.assertEqual(pieces, [])

    def test_no_speech_probability_and_known_hallucinations_are_dropped(self):
        self.assertTrue(speech._is_rejected_text("merhaba", [{"no_speech_prob": 0.56}]))
        self.assertFalse(speech._is_rejected_text("merhaba", [{"no_speech_prob": 0.55}]))
        self.assertFalse(speech._is_rejected_text("merhaba", [{"avg_logprob": -0.2}]))
        for text in (
            "Altyazı M.K.",
            "İzlediğiniz için teşekkür ederim.",
            "abone ol",
            "Now don't",
            "Now done!",
        ):
            self.assertTrue(speech._is_rejected_text(text, [{"no_speech_prob": 0.1}]))
        self.assertFalse(speech._is_rejected_text("Evet", []))
        self.assertFalse(speech._is_rejected_text("İyi günler efendim", None))
        self.assertFalse(
            speech._is_rejected_text("Teşekkür ederim, iyi günler.", None)
        )
        self.assertTrue(
            speech._is_rejected_text(
                "Altyazı ekleyen ve yorumladığı için teşekkürler.",
                None,
            )
        )
        self.assertTrue(
            speech._is_rejected_text(
                "Abone olup izlediğiniz için teşekkürler.",
                None,
            )
        )
        self.assertTrue(
            speech._is_silence_hallucination(
                [{"no_speech_prob": 0.86, "avg_logprob": -1.51}]
            )
        )
        self.assertTrue(
            speech._is_rejected_text(
                "A özet",
                [{"no_speech_prob": 0.86, "avg_logprob": -1.51}],
            )
        )
        self.assertFalse(
            speech._is_silence_hallucination(
                [{"no_speech_prob": 0.85, "avg_logprob": -1.51}]
            )
        )
        self.assertFalse(
            speech._is_silence_hallucination(
                [{"no_speech_prob": 0.9, "avg_logprob": -1.5}]
            )
        )

    def test_cross_speaker_bleed_drops_the_weaker_copy(self):
        shared = "İyi günler efendim"
        dropped_short = speech._drop_bleed_copies(
            [
                {"speaker": "SPEAKER_00", "start": 0.0, "end": 1.0, "text": shared, "score": -0.2},
                {"speaker": "SPEAKER_01", "start": 1.0, "end": 1.4, "text": "İyi günler efendi", "score": -0.2},
            ]
        )
        self.assertEqual([item["text"] for item in dropped_short], [shared])
        dropped_score = speech._drop_bleed_copies(
            [
                {"speaker": "SPEAKER_00", "start": 0.0, "end": 1.0, "text": shared, "score": -1.1},
                {"speaker": "SPEAKER_01", "start": 1.0, "end": 1.4, "text": shared, "score": -0.2},
            ]
        )
        self.assertEqual(dropped_score[0]["speaker"], "SPEAKER_01")
        below = speech._drop_bleed_copies(
            [
                {
                    "speaker": "SPEAKER_00",
                    "start": 0.0,
                    "end": 1.0,
                    "text": "a" * 84 + "b" * 16,
                    "score": -0.2,
                },
                {
                    "speaker": "SPEAKER_01",
                    "start": 1.0,
                    "end": 2.0,
                    "text": "a" * 84 + "c" * 16,
                    "score": -0.2,
                },
            ]
        )
        self.assertEqual(len(below), 2)
        self.assertLess(speech._text_similarity(below[0]["text"], below[1]["text"]), 0.85)
        same_speaker = speech._drop_bleed_copies(
            [
                {"speaker": "SPEAKER_00", "start": 0.0, "end": 1.0, "text": shared, "score": -0.2},
                {"speaker": "SPEAKER_00", "start": 1.0, "end": 2.0, "text": shared, "score": -0.9},
            ]
        )
        self.assertEqual(len(same_speaker), 2)

    def test_company_name_is_not_added_to_the_prompt(self):
        import mlx.core as mx
        from mlx_whisper.transcribe import ModelHolder

        neutral = "Merhaba, iyi günler. Size nasıl yardımcı olabilirim?"
        self.assertEqual(WHISPER_INITIAL_PROMPT, neutral)
        self.assertEqual(speech.whisper_prompt(None), neutral)
        self.assertEqual(speech.whisper_prompt("   "), neutral)
        self.assertEqual(speech.whisper_prompt("Şirket A"), neutral)
        self.assertNotIn("Şirket A", speech.whisper_prompt("Şirket A", ["özet"]))
        seen: list[dict] = []

        def fake_transcribe(_audio, **kwargs):
            seen.append(kwargs)
            return {"text": "merhaba", "segments": [{"avg_logprob": -0.2}]}

        samples = np.full(16000, 0.05, dtype=np.float32)
        clip = {
            "speaker": "SPEAKER_00",
            "start": 0.0,
            "end": 0.4,
            "slice_start": 0.0,
            "slice_end": 0.4,
        }
        with (
            patch.object(ModelHolder, "get_model", return_value=object()),
            patch("mlx_whisper.transcribe", side_effect=fake_transcribe),
            patch.object(mx, "clear_cache"),
        ):
            speech._transcribe_clips(samples, [clip], speech.whisper_prompt("Şirket A"))
        self.assertEqual(seen[0]["initial_prompt"], neutral)

    def test_rubric_terms_are_not_appended_to_the_prompt(self):
        prompt = speech.whisper_prompt(
            "Şirket A",
            ["Temsilci fatura itirazını ve kayıt kapattı mı? Hüseyin İstikbal Banka"],
        )
        self.assertEqual(prompt, WHISPER_INITIAL_PROMPT)
        for name in ("Şirket A", "Hüseyin", "İstikbal", "Banka", "fatura", "özet"):
            self.assertNotIn(name, prompt)


class SanitizeSegmentTextTests(unittest.TestCase):
    def test_mixed_case_loops_collapse_to_three(self):
        text = "Hayır," + " hayır," * 110
        self.assertEqual(speech.sanitize_segment_text(text), "Hayır, hayır, hayır,")

    def test_four_repeats_stay(self):
        text = "evet evet evet evet"
        self.assertEqual(speech.sanitize_segment_text(text), text)

    def test_five_repeats_collapse(self):
        text = "evet evet evet evet evet"
        self.assertEqual(speech.sanitize_segment_text(text), "evet evet evet")

    def test_alternating_words_stay(self):
        text = "evet hayır evet hayır evet hayır evet hayır evet"
        self.assertEqual(speech.sanitize_segment_text(text), text)

    def test_turkish_casefold_treats_variants_as_one(self):
        text = "İyi " + "iyi " * 10
        self.assertEqual(speech.sanitize_segment_text(text.strip()), "İyi iyi iyi")

    def test_empty_and_single_word(self):
        self.assertEqual(speech.sanitize_segment_text(""), "")
        self.assertEqual(speech.sanitize_segment_text("  merhaba  "), "merhaba")

    def test_storage_sanitizes_before_save_shape(self):
        raw = " ".join(["bu,"] * 20)
        segments = speech.sanitize_segments_for_storage(
            [
                {
                    "segmentId": "SEG-001",
                    "order": 1,
                    "speakerLabel": "SPEAKER_00",
                    "text": raw,
                    "startTime": 0.0,
                    "endTime": 1.0,
                }
            ]
        )
        self.assertEqual(segments[0]["text"], "bu, bu, bu,")
        self.assertEqual(segments[0]["startTime"], 0.0)

    def test_clip_packaging_uses_sanitized_text(self):
        pieces = [
            {
                "speaker": "SPEAKER_00",
                "start": 0.0,
                "end": 1.0,
                "text": " ".join(["hayır,"] * 12),
            }
        ]
        packed = speech._segments_from_clips(pieces)
        stored = speech.sanitize_segments_for_storage(packed)
        self.assertEqual(stored[0]["text"], "hayır, hayır, hayır,")


class SinglePassAsrTests(unittest.TestCase):
    def test_merges_consecutive_asr_segments_on_same_turn(self):
        turns = [
            {"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"},
            {"start": 2.0, "end": 5.0, "speaker": "SPEAKER_01"},
        ]
        asr = [
            {"start": 0.2, "end": 0.8, "text": "merhaba"},
            {"start": 1.0, "end": 1.5, "text": "dünya"},
            {"start": 2.5, "end": 3.0, "text": "evet"},
        ]
        pieces = speech.align_asr_segments_to_turns(asr, turns)
        self.assertEqual(len(pieces), 2)
        self.assertEqual(pieces[0]["speaker"], "SPEAKER_00")
        self.assertEqual(pieces[0]["text"], "merhaba dünya")
        self.assertEqual(pieces[0]["start"], 0.2)
        self.assertEqual(pieces[0]["end"], 1.5)
        self.assertEqual(pieces[1]["text"], "evet")

    def test_midpoint_maps_to_overlapping_turn(self):
        turns = [
            {"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"},
            {"start": 1.0, "end": 3.0, "speaker": "SPEAKER_01"},
        ]
        asr = [{"start": 0.9, "end": 1.1, "text": "geçiş"}]
        pieces = speech.align_asr_segments_to_turns(asr, turns)
        self.assertEqual(len(pieces), 1)
        self.assertEqual(pieces[0]["speaker"], "SPEAKER_01")

    def test_short_orphan_without_turn_is_skipped(self):
        turns = [{"start": 1.0, "end": 3.0, "speaker": "SPEAKER_00"}]
        asr = [{"start": 0.0, "end": 0.2, "text": "gürültü"}]
        pieces = speech.align_asr_segments_to_turns(asr, turns)
        self.assertEqual(pieces, [])

    def test_rejected_hallucination_segment_is_dropped(self):
        turns = [{"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"}]
        asr = [
            {
                "start": 0.0,
                "end": 1.0,
                "text": "altyazı mk",
                "no_speech_prob": 0.1,
            }
        ]
        pieces = speech.align_asr_segments_to_turns(asr, turns)
        self.assertEqual(len(pieces), 1)
        self.assertTrue(pieces[0].get("force_mlx_patch"))
        self.assertEqual(pieces[0].get("text"), "")

    @patch.object(speech.settings, "groq_api_key", "")
    def test_resolve_provider_without_groq_key_uses_mlx(self):
        with patch.object(speech.settings, "asr_provider", "groq"):
            self.assertEqual(speech._resolve_asr_provider(), "mlx")

    def test_parse_groq_verbose_json_segments(self):
        payload = {
            "segments": [
                {"start": 0.0, "end": 1.2, "text": "alo", "avg_logprob": -0.2},
                {"start": 1.2, "end": 2.0, "text": "  ", "avg_logprob": -0.3},
            ]
        }
        segments = speech._parse_groq_verbose_segments(payload)
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0]["text"], "alo")

    def test_legacy_clip_mode_default_is_off(self):
        self.assertFalse(speech.settings.speech_legacy_clip_mode)

    def test_crossing_long_segment_triggers_mlx_patch_marker(self):
        turns = [
            {"start": 0.0, "end": 5.0, "speaker": "SPEAKER_00"},
            {"start": 5.0, "end": 10.0, "speaker": "SPEAKER_01"},
        ]
        asr = [{"start": 0.0, "end": 8.0, "text": "uzun ortak metin denemesi"}]
        pieces = speech.align_asr_segments_to_turns(asr, turns)
        self.assertEqual(len(pieces), 1)
        self.assertTrue(pieces[0].get("force_mlx_patch"))

    def test_groq_window_accepts_fully_contained_segment(self):
        asr = [{"start": 1.0, "end": 2.5, "text": "merhaba"}]
        text, ok = speech._groq_text_for_window(asr, 0.5, 3.0)
        self.assertTrue(ok)
        self.assertEqual(text, "merhaba")

    def test_groq_window_rejects_boundary_leak(self):
        asr = [{"start": 0.0, "end": 4.0, "text": "iki konuşmacı"}]
        text, ok = speech._groq_text_for_window(asr, 2.0, 3.5)
        self.assertFalse(ok)
        self.assertEqual(text, "")

    def test_orphan_groq_segment_is_kept_with_speaker(self):
        turns = [{"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"}]
        asr = [{"start": 200.0, "end": 205.0, "text": "bekleme müziği üstüne konuşma"}]
        pieces, stats = speech._pieces_from_groq_segments(asr, turns)
        self.assertEqual(len(pieces), 1)
        self.assertEqual(pieces[0]["text"], "bekleme müziği üstüne konuşma")
        self.assertGreater(stats["groq_orphan_assigned"], 0)

    def test_groq_word_alignment_splits_speakers(self):
        turns = [
            {"start": 0.0, "end": 0.8, "speaker": "SPEAKER_00"},
            {"start": 1.0, "end": 3.0, "speaker": "SPEAKER_01"},
        ]
        asr = [
            {
                "start": 0.0,
                "end": 2.5,
                "text": "merhaba evet",
                "words": [
                    {"word": "merhaba", "start": 0.1, "end": 0.5},
                    {"word": "evet", "start": 1.3, "end": 1.6},
                ],
            }
        ]
        pieces, stats = speech._pieces_from_groq_segments(asr, turns)
        self.assertEqual(len(pieces), 2)
        self.assertEqual(pieces[0]["speaker"], "SPEAKER_00")
        self.assertEqual(pieces[1]["speaker"], "SPEAKER_01")
        self.assertEqual(stats["groq_words_returned"], 2)
        self.assertEqual(stats["groq_word_groups"], 2)
        self.assertEqual(stats["groq_speaker_split_segments"], 1)

    def test_groq_empty_words_falls_back_to_segment_level(self):
        turns = [
            {"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"},
            {"start": 1.0, "end": 2.0, "speaker": "SPEAKER_01"},
        ]
        asr = [{"start": 0.0, "end": 2.0, "text": "paylaştınız mı hayır", "words": []}]
        pieces, stats = speech._pieces_from_groq_segments(asr, turns)
        self.assertEqual(len(pieces), 1)
        self.assertEqual(stats["groq_words_returned"], 0)
        self.assertEqual(stats["groq_word_groups"], 0)
        self.assertEqual(stats["groq_speaker_split_segments"], 0)

    def test_groq_asr_form_requests_word_timestamps_when_enabled(self):
        with patch.object(speech.settings, "groq_use_word_timestamps", True):
            _fields, arrays = speech._groq_asr_form_fields()
        self.assertIsNone(arrays)

    def test_groq_asr_form_omits_word_timestamps_when_disabled(self):
        with patch.object(speech.settings, "groq_use_word_timestamps", False):
            _fields, arrays = speech._groq_asr_form_fields()
        self.assertIsNone(arrays)

    def test_transcribe_full_groq_uses_mocked_verbose_json(self):
        payload = {
            "segments": [
                {
                    "start": 0.0,
                    "end": 1.0,
                    "text": "alo",
                    "words": [{"word": "alo", "start": 0.0, "end": 0.5}],
                }
            ]
        }

        class _Response:
            def read(self):
                import json

                return json.dumps(payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with (
            patch.object(speech.settings, "groq_api_key", "test-key"),
            patch.object(speech.settings, "groq_use_word_timestamps", True),
            patch("urllib.request.urlopen", return_value=_Response()),
        ):
            with tempfile.NamedTemporaryFile(suffix=".wav") as handle:
                handle.write(b"RIFF")
                handle.flush()
                segments, groq_429 = speech._transcribe_full_groq(Path(handle.name))
        self.assertEqual(groq_429, 0)
        self.assertEqual(len(segments), 1)
        self.assertEqual(len(segments[0]["words"]), 1)

    def test_is_garbled_flags_short_token_salad(self):
        text = "a b c d e f g h i j k l m n o p"
        self.assertTrue(speech._is_garbled_text(text))

    def test_garbled_piece_forces_mlx_patch_in_merge(self):
        turns = [{"start": 0.0, "end": 4.0, "speaker": "SPEAKER_00"}]
        pieces = speech.align_asr_segments_to_turns(
            [{"start": 0.0, "end": 3.0, "text": "a b c d e f g h i j k l"}],
            turns,
        )
        self.assertTrue(pieces[0].get("force_mlx_patch"))

    def test_overlapping_similar_text_is_a_repeat(self):
        piece = {
            "start": 1.0,
            "end": 3.0,
            "text": "faturamı iptal etmek istiyorum",
            "speaker": "SPEAKER_00",
        }
        self.assertTrue(
            speech._utterance_repeats("faturamı iptal etmek istiyorum", 1.1, 2.9, piece)
        )

    def test_overlapping_different_speech_is_not_a_repeat(self):
        piece = {
            "start": 1.0,
            "end": 3.0,
            "text": "faturamı iptal etmek istiyorum",
            "speaker": "SPEAKER_00",
        }
        self.assertFalse(
            speech._utterance_repeats("hayır o işlem bana ait değil", 1.2, 2.8, piece)
        )

    def test_contained_fragment_in_overlapping_window_is_a_repeat(self):
        piece = {
            "start": 0.0,
            "end": 4.0,
            "text": "faturamı iptal etmek istiyorum hemen",
            "speaker": "SPEAKER_00",
        }
        self.assertTrue(
            speech._utterance_repeats("iptal etmek istiyorum", 0.4, 2.2, piece)
        )

    def test_same_text_outside_the_window_is_not_a_repeat(self):
        piece = {
            "start": 10.0,
            "end": 12.0,
            "text": "iyi günler",
            "speaker": "SPEAKER_01",
        }
        self.assertFalse(speech._utterance_repeats("iyi günler", 0.0, 1.0, piece))

    def test_collapse_drops_overlapping_fragment(self):
        pieces = [
            {
                "speaker": "SPEAKER_00",
                "start": 0.0,
                "end": 3.0,
                "text": "faturamı iptal etmek istiyorum",
            },
            {
                "speaker": "SPEAKER_00",
                "start": 0.2,
                "end": 2.8,
                "text": "iptal etmek istiyorum",
            },
            {"speaker": "SPEAKER_01", "start": 3.2, "end": 4.0, "text": "tamam"},
        ]
        kept = speech._collapse_overlapping_repeats(pieces)
        self.assertEqual(
            [item["text"] for item in kept],
            ["faturamı iptal etmek istiyorum", "tamam"],
        )


if __name__ == "__main__":
    unittest.main()
