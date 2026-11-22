import unittest

from modbot.counting_game import build_default_counting_state, evaluate_counting_attempt


class CountingGameTests(unittest.TestCase):
    def test_successful_count_advances_state(self):
        result = evaluate_counting_attempt(build_default_counting_state(), 10, "1")

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["state"]["current"], 1)
        self.assertEqual(result["state"]["last_user_id"], 10)
        self.assertEqual(result["state"]["high_score"], 1)

    def test_same_user_resets_streak(self):
        state = {
            "current": 8,
            "last_user_id": 10,
            "high_score": 8,
        }

        result = evaluate_counting_attempt(state, 10, "9")

        self.assertEqual(result["status"], "same_user")
        self.assertEqual(result["state"]["current"], 0)
        self.assertIsNone(result["state"]["last_user_id"])
        self.assertEqual(result["state"]["high_score"], 8)

    def test_wrong_number_resets_streak(self):
        state = {
            "current": 12,
            "last_user_id": 10,
            "high_score": 15,
        }

        result = evaluate_counting_attempt(state, 11, "15")

        self.assertEqual(result["status"], "wrong_number")
        self.assertEqual(result["expected"], 13)
        self.assertEqual(result["state"]["current"], 0)
        self.assertEqual(result["state"]["high_score"], 15)

    def test_invalid_format_does_not_reset_state(self):
        state = {
            "current": 4,
            "last_user_id": 22,
            "high_score": 6,
        }

        result = evaluate_counting_attempt(state, 33, "hello")

        self.assertEqual(result["status"], "invalid_format")
        self.assertEqual(result["expected"], 5)
        self.assertEqual(result["state"]["current"], 4)
        self.assertEqual(result["state"]["high_score"], 6)


if __name__ == "__main__":
    unittest.main()
