import unittest

from modbot.views import build_mm_form_transcript_embeds, render_mm_form_status_lines


class MMFormHelperTests(unittest.TestCase):
    def test_render_status_lines_marks_submitted_users(self):
        status = render_mm_form_status_lines(
            [(1, "@user1"), (2, "@user2")],
            {2},
        )

        self.assertIn("@user1: **Waiting**", status)
        self.assertIn("@user2: **Submitted**", status)

    def test_build_transcript_embeds_contains_both_parties(self):
        embeds = build_mm_form_transcript_embeds(
            requester_label="@moderator",
            source_channel_label="#middleman",
            participants=[
                {
                    "member_id": 1,
                    "member_label": "user1 (1)",
                    "answers": {
                        "roblox_username": "TraderOne",
                        "trading_items": "Dominus",
                        "receiving_items": "Valk",
                        "comments": "Ready now",
                        "vouch_middleman": "Yes",
                    },
                },
                {
                    "member_id": 2,
                    "member_label": "user2 (2)",
                    "answers": {
                        "roblox_username": "TraderTwo",
                        "trading_items": "Valk",
                        "receiving_items": "Dominus",
                        "comments": "",
                        "vouch_middleman": "Yes",
                    },
                },
            ],
        )

        self.assertEqual(len(embeds), 3)
        self.assertEqual(embeds[0].title, "MiddleMan Form Transcript")
        self.assertEqual(embeds[1].title, "MiddleMan Form • user1 (1)")
        self.assertEqual(embeds[2].title, "MiddleMan Form • user2 (2)")
        self.assertEqual(embeds[1].fields[0].name, "What is your Roblox Username ?")
        self.assertEqual(embeds[1].fields[0].value, "TraderOne")
        self.assertEqual(embeds[2].fields[3].value, "N/A")


if __name__ == "__main__":
    unittest.main()
