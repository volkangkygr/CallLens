import unittest

from workers.speech import (
    WHISPER_COMPUTE_TYPE,
    WHISPER_DEVICE,
    WHISPER_MODEL,
    align_segments,
    exactly_two_speakers,
)


class SpeechAlignmentTests(unittest.TestCase):
    def test_model_budget_stays_on_small_int8_cpu(self):
        self.assertEqual(WHISPER_MODEL, "small")
        self.assertEqual(WHISPER_COMPUTE_TYPE, "int8")
        self.assertEqual(WHISPER_DEVICE, "cpu")
        self.assertNotIn(WHISPER_MODEL, {"medium", "large", "large-v2", "large-v3"})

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

    def test_three_speakers_are_not_accepted(self):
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

    def test_piece_without_overlap_is_dropped(self):
        segments = align_segments(
            [{"start": 5.0, "end": 6.0, "text": "sessiz"}],
            [{"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"}],
        )
        self.assertEqual(segments, [])
        self.assertFalse(exactly_two_speakers(segments))


if __name__ == "__main__":
    unittest.main()
