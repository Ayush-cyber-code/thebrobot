import unittest

from modbot.helpers import detect_profanity_ultra


def chars(*codepoints: int) -> str:
    return "".join(chr(codepoint) for codepoint in codepoints)


class ProfanityDetectionTests(unittest.TestCase):
    def test_detects_greek_letter_bypass(self):
        self.assertEqual(detect_profanity_ultra("b" + chars(0x03B1) + "stard"), "severe")

    def test_detects_digit_split_bypass(self):
        self.assertEqual(detect_profanity_ultra("f2u2c2k"), "mild")

    def test_detects_new_explicit_term_with_digit_gaps(self):
        self.assertEqual(detect_profanity_ultra("b2l2o2w2j2o2b"), "severe")

    def test_detects_symbol_prefixed_profanity(self):
        self.assertEqual(detect_profanity_ultra("!fuck"), "mild")

    def test_detects_short_letter_prefixed_slur(self):
        self.assertEqual(detect_profanity_ultra("abcnigger"), "severe")

    def test_detects_squared_letter_emoji_bypass(self):
        self.assertEqual(
            detect_profanity_ultra("p" + chars(0x1F17E, 0xFE0F) + "rn"),
            "severe",
        )

    def test_detects_regional_indicator_bypass(self):
        self.assertEqual(
            detect_profanity_ultra("s" + chars(0x1F1ED, 0x1F1EE, 0x1F1F9)),
            "mild",
        )

    def test_detects_emoji_split_bypass(self):
        family = chars(0x1F468, 0x200D, 0x1F469, 0x200D, 0x1F467, 0x200D, 0x1F466)
        self.assertEqual(detect_profanity_ultra(f"f{family}u{family}c{family}k"), "mild")

    def test_keeps_safe_phrase_allowed(self):
        self.assertIsNone(detect_profanity_ultra("sex education"))

    def test_keeps_hyphenated_safe_phrase_allowed(self):
        self.assertIsNone(detect_profanity_ultra("same-sex education is allowed"))

    def test_keeps_safe_words_allowed(self):
        self.assertIsNone(
            detect_profanity_ultra("analysis panel nutrition documentation for the cockpit team")
        )

    def test_keeps_safe_word_with_profane_suffix_allowed(self):
        self.assertIsNone(detect_profanity_ultra("Hancock"))


if __name__ == "__main__":
    unittest.main()
