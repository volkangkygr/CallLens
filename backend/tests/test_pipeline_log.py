import logging
import unittest
from unittest.mock import patch

from core.access_log import QuietPollingAccessFilter

from core.pipeline_log import format_duration_s, log_call_upload, log_stage


class PipelineLogFormatTests(unittest.TestCase):
    def test_format_duration_s(self):
        self.assertEqual(format_duration_s(7400), "7.4s")
        self.assertEqual(format_duration_s(70300), "70.3s")
        self.assertEqual(format_duration_s(500), "0.5s")

    def test_log_stage_includes_time_duration_and_ms(self):
        logged: list[str] = []

        def capture(message: str) -> None:
            logged.append(message)

        with patch("core.pipeline_log.logger.info", side_effect=capture):
            with patch("core.pipeline_log._local_time_prefix", return_value="[12:34:56]"):
                log_stage("C-001", "speech", event="end", duration_ms=7400)
        self.assertEqual(len(logged), 1)
        line = logged[0]
        self.assertTrue(line.startswith("[12:34:56] "))
        self.assertIn("durationMs=7400", line)
        self.assertIn("duration=7.4s", line)

    def test_log_stage_completed_total_e2e(self):
        logged: list[str] = []

        def capture(message: str) -> None:
            logged.append(message)

        with patch("core.pipeline_log.logger.info", side_effect=capture):
            with patch("core.pipeline_log._local_time_prefix", return_value="[10:00:00]"):
                log_stage(
                    "C-002",
                    "completed",
                    event="end",
                    task_id="t1",
                    duration_ms=1200,
                    total_e2e_s=95.25,
                )
        line = logged[0]
        self.assertIn("stage=completed", line)
        self.assertIn("total_e2e=95.2s", line)

    def test_log_call_upload_batch(self):
        logged: list[str] = []

        def capture(message: str) -> None:
            logged.append(message)

        with patch("core.pipeline_log.logger.info", side_effect=capture):
            with patch("core.pipeline_log._local_time_prefix", return_value="[09:01:02]"):
                log_call_upload("C-003", batch=True)
        line = logged[0]
        self.assertIn("stage=upload", line)
        self.assertIn("via=batch", line)

    def test_access_filter_hides_summary_and_audio_200(self):
        quiet = QuietPollingAccessFilter()
        summary = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            "",
            0,
            '127.0.0.1 - "GET /api/calls/C-001/summary HTTP/1.1" 200 OK',
            (),
            None,
        )
        audio = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            "",
            0,
            '127.0.0.1 - "GET /api/calls/C-001/audio HTTP/1.1" 200',
            (),
            None,
        )
        error = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            "",
            0,
            '127.0.0.1 - "GET /api/calls/C-001/summary HTTP/1.1" 503',
            (),
            None,
        )
        post = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            "",
            0,
            '127.0.0.1 - "POST /api/calls/batch HTTP/1.1" 200',
            (),
            None,
        )
        self.assertFalse(quiet.filter(summary))
        self.assertFalse(quiet.filter(audio))
        self.assertTrue(quiet.filter(error))
        self.assertTrue(quiet.filter(post))


if __name__ == "__main__":
    unittest.main()