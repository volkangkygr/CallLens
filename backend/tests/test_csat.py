import unittest

from services.csat_rules import (
    CsatRuleError,
    allow_vote_attempt,
    apply_vote,
    clean_comment,
    clean_stars,
    csat_log_fields,
    csat_mismatch,
    csat_reset_patch,
    csat_view,
    mismatch_update,
    role_update_preserves_csat,
    vote_state,
)
from services.review_rules import role_call_update


class MismatchTests(unittest.TestCase):
    def test_thresholds_include_the_stated_bounds(self):
        self.assertTrue(csat_mismatch(80, 2, 1))
        self.assertFalse(csat_mismatch(80, 3, 1))
        self.assertTrue(csat_mismatch(50, 4, 2))
        self.assertFalse(csat_mismatch(51, 4, 1))
        self.assertFalse(csat_mismatch(79, 2, 1))
        self.assertFalse(csat_mismatch(None, 1, 1))
        self.assertFalse(csat_mismatch(100, 1, 0))
        self.assertFalse(csat_mismatch(100, None, 3))

    def test_score_change_recomputes_the_flag(self):
        call = {"csatScore": 1.5, "csatCount": 2}
        self.assertTrue(mismatch_update(call, 90)["csatMismatchFlag"])
        self.assertFalse(mismatch_update(call, None)["csatMismatchFlag"])
        self.assertFalse(mismatch_update(None, 90)["csatMismatchFlag"])


class VoteTests(unittest.TestCase):
    def test_average_of_five_and_one_is_three(self):
        state = {"csatCount": 0, "csatSum": 0, "currentScore": 90}
        first = apply_vote(state, 5, None)
        self.assertEqual(first["csatScore"], 5)
        second = apply_vote(
            {"csatCount": first["csatCount"], "csatSum": first["csatSum"], "currentScore": 90},
            1,
            "kısa",
        )
        self.assertEqual(second["csatScore"], 3)
        self.assertEqual(second["csatCount"], 2)
        self.assertEqual(second["csatLastScore"], 1)
        self.assertEqual(second["csatLastComment"], "kısa")
        self.assertFalse(second["csatMismatchFlag"])

    def test_thirtieth_vote_is_kept_and_the_next_is_rejected(self):
        state = {"csatCount": 29, "csatSum": 116, "currentScore": 40}
        accepted = apply_vote(state, 5, None)
        self.assertEqual(accepted["csatCount"], 30)
        self.assertGreaterEqual(accepted["csatScore"], 4)
        self.assertTrue(accepted["csatMismatchFlag"])
        with self.assertRaises(CsatRuleError) as raised:
            apply_vote(
                {
                    "csatCount": accepted["csatCount"],
                    "csatSum": accepted["csatSum"],
                    "currentScore": 40,
                },
                5,
                None,
            )
        self.assertEqual(raised.exception.reason, "cap")

    def test_stars_and_comment_bounds(self):
        self.assertEqual(clean_stars(1), 1)
        self.assertEqual(clean_stars(5), 5)
        for value in (0, 6, True, 1.5, "5"):
            with self.assertRaises(CsatRuleError):
                clean_stars(value)
        self.assertIsNone(clean_comment(None))
        self.assertIsNone(clean_comment("   "))
        self.assertEqual(clean_comment("  nazik  "), "nazik")
        with self.assertRaises(CsatRuleError):
            clean_comment("a" * 201)
        with self.assertRaises(CsatRuleError):
            clean_comment(12)

    def test_missing_sum_is_rebuilt_from_the_stored_average(self):
        state = vote_state({"csatScore": 3, "csatCount": 2, "currentScore": 10})
        self.assertEqual(state["csatSum"], 6)
        voted = apply_vote(state, 3, None)
        self.assertEqual(voted["csatScore"], 3)


class CompatibilityTests(unittest.TestCase):
    def test_old_call_fields_default_without_a_migration(self):
        view = csat_view({}, include_token=True, updated_at=None)
        self.assertIsNone(view["csatScore"])
        self.assertEqual(view["csatCount"], 0)
        self.assertIsNone(view["csatLastScore"])
        self.assertIsNone(view["csatLastComment"])
        self.assertIsNone(view["csatUpdatedAt"])
        self.assertFalse(view["csatMismatchFlag"])
        self.assertIsNone(view["csatToken"])

    def test_role_patch_keeps_votes_and_clears_the_flag(self):
        patch = role_call_update(2, {"SPEAKER_00": "Customer", "SPEAKER_01": "Representative"})
        self.assertTrue(role_update_preserves_csat(patch))
        self.assertIsNone(patch["currentScore"])
        self.assertNotIn("csatScore", patch)
        self.assertNotIn("csatToken", patch)
        self.assertNotIn("csatLastComment", patch)

    def test_log_fields_omit_token_and_comment(self):
        fields = csat_log_fields("C-007", "vote_accepted")
        self.assertEqual(fields["stage"], "csat")
        self.assertEqual(fields["callId"], "C-007")
        self.assertNotIn("token", fields)
        self.assertNotIn("comment", fields)
        rejected = csat_log_fields(None, "vote_rejected", "not_found")
        self.assertNotIn("callId", rejected)
        self.assertEqual(rejected["errorCategory"], "not_found")


class ResetTests(unittest.TestCase):
    def test_reset_clears_votes_and_keeps_the_token(self):
        call = {
            "csatToken": "keep-me",
            "csatScore": 4,
            "csatSum": 8,
            "csatCount": 2,
            "csatLastScore": 3,
            "csatLastComment": "deneme",
            "csatUpdatedAt": "2026-11-18T12:00:00+00:00",
            "csatMismatchFlag": True,
        }
        patch = csat_reset_patch()
        self.assertNotIn("csatToken", patch)
        call.update(patch)
        self.assertEqual(call["csatToken"], "keep-me")
        self.assertIsNone(call["csatScore"])
        self.assertIsNone(call["csatLastScore"])
        self.assertIsNone(call["csatLastComment"])
        self.assertIsNone(call["csatUpdatedAt"])
        self.assertEqual(call["csatCount"], 0)
        self.assertFalse(call["csatMismatchFlag"])
        self.assertFalse(csat_mismatch(90, call["csatScore"], call["csatCount"]))


class RateLimitTests(unittest.TestCase):
    def test_sixth_attempt_inside_the_window_is_refused(self):
        store: dict[str, list[float]] = {}
        for _ in range(5):
            self.assertTrue(allow_vote_attempt("tok", 100, store))
        self.assertFalse(allow_vote_attempt("tok", 109, store))
        self.assertTrue(allow_vote_attempt("tok", 110, store))
        self.assertTrue(allow_vote_attempt("other", 109, store))


if __name__ == "__main__":
    unittest.main()
