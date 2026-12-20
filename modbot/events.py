import asyncio

import discord

from .app import bot
from .counting_game import evaluate_counting_attempt
from .helpers import (
    add_warn,
    delete_recent_user_messages,
    detect_profanity_ultra,
    extract_attachments,
    extract_embed_data,
    find_spam_violation,
    handle_media_message,
    is_allowed_link,
    log_action,
    ordinal,
    resolve_guild_channel,
    role_ids,
    try_dm,
    was_recent_moderation_log,
)
from .settings import (
    ALLOWED_BOTS,
    AUTO_ROLES,
    AUTOMOD_BYPASS_ROLES,
    COUNTING_GAME_CHANNEL_ID,
    INVITE_TRACK_LOG_CHANNEL_ID,
    LINK_REGEX,
    MSG_LOG_CHANNEL_ID,
    VERIFIED_ROLE_ID,
    WELCOME_CHANNEL_ID,
    TICKETS_CATEGORY_ID,
)
from .state import (
    get_counting_state,
    get_invite_snapshot,
    is_automod_enabled,
    set_counting_state,
    set_invite_snapshot,
    sticky_messages,
    user_message_records,
)
from .storage import load_invite_history, load_roles, save_invite_history, save_roles
from .ui import build_embed, build_notice_embed
from .views import restore_persistent_mm_forms
from .tickets import normalize_ticket_panels


def build_invite_snapshot(invites, vanity_uses: int | None = None) -> dict:
    codes = {}
    for invite in invites:
        codes[invite.code] = {
            "uses": invite.uses or 0,
            "inviter_id": invite.inviter.id if invite.inviter else None,
            "inviter_name": str(invite.inviter) if invite.inviter else None,
        }

    return {
        "codes": codes,
        "vanity_uses": vanity_uses,
    }


def find_used_invite(previous_snapshot: dict, current_snapshot: dict) -> dict | None:
    previous_codes = previous_snapshot.get("codes", {})
    current_codes = current_snapshot.get("codes", {})

    best_match = None
    best_delta = 0
    for code, current_data in current_codes.items():
        previous_uses = previous_codes.get(code, {}).get("uses", 0)
        current_uses = current_data.get("uses", 0)
        delta = current_uses - previous_uses
        if delta > best_delta:
            best_delta = delta
            best_match = {
                "type": "invite",
                "code": code,
                **current_data,
            }

    if best_match is not None:
        return best_match

    current_vanity_uses = current_snapshot.get("vanity_uses")
    previous_vanity_uses = previous_snapshot.get("vanity_uses")
    if (
        current_vanity_uses is not None
        and previous_vanity_uses is not None
        and current_vanity_uses > previous_vanity_uses
    ):
        return {
            "type": "vanity",
            "code": "vanity",
            "uses": current_vanity_uses,
            "inviter_id": None,
            "inviter_name": "Vanity URL",
        }

    return None


def format_timeout_duration(until) -> str | None:
    if until is None:
        return None

    remaining = until - discord.utils.utcnow()
    total_seconds = max(0, int(remaining.total_seconds()))
    if total_seconds < 60:
        return f"{total_seconds}s"
    if total_seconds < 3600:
        minutes, seconds = divmod(total_seconds, 60)
        return f"{minutes}m {seconds}s" if seconds else f"{minutes}m"
    if total_seconds < 86400:
        hours, remainder = divmod(total_seconds, 3600)
        minutes = remainder // 60
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"

    days, remainder = divmod(total_seconds, 86400)
    hours = remainder // 3600
    return f"{days}d {hours}h" if hours else f"{days}d"




async def handle_counting_game_message(message: discord.Message) -> bool:
    if message.channel.id != COUNTING_GAME_CHANNEL_ID:
        return False

    result = evaluate_counting_attempt(
        get_counting_state(),
        message.author.id,
        message.content,
    )

    if result["status"] == "invalid_format":
        try:
            await message.delete()
        except Exception:
            pass
        await message.channel.send(
            embed=build_notice_embed(
                (
                    f"{message.author.mention} counting only.\n"
                    f"Send **{result['expected']}** next."
                ),
                level="warning",
                actor=message.author,
                target=message.author,
                title="Counting Channel",
            ),
            delete_after=5,
        )
        return True

    if result["status"] in {"same_user", "wrong_number"}:
        set_counting_state(result["state"])
        try:
            await message.delete()
        except Exception:
            pass

        if result["status"] == "same_user":
            description = (
                f"{message.author.mention} cannot count twice in a row.\n"
                f"Streak broken at **{result['broken_at']}**. Start again from **1**.\n"
                f"High score: **{result['state']['high_score']}**"
            )
        else:
            description = (
                f"{message.author.mention} sent **{result['received']}**, but the next number was **{result['expected']}**.\n"
                f"Streak broken at **{result['broken_at']}**. Start again from **1**.\n"
                f"High score: **{result['state']['high_score']}**"
            )

        await message.channel.send(
            embed=build_notice_embed(
                description,
                level="error",
                actor=message.author,
                target=message.author,
                title="Counting Reset",
            ),
            delete_after=8,
        )
        return True

    set_counting_state(result["state"])

    try:
        await message.add_reaction("✅")
    except Exception:
        pass

    return True


async def fetch_current_invite_snapshot(guild: discord.Guild) -> dict:
    invites = []
    vanity_uses = None

    try:
        invites = await guild.invites()
    except (discord.Forbidden, discord.HTTPException):
        invites = []

    try:
        vanity_invite = await guild.vanity_invite()
    except (discord.Forbidden, discord.HTTPException):
        vanity_invite = None

    if vanity_invite is not None:
        vanity_uses = vanity_invite.uses

    return build_invite_snapshot(invites, vanity_uses=vanity_uses)


async def refresh_invite_snapshot(guild: discord.Guild) -> dict:
    snapshot = await fetch_current_invite_snapshot(guild)
    set_invite_snapshot(guild.id, snapshot)
    return snapshot


async def log_member_inviter(member: discord.Member, invite_match: dict | None) -> None:
    log_channel = await resolve_guild_channel(member.guild, INVITE_TRACK_LOG_CHANNEL_ID)
    if log_channel is None:
        return

    inviter_id = invite_match.get("inviter_id") if invite_match else None
    inviter_name = invite_match.get("inviter_name") if invite_match else None
    inviter_value = "Unknown"
    if inviter_id is not None:
        inviter_member = member.guild.get_member(inviter_id)
        if inviter_member is not None:
            inviter_value = f"{inviter_member.mention} (`{inviter_id}`)"
        else:
            inviter_value = f"{inviter_name or 'Unknown'} (`{inviter_id}`)"
    elif inviter_name:
        inviter_value = inviter_name

    invite_code = invite_match.get("code") if invite_match else None
    invite_uses = invite_match.get("uses") if invite_match else None

    history = load_invite_history()
    history[str(member.id)] = {
        "guild_id": member.guild.id,
        "member_name": str(member),
        "inviter_id": inviter_id,
        "inviter_name": inviter_name,
        "invite_code": invite_code,
        "invite_uses": invite_uses,
        "joined_at": discord.utils.utcnow().isoformat(),
    }
    save_invite_history(history)
    embed = build_embed(
        "Invite Tracking",
        "A member joined and the invite source was recorded.",
        level="info",
        actor=member,
        target=member,
        fields=[
            ("Member", f"{member.mention} (`{member.id}`)", False),
            ("Invited By", inviter_value, False),
            ("Invite Code", invite_code or "Unknown", False),
        ],
    )
    if invite_uses is not None:
        embed.add_field(name="Invite Uses", value=str(invite_uses), inline=False)
    await log_channel.send(embed=embed)
    return

    embed = discord.Embed(
        title="📨 Member Join Invite",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Member", value=f"{member.mention} (`{member.id}`)", inline=False)
    embed.add_field(name="Invited By", value=inviter_value, inline=False)
    embed.add_field(name="Invite Code", value=invite_code or "Unknown", inline=False)
    if invite_uses is not None:
        embed.add_field(name="Invite Uses", value=str(invite_uses), inline=False)
    await log_channel.send(embed=embed)


@bot.event
async def on_message(message):
    if not message.guild or message.author == bot.user:
        return

    member = message.author
    guild = message.guild

    if message.author.bot and message.author.id not in ALLOWED_BOTS:
        try:
            await message.delete()
        except Exception:
            pass
        return

    author_roles = role_ids(member)

    automod_enabled = is_automod_enabled()
    is_ticket_channel = getattr(message.channel, "category_id", None) == TICKETS_CATEGORY_ID
    is_automod_bypass = bool(author_roles & AUTOMOD_BYPASS_ROLES) or is_ticket_channel
    if automod_enabled and not is_automod_bypass:
        spam_key = (guild.id, message.channel.id, member.id)
        spam_records = user_message_records[spam_key]
        spam_violation = find_spam_violation(spam_records, message)
        if spam_violation:
            await delete_recent_user_messages(
                message.channel,
                member.id,
                lookback_seconds=spam_violation["lookback"],
                message_ids=spam_violation.get("message_ids"),
            )
            spam_records.clear()
            await message.channel.send(
                embed=build_notice_embed(
                    f"{member.mention} stop spamming.\nReason: {spam_violation['reason']}",
                    level="warning",
                    actor=member,
                    target=member,
                    title="Spam Detected",
                ),
                delete_after=5,
            )
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason=spam_violation["reason"],
                channel=message.channel,
                message_text=message.content,
            )
            return
        result = detect_profanity_ultra(message.content)
        if result == "severe":
            await message.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="Profanity",
                channel=message.channel,
                message_text=message.content,
            )
            return

        if result == "mild":
            await message.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="Profanity",
                channel=message.channel,
                message_text=message.content,
            )
            return

    if not is_automod_bypass:
        try:
            await handle_media_message(message)
        except Exception:
            pass

        content = message.content.lower()
        if LINK_REGEX.search(content) and not is_allowed_link(content):
            await message.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="Unauthorized Link",
                channel=message.channel,
                message_text=message.content,
            )
            await try_dm(member, f"Links are not allowed in **{guild.name}**.")
            return

    if await handle_counting_game_message(message):
        return

    if message.channel.id in sticky_messages:
        data = sticky_messages[message.channel.id]

        try:
            old_message = await message.channel.fetch_message(data["message_id"])
            await old_message.delete()
        except Exception:
            pass

        embed = discord.Embed(
            description=data["content"],
            color=discord.Color.orange(),
        )
        new_message = await message.channel.send(embed=embed)
        sticky_messages[message.channel.id]["message_id"] = new_message.id

    await bot.process_commands(message)


@bot.event
async def on_member_remove(member):
    roles_data = load_roles()
    roles_data[str(member.id)] = [
        role.id
        for role in member.roles
        if role.name != "@everyone" and role.id != VERIFIED_ROLE_ID
    ]
    save_roles(roles_data)


@bot.event
async def on_member_join(member):
    guild = member.guild
    previous_invite_snapshot = get_invite_snapshot(guild.id)

    for role_id in AUTO_ROLES:
        role = guild.get_role(role_id)
        if not role:
            continue

        try:
            await member.add_roles(role, reason="Autorole on join")
        except discord.Forbidden:
            pass

    roles_data = load_roles()
    saved_role_ids = roles_data.get(str(member.id))

    if saved_role_ids:
        roles_to_restore = [guild.get_role(role_id) for role_id in saved_role_ids]
        roles_to_restore = [role for role in roles_to_restore if role]

        if roles_to_restore:
            try:
                await member.add_roles(*roles_to_restore, reason="Restored previous roles")
            except discord.Forbidden:
                pass

    current_invite_snapshot = await refresh_invite_snapshot(guild)
    invite_match = find_used_invite(previous_invite_snapshot, current_invite_snapshot)
    await log_member_inviter(member, invite_match)

    channel = await resolve_guild_channel(guild, WELCOME_CHANNEL_ID)
    if channel is None:
        return

    embed = discord.Embed(
        title=f"Welcome to {guild.name}!",
        description=(
            f"Welcome {member.mention}!\n\n"
            f"**Display Name:** {member.display_name}\n"
            f"**Member Count:** {ordinal(guild.member_count)}"
        ),
        color=discord.Color.gold(),
        timestamp=discord.utils.utcnow(),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text=f"User ID: {member.id}")
    await channel.send(embed=embed)


@bot.event
async def on_ready():
    bot.register_persistent_views()
    await restore_persistent_mm_forms(bot)
    await normalize_ticket_panels(bot)
    for guild in bot.guilds:
        await refresh_invite_snapshot(guild)
    print(f"Logged in as {bot.user}")


@bot.event
async def on_invite_create(invite: discord.Invite):
    await refresh_invite_snapshot(invite.guild)


@bot.event
async def on_invite_delete(invite: discord.Invite):
    await refresh_invite_snapshot(invite.guild)


@bot.event
async def on_message_delete(message):
    if not getattr(message, "author", None) or message.author.bot:
        return
    if not getattr(message, "guild", None):
        return

    log_channel = await resolve_guild_channel(message.guild, MSG_LOG_CHANNEL_ID)
    if log_channel is None:
        return

    content = message.content or "No text content"
    if len(content) > 1000:
        content = f"{content[:1000]}..."

    embed = build_embed(
        "Message Deleted",
        "A message was removed from the server.",
        level="error",
        actor=message.author,
        target=message.author,
        fields=[
            ("User", f"{message.author} (`{message.author.id}`)", False),
            ("Channel", message.channel.mention, False),
            ("Message ID", str(message.id), False),
            ("Content", f"```{content}```", False),
        ],
    )

    embed_data = extract_embed_data(message)
    if embed_data:
        embed.add_field(name="Embeds", value="\n\n".join(embed_data)[:1000], inline=False)

    attachments = extract_attachments(message)
    if attachments:
        embed.add_field(name="Attachments", value="\n".join(attachments), inline=False)

    await log_channel.send(embed=embed)
    return

    log_channel = await resolve_guild_channel(after.guild, MSG_LOG_CHANNEL_ID)
    if log_channel is None:
        return

    before_content = before.content or "No text"
    after_content = after.content or "No text"
    if len(before_content) > 500:
        before_content = f"{before_content[:500]}..."
    if len(after_content) > 500:
        after_content = f"{after_content[:500]}..."

    embed = build_embed(
        "Message Edited",
        "A message was edited in the server.",
        level="warning",
        actor=before.author,
        target=before.author,
        fields=[
            ("User", f"{before.author} (`{before.author.id}`)", False),
            ("Channel", before.channel.mention, False),
            ("Message ID", str(before.id), False),
            ("Before", f"```{before_content}```", False),
            ("After", f"```{after_content}```", False),
        ],
    )

    before_files = extract_attachments(before)
    after_files = extract_attachments(after)
    if before_files or after_files:
        embed.add_field(
            name="Attachments",
            value=f"Before:\n{chr(10).join(before_files) or 'None'}\n\nAfter:\n{chr(10).join(after_files) or 'None'}",
            inline=False,
        )

    before_embeds = extract_embed_data(before)
    after_embeds = extract_embed_data(after)
    if before_embeds or after_embeds:
        embed.add_field(
            name="Embeds",
            value=f"Before:\n{chr(10).join(before_embeds) or 'None'}\n\nAfter:\n{chr(10).join(after_embeds) or 'None'}"[:1000],
            inline=False,
        )

    await log_channel.send(embed=embed)
    return

    log_channel = await resolve_guild_channel(after.guild, MSG_LOG_CHANNEL_ID)
    if log_channel is None:
        return

    embed = discord.Embed(title="🗑️ Message Deleted", color=discord.Color.red())
    embed.add_field(name="User", value=f"{message.author} ({message.author.id})", inline=False)
    embed.add_field(name="Channel", value=message.channel.mention, inline=False)
    embed.add_field(name="Message ID", value=message.id, inline=False)

    content = message.content or "No text content"
    if len(content) > 1000:
        content = f"{content[:1000]}..."
    embed.add_field(name="Content", value=f"```{content}```", inline=False)

    embed_data = extract_embed_data(message)
    if embed_data:
        embed.add_field(name="Embeds", value="\n\n".join(embed_data)[:1000], inline=False)

    attachments = extract_attachments(message)
    if attachments:
        embed.add_field(name="Attachments", value="\n".join(attachments), inline=False)

    await log_channel.send(embed=embed)


@bot.event
async def on_message_edit(before, after):
    if not after.guild or after.author.bot:
        return

    if before.content == after.content and before.attachments == after.attachments:
        return

    member = after.author
    guild = after.guild
    author_roles = role_ids(member)
    automod_enabled = is_automod_enabled()
    is_ticket_channel = getattr(after.channel, "category_id", None) == TICKETS_CATEGORY_ID
    is_automod_bypass = bool(author_roles & AUTOMOD_BYPASS_ROLES) or is_ticket_channel

    if not is_automod_bypass:
        try:
            await handle_media_message(after)
        except Exception:
            pass

    if automod_enabled and not is_automod_bypass:
        result = detect_profanity_ultra(after.content)
        if result == "severe":
            await after.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="Profanity",
                channel=after.channel,
                message_text=after.content,
            )
            return

        if result == "mild":
            await after.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="Profanity",
                channel=after.channel,
                message_text=after.content,
            )
            return

    if not is_automod_bypass:
        content = after.content.lower()
        if LINK_REGEX.search(content) and not is_allowed_link(content):
            await after.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="Unauthorized Link",
                channel=after.channel,
                message_text=after.content,
            )
            await try_dm(member, f"Links are not allowed in **{guild.name}**.")
            return

    log_channel = await resolve_guild_channel(after.guild, MSG_LOG_CHANNEL_ID)
    if log_channel is None:
        return

    embed = build_embed(
        "Message Edited",
        "A message was edited in the server.",
        level="warning",
        actor=before.author,
        target=before.author,
        fields=[
            ("User", f"{before.author} (`{before.author.id}`)", False),
            ("Channel", before.channel.mention, False),
            ("Message ID", str(before.id), False),
        ],
    )

    before_content = before.content or "No text"
    after_content = after.content or "No text"
    if len(before_content) > 500:
        before_content = f"{before_content[:500]}..."
    if len(after_content) > 500:
        after_content = f"{after_content[:500]}..."

    embed.add_field(name="Before", value=f"```{before_content}```", inline=False)
    embed.add_field(name="After", value=f"```{after_content}```", inline=False)

    before_files = extract_attachments(before)
    after_files = extract_attachments(after)
    if before_files or after_files:
        embed.add_field(
            name="Attachments",
            value=f"Before:\n{chr(10).join(before_files) or 'None'}\n\nAfter:\n{chr(10).join(after_files) or 'None'}",
            inline=False,
        )

    before_embeds = extract_embed_data(before)
    after_embeds = extract_embed_data(after)
    if before_embeds or after_embeds:
        embed.add_field(
            name="Embeds",
            value=f"Before:\n{chr(10).join(before_embeds) or 'None'}\n\nAfter:\n{chr(10).join(after_embeds) or 'None'}"[:1000],
            inline=False,
        )

    await log_channel.send(embed=embed)


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    guild = after.guild
    if before.communication_disabled_until == after.communication_disabled_until:
        return

    moderator = None
    reason = "No reason provided"

    await asyncio.sleep(1)
    try:
        async for entry in guild.audit_logs(limit=15, action=discord.AuditLogAction.member_update):
            if getattr(entry.target, "id", None) != after.id:
                continue
            moderator = entry.user
            reason = entry.reason or reason
            break
    except (discord.Forbidden, discord.HTTPException, AttributeError):
        pass

    action = "Mute" if after.communication_disabled_until else "Unmute"
    duration = format_timeout_duration(after.communication_disabled_until)
    if not was_recent_moderation_log(guild.id, action, after.id):
        await log_action(guild, action, moderator or guild.me or guild.owner, after, duration=duration, reason=reason)
    return
    return
    guild = after.guild

    if before.communication_disabled_until != after.communication_disabled_until:
        moderator = None
        reason = "No reason provided"

        await asyncio.sleep(1)
        async for entry in guild.audit_logs(limit=15, action=discord.AuditLogAction.member_update):
            if entry.target.id != after.id:
                continue

            if entry.after.communication_disabled_until != after.communication_disabled_until:
                continue

            moderator = entry.user
            reason = entry.reason or "No reason provided"
            break

        moderator = moderator or guild.me
        if moderator is None:
            return

        if after.communication_disabled_until:
            now = datetime.now(timezone.utc)
            duration = after.communication_disabled_until - now
            seconds = int(duration.total_seconds())

            if seconds < 60:
                duration_str = f"{seconds}s"
            elif seconds < 3600:
                duration_str = f"{seconds // 60} min"
            elif seconds < 86400:
                duration_str = f"{seconds // 3600} hr"
            else:
                duration_str = f"{seconds // 86400} day(s)"

            action = "Mute"
        else:
            duration_str = None
            action = "Unmute"

        if not was_recent_moderation_log(guild.id, action, after.id):
            await log_action(guild, action, moderator, after, duration=duration_str, reason=reason)

    before_roles = set(before.roles)
    after_roles = set(after.roles)
    if before_roles == after_roles:
        return

    added = after_roles - before_roles
    removed = before_roles - after_roles

    async for entry in guild.audit_logs(limit=10, action=discord.AuditLogAction.member_role_update):
        if entry.target.id != after.id:
            continue

        embed = discord.Embed(
            title="👥 Roles Updated",
            color=discord.Color.blue(),
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="User", value=f"{after} ({after.id})", inline=False)
        embed.add_field(name="Moderator", value=f"{entry.user} ({entry.user.id})", inline=False)

        if added:
            embed.add_field(name="Added", value=", ".join(role.mention for role in added), inline=False)

        if removed:
            embed.add_field(name="Removed", value=", ".join(role.mention for role in removed), inline=False)

        embed.add_field(name="Reason", value=entry.reason or "No reason provided", inline=False)
        await send_moderation_log_embed(guild, embed)
        break


@bot.event
async def on_member_ban(guild, user):
    await asyncio.sleep(1)
    try:
        async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.ban):
            if getattr(entry.target, "id", None) != user.id:
                continue
            if was_recent_moderation_log(guild.id, "Ban", user.id):
                return
            await log_action(guild, "Ban", entry.user, user, reason=entry.reason or "No Reason")
            return
    except (discord.Forbidden, discord.HTTPException, AttributeError):
        return
    return
    await asyncio.sleep(1)

    async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.ban):
        if entry.target.id != user.id:
            continue

        if was_recent_moderation_log(guild.id, "Ban", user.id):
            break

        await log_action(guild, "Ban", entry.user, user, reason=entry.reason or "No Reason")
        break


@bot.event
async def on_member_unban(guild, user):
    await asyncio.sleep(1)
    try:
        async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.unban):
            if getattr(entry.target, "id", None) != user.id:
                continue
            if was_recent_moderation_log(guild.id, "Unban", user.id):
                return
            await log_action(guild, "Unban", entry.user, user, reason=entry.reason or "No Reason")
            return
    except (discord.Forbidden, discord.HTTPException, AttributeError):
        return
    return
    await asyncio.sleep(1)

    async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.unban):
        if entry.target.id != user.id:
            continue

        if was_recent_moderation_log(guild.id, "Unban", user.id):
            break

        await log_action(guild, "Unban", entry.user, user, reason=entry.reason or "No Reason")
        break
