import asyncio
import time
from datetime import datetime

import discord

from .app import bot
from .helpers import add_warn, log_action, log_moderation_command_use, parse_duration, role_ids, try_dm
from .settings import (
    ADMIN_GIVER_ROLES,
    BOT_OWNER_ID,
    ALL_MOD_ROLES,
    BAN_ROLES,
    CUSTOMER_ROLE_ID,
    EXCHANGER_ROLE_ID,
    KICK_ROLES,
    MAX_MODERATOR_MUTE,
    MAX_WARNS,
    MEDIA_BLOCK_ROLE,
    MMFORM_COMMAND_ROLE_ID,
    MIDDLEMAN_TEAM_ROLE_ID,
    MODERATOR_ROLE_ID,
    MODERATOR_ROLES,
    SALES_TEAM_ROLE_ID,
    SPECIAL_ROLE_ID,
    WARN_RESET_TIME,
)
from .state import is_automod_enabled, set_automod_enabled
from .storage import load_warns, save_warns
from .ui import build_command_embed, build_embed
from .views import MMFormPanelView, SalesPingRolePanelView, VerifyView, build_mm_form_panel_embed, build_verify_panel_embed, save_mm_form_state

CUSTOMER_MANAGEMENT_ROLES = set(ADMIN_GIVER_ROLES) | {
    EXCHANGER_ROLE_ID,
    MIDDLEMAN_TEAM_ROLE_ID,
    SALES_TEAM_ROLE_ID,
}


def _can_manage_customer(member) -> bool:
    return bool(role_ids(member) & CUSTOMER_MANAGEMENT_ROLES)


async def _set_customer_role(ctx, member: discord.Member, *, give: bool) -> None:
    if not _can_manage_customer(ctx.author):
        return await send_notice(ctx, "Only admin givers and the service manager teams can manage the customer role.", level="error", title="Access Denied")
    role = ctx.guild.get_role(CUSTOMER_ROLE_ID)
    if role is None:
        return await send_notice(ctx, "The configured customer role could not be found.", level="error", title="Role Not Found")
    if give:
        if role in member.roles:
            return await send_notice(ctx, f"{member.mention} already has the customer role.", level="warning", title="No Change", target=member)
        await member.add_roles(role, reason=f"Customer role granted by {ctx.author} ({ctx.author.id})")
        return await send_notice(ctx, f"Granted {role.mention} to {member.mention}.", level="success", title="Customer Role Granted", target=member)
    if role not in member.roles:
        return await send_notice(ctx, f"{member.mention} does not have the customer role.", level="warning", title="No Change", target=member)
    await member.remove_roles(role, reason=f"Customer role removed by {ctx.author} ({ctx.author.id})")
    await send_notice(ctx, f"Removed {role.mention} from {member.mention}.", level="success", title="Customer Role Removed", target=member)


@bot.command(name="givecustomer")
async def givecustomer(ctx, member: discord.Member):
    await _set_customer_role(ctx, member, give=True)


@bot.command(name="removecustomer")
async def removecustomer(ctx, member: discord.Member):
    await _set_customer_role(ctx, member, give=False)


async def _set_special_role(ctx, member: discord.Member, *, give: bool) -> None:
    if not (role_ids(ctx.author) & (set(ADMIN_GIVER_ROLES) | set(MODERATOR_ROLES))):
        return await send_notice(ctx, "Only moderators and admin givers can manage the special role.", level="error", title="Access Denied")
    role = ctx.guild.get_role(SPECIAL_ROLE_ID)
    if role is None:
        return await send_notice(ctx, "The configured special role could not be found.", level="error", title="Role Not Found")
    if give:
        if role in member.roles:
            return await send_notice(ctx, f"{member.mention} already has the special role.", level="warning", title="No Change", target=member)
        await member.add_roles(role, reason=f"Special role granted by {ctx.author} ({ctx.author.id})")
        return await send_notice(ctx, f"Granted {role.mention} to {member.mention}.", level="success", title="Special Role Granted", target=member)
    if role not in member.roles:
        return await send_notice(ctx, f"{member.mention} does not have the special role.", level="warning", title="No Change", target=member)
    await member.remove_roles(role, reason=f"Special role removed by {ctx.author} ({ctx.author.id})")
    await send_notice(ctx, f"Removed {role.mention} from {member.mention}.", level="success", title="Special Role Removed", target=member)


@bot.command(name="givespecial")
async def givespecial(ctx, member: discord.Member):
    await _set_special_role(ctx, member, give=True)


@bot.command(name="removespecial")
async def removespecial(ctx, member: discord.Member):
    await _set_special_role(ctx, member, give=False)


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


def build_action_embed(
    ctx,
    title: str,
    *,
    level: str = "info",
    target=None,
    description: str | None = None,
    fields: list[tuple[str, str, bool]] | None = None,
) -> discord.Embed:
    return build_embed(
        title,
        description,
        level=level,
        actor=target or getattr(ctx, "author", None),
        target=target,
        fields=fields,
    )


def build_warns_embed(ctx, member: discord.Member, warnings: dict) -> discord.Embed:
    embed = build_action_embed(
        ctx,
        f"Warnings for {member}",
        level="warning",
        target=member,
    )
    embed.add_field(name="Total Warnings", value=f"{warnings['count']}/{MAX_WARNS}", inline=False)

    for index, warning in enumerate(warnings["history"], start=1):
        moderator = ctx.guild.get_member(warning["moderator"])
        moderator_name = moderator.mention if moderator else "Unknown"
        time_str = datetime.utcfromtimestamp(warning["time"]).strftime("%Y-%m-%d %H:%M UTC")
        embed.add_field(
            name=f"Warn #{index}",
            value=f"Moderator: {moderator_name}\nReason: {warning['reason']}\nTime: {time_str}",
            inline=False,
        )

    return embed


async def add_role_result(
    ctx,
    member: discord.Member,
    role: discord.Role,
    *,
    reason: str,
    action_name: str,
    title: str,
    level: str,
    actor_label: str,
    dm_message: str | None = None,
) -> None:
    await member.add_roles(role, reason=reason)
    if dm_message:
        await try_dm(member, dm_message)

    await ctx.send(
        embed=build_action_embed(
            ctx,
            title,
            level=level,
            target=member,
            fields=[
                ("Member", member.mention, False),
                (actor_label, ctx.author.mention, False),
                ("Reason", reason, False),
            ],
        )
    )
    await log_action(ctx.guild, action_name, ctx.author, member, reason=reason)


async def remove_role_result(
    ctx,
    member: discord.Member,
    role: discord.Role,
    *,
    reason: str,
    action_name: str,
    title: str,
    level: str,
    actor_label: str,
    dm_message: str | None = None,
) -> None:
    await member.remove_roles(role, reason=reason)
    if dm_message:
        await try_dm(member, dm_message)

    await ctx.send(
        embed=build_action_embed(
            ctx,
            title,
            level=level,
            target=member,
            fields=[
                ("Member", member.mention, False),
                (actor_label, ctx.author.mention, False),
                ("Reason", reason, False),
            ],
        )
    )
    await log_action(ctx.guild, action_name, ctx.author, member, reason=reason)


@bot.command()
async def mute(ctx, member: discord.Member, duration: str, *, reason="No Reason"):
    author_roles = role_ids(ctx.author)
    target_roles = role_ids(member)
    is_admin = bool(author_roles & ADMIN_GIVER_ROLES)
    is_moderator = MODERATOR_ROLE_ID in author_roles

    if not (is_admin or is_moderator):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if is_moderator and not is_admin and target_roles & ADMIN_GIVER_ROLES:
        await send_notice(ctx, "You cannot mute an administrator.", level="error", target=member)
        return

    if member == ctx.author:
        await send_notice(ctx, "You cannot mute yourself.", level="error", target=member)
        return

    delta = parse_duration(duration)
    if not delta:
        await send_notice(ctx, "Invalid duration format.", level="error")
        return

    if is_moderator and not is_admin and delta > MAX_MODERATOR_MUTE:
        await send_notice(ctx, "Max mute duration is 7 days.", level="warning")
        return

    until = discord.utils.utcnow() + delta
    await member.timeout(until, reason=reason)

    await try_dm(member, f"You were muted in **{ctx.guild.name}** for {duration}.\nReason: {reason}")
    await ctx.send(
        embed=build_action_embed(
            ctx,
            "Member Muted",
            level="error",
            target=member,
            fields=[
                ("Member", member.mention, False),
                ("Moderator", ctx.author.mention, False),
                ("Duration", duration, False),
                ("Reason", reason, False),
            ],
        )
    )
    await log_action(ctx.guild, "Mute", ctx.author, member, duration, reason)


@bot.command()
async def unmute(ctx, member: discord.Member, *, reason="No Reason"):
    if not (role_ids(ctx.author) & ADMIN_GIVER_ROLES):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    await member.timeout(None, reason=reason)
    await try_dm(member, f"You were unmuted in **{ctx.guild.name}**.\nReason: {reason}")
    await ctx.send(
        embed=build_action_embed(
            ctx,
            "Member Unmuted",
            level="success",
            target=member,
            fields=[
                ("Member", member.mention, False),
                ("Moderator", ctx.author.mention, False),
                ("Reason", reason, False),
            ],
        )
    )
    await log_action(ctx.guild, "Unmute", ctx.author, member, reason=reason)


@bot.command()
async def warn(ctx, member: discord.Member, *, reason="No Reason"):
    author_roles = role_ids(ctx.author)
    target_roles = role_ids(member)
    is_admin = bool(author_roles & ADMIN_GIVER_ROLES)
    if not (is_admin or MODERATOR_ROLE_ID in author_roles):
        await send_notice(ctx, "You do not have permission to use this command.", level="error")
        return
    if not is_admin and target_roles & ADMIN_GIVER_ROLES:
        await send_notice(ctx, "You cannot warn an administrator.", level="error", target=member)
        return

    if member == ctx.author:
        await send_notice(ctx, "You cannot warn yourself.", level="error", target=member)
        return

    await add_warn(
        ctx.guild,
        member,
        moderator=ctx.author,
        reason=reason,
        channel=ctx.channel,
    )
    await try_dm(member, f"You were warned in **{ctx.guild.name}**.\nReason: {reason}")
    await ctx.send(
        embed=build_action_embed(
            ctx,
            "Member Warned",
            level="warning",
            target=member,
            fields=[
                ("Member", member.mention, False),
                ("Moderator", ctx.author.mention, False),
                ("Reason", reason, False),
            ],
        )
    )


@bot.command()
async def kick(ctx, member: discord.Member, *, reason="No Reason"):
    author_roles = role_ids(ctx.author)
    target_roles = role_ids(member)

    if not (author_roles & KICK_ROLES):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if member == ctx.author:
        await send_notice(ctx, "You cannot kick yourself.", level="error", target=member)
        return

    await member.kick(reason=reason)
    await ctx.send(
        embed=build_action_embed(
            ctx,
            "Member Kicked",
            level="error",
            target=member,
            fields=[
                ("Member", f"{member} (`{member.id}`)", False),
                ("Moderator", ctx.author.mention, False),
                ("Reason", reason, False),
            ],
        )
    )
    await log_action(ctx.guild, "Kick", ctx.author, member, reason=reason)


@bot.command()
async def ban(ctx, user: discord.User, *, reason="No Reason"):
    author_roles = role_ids(ctx.author)

    if not (author_roles & BAN_ROLES):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if user.id == ctx.author.id:
        await send_notice(ctx, "You cannot ban yourself.", level="error", target=user)
        return

    await ctx.guild.ban(user, reason=reason)
    await ctx.send(
        embed=build_action_embed(
            ctx,
            "User Banned",
            level="error",
            target=user,
            fields=[
                ("User", f"{user} (`{user.id}`)", False),
                ("Moderator", ctx.author.mention, False),
                ("Reason", reason, False),
            ],
        )
    )
    await log_action(ctx.guild, "Ban", ctx.author, user, reason=reason)


@bot.command()
async def unban(ctx, user_id: int, *, reason="No Reason"):
    if not (role_ids(ctx.author) & BAN_ROLES):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    user = await bot.fetch_user(user_id)
    await ctx.guild.unban(user, reason=reason)
    await try_dm(user, f"You were unbanned from **{ctx.guild.name}**.\nReason: {reason}")
    await ctx.send(
        embed=build_action_embed(
            ctx,
            "Member Unbanned",
            level="success",
            target=user,
            fields=[
                ("User", f"{user} (`{user.id}`)", False),
                ("Moderator", ctx.author.mention, False),
                ("Reason", reason, False),
            ],
        )
    )
    await log_action(ctx.guild, "Unban", ctx.author, user, reason=reason)






















@bot.command()
async def givemedia(ctx, member: discord.Member):
    if not (role_ids(ctx.author) & ALL_MOD_ROLES):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if member == ctx.author:
        await send_notice(ctx, "You cannot modify your own media restriction.", level="error", target=member)
        return

    if member == ctx.guild.owner:
        await send_notice(ctx, "You cannot modify the server owner.", level="error", target=member)
        return

    if member.top_role >= ctx.author.top_role:
        await send_notice(ctx, "You cannot modify someone with equal or higher role.", level="error", target=member)
        return

    block_role = ctx.guild.get_role(MEDIA_BLOCK_ROLE)
    if block_role not in member.roles:
        await send_notice(ctx, "This member is not media blocked.", level="warning", target=member)
        return

    await member.remove_roles(block_role, reason=f"Media unblocked by {ctx.author}")
    await log_action(ctx.guild, "Media Block Removed", ctx.author, member, reason="Media unblocked by moderator")
    await send_notice(ctx, f"{member.mention} can now send media again.", level="success", title="Media Access Restored", target=member)


@bot.command()
async def removemedia(ctx, member: discord.Member):
    if not (role_ids(ctx.author) & ALL_MOD_ROLES):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if member == ctx.author:
        await send_notice(ctx, "You cannot media-block yourself.", level="error", target=member)
        return

    if member == ctx.guild.owner:
        await send_notice(ctx, "You cannot media-block the server owner.", level="error", target=member)
        return

    if member.top_role >= ctx.author.top_role:
        await send_notice(ctx, "You cannot media-block someone with equal or higher role.", level="error", target=member)
        return

    block_role = ctx.guild.get_role(MEDIA_BLOCK_ROLE)
    if block_role in member.roles:
        await send_notice(ctx, "This member is already media blocked.", level="warning", target=member)
        return

    await member.add_roles(block_role, reason=f"Media blocked by {ctx.author}")
    await log_action(ctx.guild, "Media Block Added", ctx.author, member, reason="Media blocked by moderator")
    await send_notice(ctx, f"{member.mention} has been media blocked.", level="warning", title="Media Block Added", target=member)


@bot.command()
async def warns(ctx, member: discord.Member):
    await log_moderation_command_use(ctx.guild, ctx.author, "warns", target=member)
    warns_data = load_warns()
    user_id = str(member.id)

    if user_id not in warns_data:
        await send_notice(ctx, f"{member.mention} has no warnings.", level="success", title="Warning Summary", target=member)
        return

    user = warns_data[user_id]
    now = int(time.time())

    if now - user["last_warn_time"] >= WARN_RESET_TIME:
        warns_data[user_id] = {
            "count": 0,
            "last_warn_time": now,
            "history": [],
        }
        save_warns(warns_data)
        await send_notice(ctx, f"{member.mention} has no warnings.", level="success", title="Warning Summary", target=member)
        return

    await ctx.send(embed=build_warns_embed(ctx, member, user))


@bot.command()
async def clearwarns(ctx, member: discord.Member, *, reason="No Reason"):
    if not (role_ids(ctx.author) & ADMIN_GIVER_ROLES):
        await send_notice(ctx, "You do not have permission to use this command.", level="error")
        return

    warns_data = load_warns()
    user_id = str(member.id)

    if user_id not in warns_data or warns_data[user_id]["count"] == 0:
        await send_notice(ctx, f"{member.mention} has no warnings to clear.", level="success", title="Warnings Cleared", target=member)
        return

    warns_data[user_id] = {
        "count": 0,
        "last_warn_time": int(time.time()),
        "history": [],
    }
    save_warns(warns_data)

    await try_dm(member, f"Your warnings have been cleared in **{ctx.guild.name}**.\nReason: {reason}")
    await ctx.send(
        embed=build_action_embed(
            ctx,
            "Warnings Cleared",
            level="success",
            target=member,
            fields=[
                ("Member", member.mention, False),
                ("Moderator", ctx.author.mention, False),
                ("Reason", reason, False),
            ],
        )
    )
    await log_action(ctx.guild, "Warnings Cleared", ctx.author, member, reason=reason)


@bot.command()
async def purge(ctx, amount: int):
    if not any(role.id in ADMIN_GIVER_ROLES for role in ctx.author.roles):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if amount <= 0:
        await send_notice(ctx, "Please specify a valid number of messages.", level="error")
        return

    try:
        await ctx.message.delete()
    except discord.Forbidden:
        pass

    deleted = await ctx.channel.purge(limit=amount)
    await log_action(
        ctx.guild,
        "Purge",
        ctx.author,
        duration=f"{len(deleted)} messages",
        reason="Bulk message deletion",
        channel=ctx.channel,
        details=f"Deleted {len(deleted)} message(s).",
    )

    confirmation = await ctx.send(
        embed=build_action_embed(
            ctx,
            "Messages Purged",
            level="success",
            description=f"Cleared **{len(deleted)}** message(s) from {ctx.channel.mention}.",
        )
    )
    await asyncio.sleep(5)
    try:
        await confirmation.delete()
    except discord.Forbidden:
        pass


@bot.command()
async def mmform(ctx, user1: discord.Member, user2: discord.Member):
    if MMFORM_COMMAND_ROLE_ID not in role_ids(ctx.author):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if user1.id == user2.id:
        await send_notice(ctx, "You must mention two different users.", level="error")
        return

    if user1.bot or user2.bot:
        await send_notice(ctx, "Bots cannot be used with this form.", level="error")
        return

    view = MMFormPanelView(
        requester=ctx.author,
        participant_one=user1,
        participant_two=user2,
    )
    embed = build_mm_form_panel_embed(
        requester_label=ctx.author.mention,
        participants=[(user1.id, user1.mention), (user2.id, user2.mention)],
        submitted_user_ids=set(),
        completed=False,
    )
    message = await ctx.send(
        content=f"{user1.mention} {user2.mention}",
        embed=embed,
        view=view,
        allowed_mentions=discord.AllowedMentions(users=True),
    )
    view.message = message
    save_mm_form_state(view)
    await log_moderation_command_use(
        ctx.guild,
        ctx.author,
        "mmform",
        details=f"Participants: {user1} ({user1.id}), {user2} ({user2.id})",
    )


@bot.command(name="disableautomod")
async def disable_automod(ctx):
    if not (role_ids(ctx.author) & ADMIN_GIVER_ROLES):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if not is_automod_enabled():
        await send_notice(ctx, "Word and spam filtering are already disabled. Link and media moderation remain active.", level="warning")
        return

    set_automod_enabled(False)
    await log_action(ctx.guild, "AutoMod Disabled", ctx.author, reason="Word and spam filtering manually disabled")
    await send_notice(ctx, "Word and spam filtering are disabled. Link and media moderation remain active.", level="success", title="AutoMod Updated")


@bot.command(name="enableautomod")
async def enable_automod(ctx):
    if not (role_ids(ctx.author) & ADMIN_GIVER_ROLES):
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if is_automod_enabled():
        await send_notice(ctx, "Word and spam filtering are already enabled.", level="warning")
        return

    set_automod_enabled(True)
    await log_action(ctx.guild, "AutoMod Enabled", ctx.author, reason="Word and spam filtering manually enabled")
    await send_notice(ctx, "Word and spam filtering are enabled.", level="success", title="AutoMod Updated")


@bot.command()
async def verifypanel(ctx):
    if ctx.author.id != BOT_OWNER_ID:
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    await ctx.send(embed=build_verify_panel_embed(), view=VerifyView())
    await log_moderation_command_use(ctx.guild, ctx.author, "verifypanel")


@bot.command(name="rolepanel")
async def rolepanel(ctx):
    if ctx.author.id != BOT_OWNER_ID:
        await send_notice(ctx, "You cannot use this command.", level="error")
        return

    if ctx.guild is None:
        await send_notice(ctx, "Run this command in the server where the panel should appear.", level="error")
        return

    await ctx.send(
        "Click the button below to start getting pinged for stock updates and exclusive offers !",
        view=SalesPingRolePanelView(),
    )
    await log_moderation_command_use(ctx.guild, ctx.author, "rolepanel")
