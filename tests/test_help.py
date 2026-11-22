import unittest

import modbot.general  # noqa: F401
import modbot.moderation  # noqa: F401
from modbot.app import bot
from modbot.general import covered_help_command_names, uncategorized_help_commands


class HelpCoverageTests(unittest.IsolatedAsyncioTestCase):
    async def test_help_sections_cover_all_registered_commands(self):
        command_names = {command.name for command in bot.commands}

        self.assertEqual(uncategorized_help_commands(command_names), [])
        self.assertIn("buysellpanel", covered_help_command_names())


if __name__ == "__main__":
    unittest.main()
