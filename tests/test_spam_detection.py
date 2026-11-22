import unittest
from collections import deque
from types import SimpleNamespace
from unittest.mock import patch

from modbot import helpers


def make_message(message_id: int, content: str, *, channel_id: int = 100):
    return SimpleNamespace(
        id=message_id,
        content=content,
        channel=SimpleNamespace(id=channel_id),
        mentions=[],
        role_mentions=[],
    )


class SpamDetectionTests(unittest.TestCase):
    def test_detects_pattern_spam_for_fast_varied_letter_messages(self):
        records = deque()
        messages = [
            make_message(1, "a"),
            make_message(2, "b"),
            make_message(3, "c"),
            make_message(4, "d"),
            make_message(5, "e"),
        ]

        with patch("modbot.helpers.time.time", side_effect=[0.0, 0.3, 0.6, 0.9, 1.2]):
            violation = None
            for message in messages:
                violation = helpers.find_spam_violation(records, message)

        self.assertIsNotNone(violation)
        self.assertEqual(violation["reason"], "Pattern spam")
        self.assertEqual(violation["message_ids"], [1, 2, 3, 4, 5])

    def test_detects_rapid_message_spam_without_repeat_pattern(self):
        records = deque()
        messages = [
            make_message(1, "need help with this trade right now"),
            make_message(2, "i already sent the proof above"),
            make_message(3, "checking values on another device"),
            make_message(4, "joining the call in a second"),
            make_message(5, "sending one more screenshot now"),
            make_message(6, "please look at the previous message"),
            make_message(7, "i can resend every detail if needed"),
            make_message(8, "waiting for a reply from staff"),
        ]

        with patch("modbot.helpers.time.time", side_effect=[0.0, 0.5, 1.0, 1.6, 2.2, 2.8, 3.4, 4.0]):
            violation = None
            for message in messages:
                violation = helpers.find_spam_violation(records, message)

        self.assertIsNotNone(violation)
        self.assertEqual(violation["reason"], "Rapid message spam")
        self.assertEqual(violation["message_ids"], [1, 2, 3, 4, 5, 6, 7, 8])

    def test_does_not_flag_common_short_chat_words_as_pattern_spam(self):
        records = deque()
        messages = [
            make_message(1, "hi"),
            make_message(2, "ok"),
            make_message(3, "yes"),
            make_message(4, "bro"),
            make_message(5, "nah"),
        ]

        with patch("modbot.helpers.time.time", side_effect=[0.0, 0.7, 1.4, 2.1, 2.8]):
            violation = None
            for message in messages:
                violation = helpers.find_spam_violation(records, message)

        self.assertIsNone(violation)


if __name__ == "__main__":
    unittest.main()
