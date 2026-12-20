from pathlib import Path

import discord

from .app import bot
from .helpers import log_action, role_ids
from .settings import (
    ADMIN_GIVER_ROLES,
    ALL_MOD_ROLES,
    LOCKDOWN_CHANNEL_IDS,
    LOCKDOWN_COMMAND_ROLE_IDS,
    LOCKDOWN_DATA_FILE,
    UNVERIFIED_ROLE_ID,
    VERIFIED_ROLE_ID,
    BOT_OWNER_ID,
    ROLE_FILE,
    SPECIAL_ROLE_ID,
)
from .state import sticky_messages
from .storage import load_lockdown_data, save_lockdown_data
from .ui import build_command_embed
from .views import (
    StickyPanel,
    build_sticky_panel_embed,
)


def has_lockdown_access(member) -> bool:
    return bool(role_ids(member) & LOCKDOWN_COMMAND_ROLE_IDS)


async def send_notice(ctx, description: str, *, level: str = "info", title: str | None = None, target=None) -> None:
    await ctx.send(
        embed=build_command_embed(
            ctx,
            title or {
                "success": "Success",
                "warning": "Attention",
                "error": "Action Needed",
            }.get(level, "Information"),
            description,
            level=level,
            target=target,
        )
    )


HELP_SECTIONS = [
    (
        "General - everyone",
        [
            {"names": ("whoami",), "display": "`!whoami`", "description": "Show your configured identity response."},
            {"names": ("help",), "display": "`!help`", "description": "Show the full command list."},
        ],
    ),
    (
        "Panels / owner tools",
        [
            {"names": ("verifypanel",), "display": "`!verifypanel`", "description": "Send the verify panel. Bot owner only."},
            {"names": ("rolepanel",), "display": "`!rolepanel`", "description": "Send the Sales Ping role panel. Bot owner only."},
            {"names": ("sticky",), "display": "`!sticky`", "description": "Open the sticky-message panel. Admin giver only."},
            {"names": ("unsticky",), "display": "`!unsticky`", "description": "Remove the sticky message from the current channel. Admin giver only."},
            {"names": ("data",), "display": "`!data`", "description": "DM stored data files. Bot owner only."},
            {"names": ("disableautomod", "enableautomod"), "display": "`!disableautomod` / `!enableautomod`", "description": "Toggle word and spam filtering. Link and media moderation stay active. Admin-giver roles only."},
        ],
    ),
    (
        "Moderation - Moderator",
        [
            {"names": ("givespecial",), "display": "`!givespecial <@user>`", "description": "Give the special role. Moderator and admin-giver roles only."},
            {"names": ("removespecial",), "display": "`!removespecial <@user>`", "description": "Remove the special role. Moderator and admin-giver roles only."},
            {"names": ("warn",), "display": "`!warn <@user> [reason]`", "description": "Warn a member."},
            {"names": ("warns",), "display": "`!warns <@user>`", "description": "View a member's current warnings."},
            {"names": ("mute",), "display": "`!mute <@user> <duration> [reason]`", "description": "Timeout a member for up to 7 days."},
        ],
    ),
    (
        "Moderation - Admin staff",
        [
            {"names": ("kick",), "display": "`!kick <@user> [reason]`", "description": "Kick a member from the server."},
            {"names": ("clearwarns",), "display": "`!clearwarns <@user> [reason]`", "description": "Clear all warnings for a member."},
            {"names": ("mmform",), "display": "`!mmform <@user1> <@user2>`", "description": "Send the two-party middleman form panel."},
        ],
    ),
    (
        "Tickets",
        [
            {"names": ("buysellpanel",), "display": "`!buysellpanel`", "description": "Post the buy/sell ticket panel. Bot owner role only."},
            {"names": ("middlemanpanel",), "display": "`!middlemanpanel`", "description": "Post the middleman ticket panel. Bot owner role only."},
            {"names": ("exchangepanel",), "display": "`!exchangepanel`", "description": "Post the exchange ticket panel. Bot owner role only."},
            {"names": ("supportpanel",), "display": "`!supportpanel`", "description": "Post the support ticket panel. Bot owner only; tickets ping the moderators."},
            {"names": ("close", "ticketclose"), "display": "`!close`", "description": "Request ticket closure. The opener or ticket team can close; confirm with the button."},
            {"names": ("open", "ticketreopen"), "display": "`!open`", "description": "Reopen a ticket. Ticket team and administrators only; confirm with the button."},
            {"names": ("transcript", "tickettranscript"), "display": "`!transcript`", "description": "Send the HTML transcript and ticket summary. Ticket team and administrators only; confirm with the button."},
            {"names": ("delete", "ticketdelete"), "display": "`!delete`", "description": "Delete a ticket after automatically saving its transcript. Ticket team and administrators only; confirm with the button."},
            {"names": ("ticketadd",), "display": "`!ticketadd <user>`", "description": "Add a member to the current ticket. Ticket team and administrators only."},
            {"names": ("confirm",), "display": "`!confirm`", "description": "Confirm a pending ticket action."},
            {"names": ("cancel",), "display": "`!cancel`", "description": "Cancel a pending ticket action."},
        ],
    ),
    (
        "Customer role - Admin givers and service managers",
        [
            {"names": ("givecustomer",), "display": "`!givecustomer <@user>`", "description": "Give a member the customer role."},
            {"names": ("removecustomer",), "display": "`!removecustomer <@user>`", "description": "Remove a member's customer role."},
        ],
    ),
    (
        "Moderation - Admin +",
        [
            {"names": ("ban",), "display": "`!ban <user> [reason]`", "description": "Permanently ban a member or user."},
            {"names": ("unban",), "display": "`!unban <user_id> [reason]`", "description": "Unban a previously banned user."},
            {"names": ("purge",), "display": "`!purge <amount>`", "description": "Bulk-delete messages in the current channel."},
            {"names": ("lockdown",), "display": "`!lockdown`", "description": "Hide configured main channels from members."},
            {"names": ("unlock",), "display": "`!unlock`", "description": "Restore channel visibility after lockdown."},
            {"names": ("unmute",), "display": "`!unmute <@user> [reason]`", "description": "Remove a member's timeout. Admin staff only."},
            {"names": ("givemedia",), "display": "`!givemedia <@user>`", "description": "Restore media permission to a blocked member."},
            {"names": ("removemedia",), "display": "`!removemedia <@user>`", "description": "Block a member from sending media."},
            {"names": ("serverinfo",), "display": "`!serverinfo`", "description": "Display server statistics."},
        ],
    ),
]


def format_help_entries(entries) -> str:
    return "\n".join(f"{entry['display']} - {entry['description']}" for entry in entries)


def covered_help_command_names() -> set[str]:
    covered = set()
    for _, entries in HELP_SECTIONS:
        for entry in entries:
            covered.update(entry["names"])
    return covered


def uncategorized_help_commands(command_names: set[str]) -> list[str]:
    return sorted(command_names - covered_help_command_names())


async def resolve_lockdown_channel(
    guild: discord.Guild,
    channel_id: int,
) -> discord.abc.GuildChannel | None:
    channel = guild.get_channel(channel_id)
    if channel is not None:
        return channel

    try:
        fetched_channel = await guild.fetch_channel(channel_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return None

    if isinstance(fetched_channel, discord.abc.GuildChannel):
        return fetched_channel

    return None


def format_lockdown_channel_label(channel: discord.abc.GuildChannel | None, channel_id: int) -> str:
    if channel is not None:
        mention = getattr(channel, "mention", None)
        if mention:
            return mention

        name = getattr(channel, "name", None)
        if name:
            return f"#{name}"

    return f"`{channel_id}`"


def capture_lockdown_state(channel: discord.abc.GuildChannel, role: discord.Role) -> dict[str, int | bool]:
    overwrite = channel.overwrites_for(role)
    allow, deny = overwrite.pair()
    return {
        "had_overwrite": role in channel.overwrites,
        "allow": allow.value,
        "deny": deny.value,
    }


async def restore_lockdown_state(
    channel: discord.abc.GuildChannel,
    role: discord.Role,
    snapshot: dict[str, int | bool | None],
) -> None:
    if not snapshot.get("had_overwrite", False):
        await channel.set_permissions(role, overwrite=None)
        return

    if "allow" in snapshot and "deny" in snapshot:
        overwrite = discord.PermissionOverwrite.from_pair(
            discord.Permissions(snapshot.get("allow", 0)),
            discord.Permissions(snapshot.get("deny", 0)),
        )
        await channel.set_permissions(role, overwrite=overwrite)
        return

    overwrite = channel.overwrites_for(role)
    overwrite.view_channel = snapshot.get("view_channel")
    if overwrite.is_empty():
        await channel.set_permissions(role, overwrite=None)
        return

    await channel.set_permissions(role, overwrite=overwrite)


def build_lockdown_summary(
    prefix: str,
    success_count: int,
    failed_channels: list[str],
    missing_channel_ids: list[int],
) -> str:
    parts = [f"{prefix} {success_count} channel(s)."]
    if failed_channels:
        parts.append(f"Failed: {', '.join(failed_channels[:8])}.")
    if missing_channel_ids:
        parts.append(
            "Missing: "
            + ", ".join(
                format_lockdown_channel_label(None, channel_id)
                for channel_id in missing_channel_ids[:8]
            )
            + "."
        )
    return " ".join(parts)








@bot.command()
async def whoami(ctx):
    if SPECIAL_ROLE_ID in role_ids(ctx.author):
        response = "You are Pro"
    elif ctx.author.id == BOT_OWNER_ID:
        response = "You are my master 👑"
    elif ctx.author.id == 1013097717888716810:
        response = "You are owned by Jailbreaker"
    else:
        response = "You are noob"
    await ctx.reply(
        embed=build_command_embed(
            ctx,
            "Identity Check",
            response,
            level="info",
        )
    )




@bot.command()
async def serverinfo(ctx):
    if not (role_ids(ctx.author) & ALL_MOD_ROLES):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    guild = ctx.guild
    humans = sum(1 for member in guild.members if not member.bot)
    bots = sum(1 for member in guild.members if member.bot)

    embed = build_command_embed(
        ctx,
        f"{guild.name} Server Info",
        "Current server overview.",
        level="info",
        fields=[
            ("Server ID", str(guild.id), False),
            ("Owner", f"{guild.owner} ({guild.owner.id})", False),
            ("Created", guild.created_at.strftime("%d %b %Y"), False),
            ("Members", f"Total: {guild.member_count}\nHumans: {humans}\nBots: {bots}", False),
            (
                "Channels",
                f"Text: {len(guild.text_channels)}\nVoice: {len(guild.voice_channels)}\nCategories: {len(guild.categories)}",
                False,
            ),
            ("Roles", str(len(guild.roles)), True),
            ("Emojis", str(len(guild.emojis)), True),
            (
                "Boosts",
                f"Level {guild.premium_tier} ({guild.premium_subscription_count} boosts)",
                False,
            ),
        ],
        footer_text=f"Requested in #{ctx.channel.name}",
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    await ctx.send(embed=embed)


@bot.command()
async def sticky(ctx):
    if not (role_ids(ctx.author) & ADMIN_GIVER_ROLES):
        await send_notice(ctx, "You do not have permission to use this command.", level="error")
        return

    await ctx.send(embed=build_sticky_panel_embed(), view=StickyPanel())


@bot.command()
async def unsticky(ctx):
    if not (role_ids(ctx.author) & ADMIN_GIVER_ROLES):
        await send_notice(ctx, "You do not have permission to use this command.", level="error")
        return

    channel_id = ctx.channel.id
    if channel_id not in sticky_messages:
        await send_notice(ctx, "No sticky message is set in this channel.", level="warning")
        return

    data = sticky_messages[channel_id]
    try:
        message = await ctx.channel.fetch_message(data["message_id"])
        await message.delete()
    except Exception:
        pass

    del sticky_messages[channel_id]
    await send_notice(ctx, "The sticky message was removed from this channel.", level="success")


@bot.command()
async def lockdown(ctx):
    if not has_lockdown_access(ctx.author):
        await send_notice(ctx, "You don't have permission to use this command.", level="error")
        return

    existing_lockdown = load_lockdown_data()
    if existing_lockdown:
        await send_notice(ctx, "Lockdown is already active.", level="warning")
        return

    role = ctx.guild.get_role(VERIFIED_ROLE_ID)
    if role is None:
        await send_notice(ctx, "The configured verified role could not be found.", level="error")
        return

    lockdown_data = {"_role_id": role.id}
    locked_channels = 0
    failed_channels = []
    missing_channel_ids = []

    for channel_id in LOCKDOWN_CHANNEL_IDS:
        channel = await resolve_lockdown_channel(ctx.guild, channel_id)
        if channel is None:
            missing_channel_ids.append(channel_id)
            continue

        try:
            overwrite = channel.overwrites_for(role)
            lockdown_data[str(channel_id)] = capture_lockdown_state(channel, role)
            overwrite.view_channel = False
            await channel.set_permissions(role, overwrite=overwrite)
        except (discord.Forbidden, discord.HTTPException):
            lockdown_data.pop(str(channel_id), None)
            failed_channels.append(format_lockdown_channel_label(channel, channel_id))
            continue

        locked_channels += 1

    if locked_channels == 0:
        if failed_channels or missing_channel_ids:
            problems = failed_channels + [
                format_lockdown_channel_label(None, channel_id)
                for channel_id in missing_channel_ids[:8]
            ]
            await send_notice(
                ctx,
                f"I couldn't update any configured channels: {', '.join(problems[:8])}.",
                level="error",
                title="Lockdown Failed",
            )
            return

        await send_notice(ctx, "No configured lockdown channels were found.", level="warning")
        return

    save_lockdown_data(lockdown_data)
    await send_notice(
        ctx,
        build_lockdown_summary("Server locked down in", locked_channels, failed_channels, missing_channel_ids),
        level="success",
        title="Lockdown Applied",
    )

    detail_parts = [f"Removed view access for verified members in {locked_channels} configured channel(s)."]
    if failed_channels:
        detail_parts.append(f"Failed to update: {', '.join(failed_channels[:8])}.")
    if missing_channel_ids:
        detail_parts.append(
            "Missing channels: "
            + ", ".join(
                format_lockdown_channel_label(None, channel_id)
                for channel_id in missing_channel_ids[:8]
            )
            + "."
        )

    try:
        await log_action(
            ctx.guild,
            "Lockdown",
            ctx.author,
            reason="Server lockdown activated",
            channel=ctx.channel,
            details=" ".join(detail_parts),
        )
    except Exception:
        pass


@bot.command()
async def unlock(ctx):
    if not has_lockdown_access(ctx.author):
        await send_notice(ctx, "You don't have permission to use this command.", level="error")
        return

    lockdown_data = load_lockdown_data()
    if not lockdown_data:
        await send_notice(ctx, "No active lockdown data was found.", level="warning")
        return

    # New lockdown snapshots store their affected role. Older snapshots were
    # captured for the unverified role, so preserve compatibility when restoring.
    restore_role_id = lockdown_data.get("_role_id", UNVERIFIED_ROLE_ID)
    role = ctx.guild.get_role(restore_role_id)
    if role is None:
        await send_notice(ctx, "The role from the saved lockdown snapshot could not be found.", level="error")
        return

    unlocked_channels = 0
    remaining_lockdown_data = {}
    failed_channels = []

    for channel_key, snapshot in lockdown_data.items():
        if channel_key == "_role_id":
            continue
        channel_id = int(channel_key)

        channel = await resolve_lockdown_channel(ctx.guild, channel_id)
        if channel is None:
            remaining_lockdown_data[str(channel_id)] = snapshot
            continue

        try:
            await restore_lockdown_state(channel, role, snapshot)
        except (discord.Forbidden, discord.HTTPException):
            remaining_lockdown_data[str(channel_id)] = snapshot
            failed_channels.append(format_lockdown_channel_label(channel, channel_id))
            continue

        unlocked_channels += 1

    missing_channel_ids = [
        int(channel_id)
        for channel_id in remaining_lockdown_data
        if not ctx.guild.get_channel(int(channel_id))
    ]

    if remaining_lockdown_data:
        save_lockdown_data({"_role_id": restore_role_id, **remaining_lockdown_data})
        await send_notice(
            ctx,
            build_lockdown_summary("Restored", unlocked_channels, failed_channels, missing_channel_ids)
            + f" {len(remaining_lockdown_data)} channel(s) still need to be restored.",
            level="warning",
            title="Partial Unlock",
        )

        detail_parts = [
            f"Restored {unlocked_channels} channel(s).",
            f"{len(remaining_lockdown_data)} channel(s) still need restoration.",
        ]
        if failed_channels:
            detail_parts.append(f"Failed to update: {', '.join(failed_channels[:8])}.")

        try:
            await log_action(
                ctx.guild,
                "Unlock",
                ctx.author,
                reason="Server unlock partially completed",
                channel=ctx.channel,
                details=" ".join(detail_parts),
            )
        except Exception:
            pass
        return

    LOCKDOWN_DATA_FILE.unlink(missing_ok=True)
    await send_notice(
        ctx,
        f"Server unlocked in {unlocked_channels} channel(s).",
        level="success",
        title="Lockdown Lifted",
    )

    try:
        await log_action(
            ctx.guild,
            "Unlock",
            ctx.author,
            reason="Server lockdown lifted",
            channel=ctx.channel,
            details=f"Restored {unlocked_channels} configured channel(s) for role {role.name} ({role.id}).",
        )
    except Exception:
        pass


@bot.command(name="data")
async def data(ctx):
    if ctx.author.id != BOT_OWNER_ID:
        await send_notice(ctx, "You are not authorized to use this command.", level="error")
        return

    files_to_send = []
    missing_files = []

    try:
        if ROLE_FILE.exists():
            files_to_send.append(discord.File(str(ROLE_FILE), filename="saved_roles.json"))
        else:
            missing_files.append("saved_roles.json")

        if not files_to_send:
            await send_notice(ctx, "No data files were found.", level="warning")
            return

        dm = await ctx.author.create_dm()
        await dm.send(content="Here are your requested data files:", files=files_to_send)

        description = "Requested data files were sent to your DMs."
        if missing_files:
            description += "\nMissing: " + ", ".join(f"`{name}`" for name in missing_files)
        await send_notice(ctx, description, level="success", title="Data Export")
    except Exception as error:
        await send_notice(ctx, f"Export failed.\n`{error}`", level="error", title="Data Export Failed")


@bot.command(name="help")
async def help_cmd(ctx):
    embed = build_command_embed(
        ctx,
        "Bot Command Help",
        "All available commands and who can use them.\nPrefix: `!`",
        level="info",
    )

    for section_name, entries in HELP_SECTIONS:
        embed.add_field(
            name=section_name,
            value=format_help_entries(entries),
            inline=False,
        )

    missing_commands = uncategorized_help_commands({command.name for command in bot.commands})
    if missing_commands:
        embed.add_field(
            name="Uncategorized commands",
            value="\n".join(f"`!{name}`" for name in missing_commands),
            inline=False,
        )

    await ctx.send(embed=embed)
