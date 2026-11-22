import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from modbot import events
from modbot import helpers


class InviteTrackingTests(unittest.TestCase):
    def test_find_used_invite_detects_code_with_higher_use_count(self):
        previous = {
            "codes": {
                "trade123": {
                    "uses": 4,
                    "inviter_id": 55,
                    "inviter_name": "Trader",
                }
            },
            "vanity_uses": None,
        }
        current = {
            "codes": {
                "trade123": {
                    "uses": 5,
                    "inviter_id": 55,
                    "inviter_name": "Trader",
                }
            },
            "vanity_uses": None,
        }

        result = events.find_used_invite(previous, current)

        self.assertEqual(result["type"], "invite")
        self.assertEqual(result["code"], "trade123")
        self.assertEqual(result["inviter_id"], 55)

    def test_find_used_invite_falls_back_to_vanity(self):
        previous = {"codes": {}, "vanity_uses": 9}
        current = {"codes": {}, "vanity_uses": 10}

        result = events.find_used_invite(previous, current)

        self.assertEqual(result["type"], "vanity")
        self.assertEqual(result["code"], "vanity")
        self.assertEqual(result["inviter_name"], "Vanity URL")


class ModerationLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_log_action_sends_embed_to_mod_channel(self):
        log_channel = SimpleNamespace(send=AsyncMock())
        guild = SimpleNamespace(id=1, me=None, owner=None)
        moderator = SimpleNamespace(id=10, mention="<@10>", display_name="Moderator")
        target = SimpleNamespace(id=20, mention="<@20>", display_name="Target")
        source_channel = SimpleNamespace(id=30, mention="<#30>")

        with patch("modbot.helpers.resolve_guild_channel", new=AsyncMock(return_value=log_channel)):
            await helpers.log_action(
                guild,
                "Ban",
                moderator,
                target,
                reason="Scam attempt",
                channel=source_channel,
                details="Issued from bot command.",
            )

        log_channel.send.assert_awaited_once()
        embed = log_channel.send.await_args.kwargs["embed"]
        self.assertIn("Ban", embed.title)
        fields = {field.name: field.value for field in embed.fields}
        self.assertEqual(fields["Moderator"], "<@10> (`10`)")
        self.assertEqual(fields["Target"], "<@20> (`20`)")
        self.assertEqual(fields["Reason"], "Scam attempt")
        self.assertEqual(fields["Channel"], "<#30>")
        self.assertEqual(fields["Details"], "Issued from bot command.")

    async def test_add_warn_logs_warning_with_context(self):
        log_channel = SimpleNamespace(send=AsyncMock())
        guild = SimpleNamespace(id=1, name="Community Server", me=None, owner=None)
        moderator = SimpleNamespace(id=99, mention="<@99>", display_name="Moderator")
        member = SimpleNamespace(id=42, mention="<@42>", display_name="Rulebreaker", timeout=AsyncMock())
        source_channel = SimpleNamespace(id=55, mention="<#55>")
        warns = {}

        with (
            patch("modbot.helpers.resolve_guild_channel", new=AsyncMock(return_value=log_channel)),
            patch("modbot.helpers.load_warns", return_value=warns),
            patch("modbot.helpers.save_warns") as save_warns,
            patch("modbot.helpers.try_dm", new=AsyncMock()),
            patch("modbot.helpers.time.time", return_value=1000),
        ):
            result = await helpers.add_warn(
                guild,
                member,
                moderator,
                "Profanity",
                channel=source_channel,
                message_text="bad word",
            )

        self.assertEqual(result, "warned")
        save_warns.assert_called_once()
        self.assertEqual(warns["42"]["count"], 1)
        self.assertEqual(warns["42"]["history"][0]["reason"], "Profanity")

        log_channel.send.assert_awaited_once()
        embed = log_channel.send.await_args.kwargs["embed"]
        fields = {field.name: field.value for field in embed.fields}
        self.assertEqual(fields["Reason"], "Profanity")
        self.assertEqual(fields["Channel"], "<#55>")
        self.assertIn("Warning 1/", fields["Details"])
        self.assertEqual(fields["Message"], "bad word")


if __name__ == "__main__":
    unittest.main()
