import time
import unittest
from unittest.mock import MagicMock, patch

from google.api_core.exceptions import ResourceExhausted

from repositories import reviewers as reviewers_module


class ReviewerLookupTests(unittest.TestCase):
    def setUp(self) -> None:
        reviewers_module.clear_reviewer_cache()

    def tearDown(self) -> None:
        reviewers_module.clear_reviewer_cache()

    @patch.object(reviewers_module, "_lookup_reviewer_firestore")
    def test_cache_avoids_repeat_lookup(self, lookup: MagicMock) -> None:
        lookup.return_value = {
            "uid": "u1",
            "email": "a@b.c",
            "companyId": "c1",
            "companyName": "Co",
        }
        first = reviewers_module.find_reviewer_by_uid("u1")
        second = reviewers_module.find_reviewer_by_uid("u1")
        self.assertEqual(first, second)
        lookup.assert_called_once()

    @patch.object(reviewers_module, "_lookup_reviewer_firestore")
    def test_quota_uses_stale_cache(self, lookup: MagicMock) -> None:
        reviewers_module._cache["u1"] = (
            time.monotonic() - reviewers_module._CACHE_TTL_SEC - 1,
            {
                "uid": "u1",
                "email": "a@b.c",
                "companyId": "c1",
                "companyName": "Co",
            },
        )
        lookup.side_effect = ResourceExhausted("Quota exceeded.")
        got = reviewers_module.find_reviewer_by_uid("u1")
        self.assertEqual(got["companyId"], "c1")
        lookup.assert_called_once()

    @patch.object(reviewers_module, "_lookup_reviewer_firestore")
    def test_quota_without_cache_raises(self, lookup: MagicMock) -> None:
        lookup.side_effect = ResourceExhausted("Quota exceeded.")
        with self.assertRaises(ResourceExhausted):
            reviewers_module.find_reviewer_by_uid("u1")


if __name__ == "__main__":
    unittest.main()