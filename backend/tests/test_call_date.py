import unittest
from datetime import date, timedelta

from services.audio_files import UploadRejected
from services.calls import MSG_DATE_FUTURE, _parse_call_date


class ParseCallDateTests(unittest.TestCase):
    def test_rejects_future_date(self) -> None:
        future = (date.today() + timedelta(days=1)).isoformat()
        with self.assertRaises(UploadRejected) as ctx:
            _parse_call_date(future)
        self.assertEqual(str(ctx.exception), MSG_DATE_FUTURE)

    def test_accepts_today(self) -> None:
        today = date.today().isoformat()
        self.assertEqual(_parse_call_date(today), today)


if __name__ == "__main__":
    unittest.main()