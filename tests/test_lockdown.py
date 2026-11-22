import unittest
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord

from modbot import general


@dataclass(frozen=True)
class FakeRole:
    id: int
    name: str = "Verified"


class FakeChannel:
    def __init__(
        self,
        role,
        *,
        channel_id=123,
        had_overwrite=False,
        view_channel=None,
        send_messages=None,
    ):
        self.id = channel_id
        self.name = f"channel-{channel_id}"
        self.mention = f"<#{channel_id}>"
        self.overwrites = {}
        self.permission_updates = []
        if had_overwrite:
            self.overwrites[role] = discord.PermissionOverwrite(
                view_channel=view_channel,
                send_messages=send_messages,
            )

    def overwrites_for(self, role):
        return self.overwrites.get(role, discord.PermissionOverwrite())

    async def set_permissions(self, role, overwrite=None):
        self.permission_updates.append(overwrite)
        if overwrite is None:
            self.overwrites.pop(role, None)
            return

        self.overwrites[role] = overwrite


class FakeGuild:
    def __init__(self, role, channels=None):
        self._role = role
        self._channels = channels or {}

    def get_role(self, role_id):
        return self._role if self._role.id == role_id else None

    def get_channel(self, channel_id):
        return self._channels.get(channel_id)

    async def fetch_channel(self, channel_id):
        return self._channels.get(channel_id)


class LockdownHelperTests(unittest.IsolatedAsyncioTestCase):
    async def test_capture_lockdown_state_tracks_full_overwrite_pair(self):
        role = FakeRole(id=1)
        channel = FakeChannel(
            role,
            had_overwrite=True,
            view_channel=True,
            send_messages=False,
        )

        snapshot = general.capture_lockdown_state(channel, role)
        allow, deny = channel.overwrites_for(role).pair()

        self.assertEqual(
            snapshot,
            {
                "had_overwrite": True,
                "allow": allow.value,
                "deny": deny.value,
            },
        )

    async def test_restore_lockdown_state_removes_temporary_overwrite(self):
        role = FakeRole(id=1)
        channel = FakeChannel(role)

        await general.restore_lockdown_state(
            channel,
            role,
            {"had_overwrite": False, "allow": 0, "deny": 0},
        )

        self.assertEqual(channel.permission_updates, [None])
        self.assertNotIn(role, channel.overwrites)

    async def test_restore_lockdown_state_restores_original_overwrite(self):
        role = FakeRole(id=1)
        channel = FakeChannel(
            role,
            had_overwrite=True,
            view_channel=True,
            send_messages=False,
        )
        snapshot = general.capture_lockdown_state(channel, role)

        channel.overwrites[role].view_channel = False
        channel.overwrites[role].send_messages = True

        await general.restore_lockdown_state(channel, role, snapshot)

        restored = channel.overwrites[role]
        self.assertEqual(restored.view_channel, True)
        self.assertEqual(restored.send_messages, False)

    async def test_restore_lockdown_state_supports_legacy_snapshot(self):
        role = FakeRole(id=1)
        channel = FakeChannel(role, had_overwrite=True, view_channel=False)

        await general.restore_lockdown_state(
            channel,
            role,
            {"had_overwrite": True, "view_channel": True},
        )

        self.assertEqual(channel.overwrites[role].view_channel, True)


class LockdownCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_lockdown_rejects_user_without_exact_role(self):
        ctx = SimpleNamespace(
            author=SimpleNamespace(roles=[]),
            guild=FakeGuild(FakeRole(id=1481341684083200254)),
            send=AsyncMock(),
        )

        with patch("modbot.general.save_lockdown_data") as save_lockdown_data:
            await general.lockdown.callback(ctx)

        ctx.send.assert_awaited_once()
        embed = ctx.send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "Action Needed")
        self.assertEqual(embed.description, "You don't have permission to use this command.")
        save_lockdown_data.assert_not_called()

    async def test_lockdown_refuses_second_activation(self):
        ctx = SimpleNamespace(
            author=SimpleNamespace(roles=[FakeRole(id=1424105280408391730)]),
            guild=FakeGuild(FakeRole(id=1481341684083200254)),
            send=AsyncMock(),
        )

        with (
            patch(
                "modbot.general.load_lockdown_data",
                return_value={"123": {"had_overwrite": True, "allow": 1, "deny": 2}},
            ),
            patch("modbot.general.save_lockdown_data") as save_lockdown_data,
        ):
            await general.lockdown.callback(ctx)

        ctx.send.assert_awaited_once()
        embed = ctx.send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "Attention")
        self.assertEqual(embed.description, "Lockdown is already active.")
        save_lockdown_data.assert_not_called()

    async def test_lockdown_still_replies_if_log_action_fails(self):
        role = FakeRole(id=99)
        channel = FakeChannel(role, channel_id=321, had_overwrite=True, view_channel=True)
        ctx = SimpleNamespace(
            author=SimpleNamespace(roles=[FakeRole(id=1424105280408391730)]),
            guild=FakeGuild(role, channels={321: channel}),
            channel=SimpleNamespace(id=777, mention="<#777>"),
            send=AsyncMock(),
        )

        with (
            patch("modbot.general.UNVERIFIED_ROLE_ID", 99),
            patch("modbot.general.LOCKDOWN_CHANNEL_IDS", [321]),
            patch("modbot.general.load_lockdown_data", return_value={}),
            patch("modbot.general.save_lockdown_data") as save_lockdown_data,
            patch("modbot.general.log_action", new=AsyncMock(side_effect=RuntimeError("boom"))),
        ):
            await general.lockdown.callback(ctx)

        save_lockdown_data.assert_called_once()
        ctx.send.assert_awaited_once()
        embed = ctx.send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "Lockdown Applied")
        self.assertEqual(embed.description, "Server locked down in 1 channel(s).")


if __name__ == "__main__":
    unittest.main()
