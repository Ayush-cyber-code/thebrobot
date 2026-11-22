from __future__ import annotations

import asyncio
import html
import json
import re
from datetime import timezone
from pathlib import Path

import discord
from discord.ext import commands

from .app import bot
from .settings import (
    ADMIN_GIVER_ROLES,
    BOT_OWNER_ID,
    EXCHANGER_ROLE_ID,
    MIDDLEMAN_TEAM_ROLE_ID,
    MODERATOR_ROLE_ID,
    SALES_TEAM_ROLE_ID,
    TICKET_STATE_FILE,
    TICKETS_CATEGORY_ID,
    TICKET_TRANSCRIPTS_CHANNEL_ID,
)
from .ui import build_command_embed, build_interaction_embed

TICKET_TYPES = {
    "buysell": ("Buy / Sell", SALES_TEAM_ROLE_ID, 1),
    "middleman": ("Middleman", MIDDLEMAN_TEAM_ROLE_ID, 2),
    "exchange": ("Exchange", EXCHANGER_ROLE_ID, 1),
    "support": ("Support", MODERATOR_ROLE_ID, 1),
}


def _load_state() -> dict:
    try:
        return json.loads(TICKET_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"tickets": {}, "panels": {}}


STATE = _load_state()
STATE.setdefault("tickets", {})
STATE.setdefault("panels", {})
_state_lock = asyncio.Lock()


async def _save_state() -> None:
    async with _state_lock:
        TICKET_STATE_FILE.write_text(json.dumps(STATE, indent=2), encoding="utf-8")


def _is_admin(member: discord.Member) -> bool:
    return any(role.id in ADMIN_GIVER_ROLES for role in member.roles)


def _can_control(member: discord.Member, ticket: dict) -> bool:
    return _is_admin(member) or any(role.id == ticket["role_id"] for role in member.roles)


def _can_action(member: discord.Member, ticket: dict, action: str) -> bool:
    if _is_admin(member):
        return True
    if member.id == ticket.get("owner_id"):
        return action == "close"
    if _can_control(member, ticket):
        return True
    return False


def _active_open_count(owner_id: int, kind: str) -> int:
    limit = TICKET_TYPES[kind][2]
    kinds = {kind} if limit == 1 else {"middleman"}
    return sum(
        t["owner_id"] == owner_id and t["kind"] in kinds and t["status"] == "open"
        for t in STATE["tickets"].values()
    )


def _ticket_embed(ticket: dict) -> discord.Embed:
    label = TICKET_TYPES[ticket["kind"]][0]
    embed = discord.Embed(title=f"{label} Ticket", color=discord.Color.blurple())
    embed.description = (
        f"**Status:** {ticket['status'].title()}\n"
        f"**Opened by:** <@{ticket['owner_id']}>\n"
        f"**Responsible team:** <@&{ticket['role_id']}>\n"
        "Use the buttons below to manage this ticket. The responsible team can use every action; the opener can close it.\n"
        "Commands are also available: `!close`, `!open`, `!transcript`, `!delete`, `!ticketadd <user>`."
    )
    return embed


async def _ticket_controls(channel: discord.TextChannel, ticket: dict) -> None:
    message = None
    if ticket.get("panel_message_id"):
        try:
            message = await channel.fetch_message(ticket["panel_message_id"])
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            message = None
    if message is None:
        message = await channel.send(embed=_ticket_embed(ticket), view=TicketActionView(status=ticket.get("status", "open")))
        ticket["panel_message_id"] = message.id
        try:
            await message.pin(reason="Pin ticket status and command guide")
        except (discord.Forbidden, discord.HTTPException):
            pass
    else:
        await message.edit(embed=_ticket_embed(ticket), view=TicketActionView(status=ticket.get("status", "open")))
        if not message.pinned:
            try:
                await message.pin(reason="Pin ticket status and command guide")
            except (discord.Forbidden, discord.HTTPException):
                pass
    await _save_state()


async def normalize_ticket_panels(client: discord.Client) -> None:
    for channel_id, ticket in list(STATE["tickets"].items()):
        try:
            channel = client.get_channel(int(channel_id)) or await client.fetch_channel(int(channel_id))
            for role_id in ADMIN_GIVER_ROLES:
                role = channel.guild.get_role(role_id)
                if role:
                    await channel.set_permissions(
                        role,
                        overwrite=discord.PermissionOverwrite(
                            view_channel=True,
                            send_messages=True,
                            read_message_history=True,
                        ),
                        reason="Ensure admin givers can manage all tickets",
                    )
            await _ticket_controls(channel, ticket)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            continue


async def _transcript(channel: discord.TextChannel, ticket: dict) -> discord.File:
    rows = []
    async for msg in channel.history(limit=None, oldest_first=True):
        body = html.escape(msg.content or "").replace("\n", "<br>")
        if msg.reference and msg.reference.message_id:
            target_id = msg.reference.message_id
            body = (
                f'<a class="reply" href="#message-{target_id}" '
                f'title="Jump to the replied-to message">↳ Reply to message {target_id}</a>'
                f'<div class="message-body">{body}</div>'
            )
        else:
            body = f'<div class="message-body">{body or "<em>[no text]</em>"}</div>'
        if msg.attachments:
            body += '<div class="attachments">' + "".join(
                f'<a href="{html.escape(a.url, quote=True)}">{html.escape(a.filename)}</a>' for a in msg.attachments
            )
            body += "</div>"
        created = msg.created_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        rows.append(
            f'<article class="message" id="message-{msg.id}">'
            f'<header><strong>{html.escape(msg.author.display_name)}</strong>'
            f'<span>{created}</span><span class="message-id">ID {msg.id}</span></header>'
            f'<div class="content">{body}</div></article>'
        )
    label = html.escape(TICKET_TYPES[ticket["kind"]][0])
    document = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{label} transcript · {html.escape(channel.name)}</title>"
        "<style>"
        ":root{color-scheme:dark;--bg:#1e1f22;--surface:#2b2d31;--line:#3f4147;--text:#f2f3f5;--muted:#aeb2b9;--link:#8bb8ff}"
        "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}"
        ".wrap{max-width:920px;margin:40px auto;padding:0 20px}.hero{padding:24px;background:var(--surface);border:1px solid var(--line);border-radius:12px;margin-bottom:18px}"
        "h1{font-size:24px;margin:0 0 6px}.subtitle{color:var(--muted)}.message{padding:16px 18px;border-bottom:1px solid var(--line);scroll-margin-top:16px}"
        ".message:target{background:#343b49;outline:2px solid #668ac2;border-radius:8px}header{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;margin-bottom:7px}"
        "header span,.message-id{font-size:12px;color:var(--muted)}.content{overflow-wrap:anywhere}.message-body{white-space:normal}"
        ".reply{display:inline-block;color:var(--link);text-decoration:none;font-size:13px;padding:2px 8px;margin-bottom:6px;border-left:2px solid var(--link);background:#25272b;border-radius:3px}"
        ".reply:hover{text-decoration:underline}.attachments{display:flex;flex-wrap:wrap;gap:8px;margin-top:9px}.attachments a{color:var(--link);background:#25272b;padding:6px 10px;border-radius:6px;text-decoration:none}"
        ".footer{color:var(--muted);font-size:12px;padding:16px 4px}a{color:var(--link)}@media(max-width:600px){.wrap{margin:18px auto;padding:0 12px}.hero{padding:18px}}"
        "</style></head><body><main class='wrap'>"
        f"<section class='hero'><h1>{label} transcript</h1>"
        f"<div class='subtitle'>#{html.escape(channel.name)} · {len(rows)} messages</div></section>"
        + "".join(rows)
        + "<div class='footer'>Generated by the support bot. Click a reply reference to jump to the original message.</div>"
        + "</main></body></html>"
    )
    path = Path(TICKET_STATE_FILE.parent / f"ticket-{channel.id}.html")
    path.write_text(document, encoding="utf-8")
    return discord.File(path, filename=f"ticket-{channel.id}.html")


def _record_event(ticket: dict, action: str, actor_id: int) -> dict:
    event = {"action": action, "actor_id": actor_id, "at": discord.utils.utcnow().isoformat()}
    ticket.setdefault("events", []).append(event)
    return event


def _event_field(ticket: dict, action: str) -> tuple[str, str] | None:
    event = next((item for item in reversed(ticket.get("events", [])) if item.get("action") == action), None)
    if not event:
        return None
    try:
        timestamp = int(discord.utils.parse_time(event["at"]).timestamp())
    except (KeyError, TypeError, ValueError, AttributeError):
        timestamp = 0
    actor_id = event.get("actor_id")
    actor = f"<@{actor_id}>" if actor_id else "Unknown"
    return actor, (f"<t:{timestamp}:F>" if timestamp else "Unknown")


def _transcript_embed(channel: discord.TextChannel, ticket: dict, actor_id: int, message_count: int) -> discord.Embed:
    label = TICKET_TYPES[ticket["kind"]][0]
    embed = discord.Embed(title=f"{label} Ticket Transcript", color=discord.Color.blurple())
    embed.description = f"Transcript for <#{channel.id}> (`{channel.name}`)."
    opened = _event_field(ticket, "opened")
    embed.add_field(name="Opened", value=f"{opened[0]}\n{opened[1]}" if opened else f"<@{ticket['owner_id']}>\nTime not recorded", inline=True)
    for action, title in (("closed", "Last Closed"), ("reopened", "Last Reopened"), ("deleted", "Deleted")):
        details = _event_field(ticket, action)
        embed.add_field(name=title, value=f"{details[0]}\n{details[1]}" if details else "Not recorded", inline=True)
    embed.add_field(name="Ticket Details", value=(
        f"**Type:** {label}\n**Status:** {ticket.get('status', 'unknown').title()}\n"
        f"**Responsible team:** <@&{ticket['role_id']}>\n**Transcript requested by:** <@{actor_id}>\n"
        f"**Messages:** {message_count}\n**Additional members:** {len(ticket.get('added_user_ids', []))}"
    ), inline=False)
    return embed


async def _send_transcript(channel: discord.TextChannel, ticket: dict, actor_id: int) -> None:
    output = channel.guild.get_channel(TICKET_TRANSCRIPTS_CHANNEL_ID)
    if not isinstance(output, discord.TextChannel):
        try:
            output = await channel.guild.fetch_channel(TICKET_TRANSCRIPTS_CHANNEL_ID)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            output = None
    if not isinstance(output, discord.TextChannel):
        raise RuntimeError("Set TICKET_TRANSCRIPTS_CHANNEL_ID to a text channel.")
    file = await _transcript(channel, ticket)
    try:
        message_count = 0
        async for _ in channel.history(limit=None):
            message_count += 1
        await output.send(embed=_transcript_embed(channel, ticket, actor_id, message_count), file=file)
    finally:
        file.close()


PENDING_ACTIONS: dict[int, str] = {}
for _channel_id, _ticket in STATE["tickets"].items():
    if _ticket.get("pending_action"):
        PENDING_ACTIONS[int(_channel_id)] = _ticket["pending_action"]


async def _apply_action(guild: discord.Guild, channel, ticket: dict, action: str, actor_id: int) -> str:
    if action == "close":
        owner = guild.get_member(ticket["owner_id"])
        if owner is None:
            try:
                owner = await guild.fetch_member(ticket["owner_id"])
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                owner = None
        if owner and not _is_admin(owner):
            await channel.set_permissions(owner, overwrite=discord.PermissionOverwrite(view_channel=False, send_messages=False))
        _record_event(ticket, "closed", actor_id)
        ticket["status"] = "closed"
        await _ticket_controls(channel, ticket)
        return "Ticket closed. The opener's access has been removed."
    if action == "open":
        if _active_open_count(ticket["owner_id"], ticket["kind"]) >= TICKET_TYPES[ticket["kind"]][2]:
            return "Reopening would exceed the opener's active ticket limit."
        owner = guild.get_member(ticket["owner_id"])
        if owner is None:
            try:
                owner = await guild.fetch_member(ticket["owner_id"])
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                owner = None
        if owner:
            await channel.set_permissions(owner, overwrite=discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True))
        _record_event(ticket, "reopened", actor_id)
        ticket["status"] = "open"
        await _ticket_controls(channel, ticket)
        return "Ticket reopened. The opener can access it again."
    if action == "transcript":
        await _send_transcript(channel, ticket, actor_id)
        return "Transcript and ticket summary sent to the transcripts channel."
    if action == "delete":
        if not any(event.get("action") == "deleted" for event in ticket.get("events", [])):
            _record_event(ticket, "deleted", actor_id)
        ticket["status"] = "deleted"
        await _save_state()
        # Preserve the final history and deletion details before removing the ticket channel.
        await _send_transcript(channel, ticket, actor_id)
        STATE["tickets"].pop(str(channel.id), None)
        PENDING_ACTIONS.pop(channel.id, None)
        await _save_state()
        await channel.delete(reason="Ticket deleted")
        return "Ticket deleted."
    return "Unknown ticket action."


class TicketPanelView(discord.ui.View):
    def __init__(self, kind: str):
        super().__init__(timeout=None)
        self.kind = kind
        self.add_item(discord.ui.Button(label="Open Ticket", style=discord.ButtonStyle.success, custom_id=f"ticket:open:{kind}"))
        self.children[0].callback = self.open_ticket

    async def open_ticket(self, interaction: discord.Interaction):
        guild = interaction.guild
        label, role_id, limit = TICKET_TYPES[self.kind]
        if not role_id or not TICKETS_CATEGORY_ID:
            return await interaction.response.send_message(embed=build_interaction_embed(interaction, "Ticket Setup Required", "The ticket category or responsible team role has not been configured.", level="error"), ephemeral=True)
        if _active_open_count(interaction.user.id, self.kind) >= limit:
            return await interaction.response.send_message(embed=build_interaction_embed(interaction, "Open Ticket Limit Reached", f"You can have up to {limit} open {label.lower()} ticket(s).", level="warning"), ephemeral=True)
        category = guild.get_channel(TICKETS_CATEGORY_ID)
        role = guild.get_role(role_id)
        if not isinstance(category, discord.CategoryChannel) or not role:
            return await interaction.response.send_message(embed=build_interaction_embed(interaction, "Ticket Setup Error", "The configured category or team role could not be found.", level="error"), ephemeral=True)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            role: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        }
        for admin_role_id in ADMIN_GIVER_ROLES:
            admin_role = guild.get_role(admin_role_id)
            if admin_role:
                overwrites[admin_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        name = f"{self.kind}-{interaction.user.name}"[:90]
        channel = await guild.create_text_channel(name, category=category, overwrites=overwrites, reason=f"{label} ticket")
        ticket = {
            "owner_id": interaction.user.id,
            "kind": self.kind,
            "role_id": role_id,
            "status": "open",
            "panel_message_id": None,
            "events": [],
            "added_user_ids": [],
        }
        _record_event(ticket, "opened", interaction.user.id)
        STATE["tickets"][str(channel.id)] = ticket
        await _save_state()
        await channel.send(content=f"<@&{role_id}> <@{interaction.user.id}>", embed=discord.Embed(title=f"{label} Ticket Opened", description=f"Opened by {interaction.user.mention}. The responsible team has been notified.", color=discord.Color.blurple()))
        await _ticket_controls(channel, ticket)
        await interaction.response.send_message(embed=build_interaction_embed(interaction, "Ticket Created", f"Your private ticket is ready: {channel.mention}", level="success"), ephemeral=True)


class TicketConfirmView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger, custom_id="ticket:action:confirm")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await _handle_confirmation(interaction, confirm=True)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, custom_id="ticket:action:cancel")
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await _handle_confirmation(interaction, confirm=False)


class TicketActionView(discord.ui.View):
    def __init__(self, *, status: str = "open", include_all: bool = False):
        super().__init__(timeout=None)
        if include_all or status == "open":
            close_button = discord.ui.Button(
                label="Close", style=discord.ButtonStyle.secondary, custom_id="ticket:action:close"
            )
            close_button.callback = self._close
            self.add_item(close_button)
        if include_all or status != "open":
            reopen_button = discord.ui.Button(
                label="Reopen", style=discord.ButtonStyle.success, custom_id="ticket:action:open"
            )
            reopen_button.callback = self._reopen
            self.add_item(reopen_button)
        transcript_button = discord.ui.Button(
            label="Transcript", style=discord.ButtonStyle.primary, custom_id="ticket:action:transcript"
        )
        transcript_button.callback = self._transcript
        self.add_item(transcript_button)
        delete_button = discord.ui.Button(
            label="Delete", style=discord.ButtonStyle.danger, custom_id="ticket:action:delete"
        )
        delete_button.callback = self._delete
        self.add_item(delete_button)

    async def _close(self, interaction: discord.Interaction):
        await _request_ticket_action(interaction, "close")

    async def _reopen(self, interaction: discord.Interaction):
        await _request_ticket_action(interaction, "open")

    async def _transcript(self, interaction: discord.Interaction):
        await _request_ticket_action(interaction, "transcript")

    async def _delete(self, interaction: discord.Interaction):
        await _request_ticket_action(interaction, "delete")


async def _request_ticket_action(interaction: discord.Interaction, action: str):
    ticket = STATE["tickets"].get(str(interaction.channel_id))
    if not ticket or not _can_action(interaction.user, ticket, action):
        return await interaction.response.send_message(
            embed=build_interaction_embed(interaction, "Access Denied", "The opener can close their ticket. Only the responsible team and administrators can run this action.", level="error"),
            ephemeral=True,
        )
    if (action == "close" and ticket["status"] == "closed") or (action == "open" and ticket["status"] == "open"):
        return await interaction.response.send_message(
            embed=build_interaction_embed(interaction, "Ticket Status Unchanged", f"This ticket is already {ticket['status']}.", level="warning"),
            ephemeral=True,
        )
    PENDING_ACTIONS[interaction.channel_id] = action
    ticket["pending_action"] = action
    await _save_state()
    await interaction.response.send_message(
        embed=build_interaction_embed(interaction, "Confirm Ticket Action", f"Confirm to **{action}** this ticket, or cancel to leave it unchanged.", level="warning"),
        view=TicketConfirmView(), ephemeral=True,
    )


async def _handle_confirmation(interaction: discord.Interaction, *, confirm: bool):
    channel_id = interaction.channel_id
    ticket = STATE["tickets"].get(str(channel_id))
    action = PENDING_ACTIONS.get(channel_id)
    if not ticket or not action or not _can_action(interaction.user, ticket, action):
        return await interaction.response.send_message(
            embed=build_interaction_embed(interaction, "No Pending Action", "You cannot confirm or cancel this ticket action.", level="warning"),
            ephemeral=True,
        )
    if not confirm:
        PENDING_ACTIONS.pop(channel_id, None)
        ticket.pop("pending_action", None)
        await _save_state()
        return await interaction.response.send_message(
            embed=build_interaction_embed(interaction, "Action Cancelled", "The ticket was not changed.", level="info"),
            ephemeral=True,
        )
    try:
        result = await _apply_action(interaction.guild, interaction.channel, ticket, action, interaction.user.id)
    except (discord.Forbidden, discord.HTTPException, RuntimeError) as error:
        return await interaction.response.send_message(
            embed=build_interaction_embed(interaction, "Ticket Action Failed", f"I could not {action} this ticket: {error}", level="error"),
            ephemeral=True,
        )
    PENDING_ACTIONS.pop(channel_id, None)
    ticket.pop("pending_action", None)
    await _save_state()
    await interaction.response.send_message(
        embed=build_interaction_embed(interaction, "Ticket Updated", result, level="success"), ephemeral=True,
    )




def register_ticket_views():
    for kind in TICKET_TYPES:
        bot.add_view(TicketPanelView(kind))
    bot.add_view(TicketConfirmView())
    # Register every stable custom ID globally; pinned messages only show the
    # action that matches their current status.
    bot.add_view(TicketActionView(include_all=True))


def _ticket_command_access(ctx) -> bool:
    return ctx.author.id == BOT_OWNER_ID


async def _send_panel(ctx, kind: str):
    if not _ticket_command_access(ctx):
        return await ctx.send(embed=build_command_embed(ctx, "Access Denied", "Only the bot owner can publish ticket panels.", level="error"))
    label = TICKET_TYPES[kind][0]
    panel_title = "Support" if kind == "support" else f"{label} Support"
    msg = await ctx.send(embed=discord.Embed(title=panel_title, description="Open a private ticket to contact the responsible team. Include the relevant details so they can help you.", color=discord.Color.blurple()), view=TicketPanelView(kind))
    STATE["panels"][str(msg.id)] = kind
    await _save_state()


@bot.command(name="buysellpanel")
async def buysellpanel(ctx): await _send_panel(ctx, "buysell")

@bot.command(name="middlemanpanel")
async def middlemanpanel(ctx): await _send_panel(ctx, "middleman")

@bot.command(name="exchangepanel")
async def exchangepanel(ctx): await _send_panel(ctx, "exchange")


@bot.command(name="supportpanel")
async def supportpanel(ctx): await _send_panel(ctx, "support")


async def _manual_action(ctx, action: str):
    ticket = STATE["tickets"].get(str(ctx.channel.id))
    if not ticket or not _can_action(ctx.author, ticket, action):
        return await ctx.send(embed=build_command_embed(ctx, "Access Denied", "The opener can close their ticket. Only the responsible team and administrators can run this action.", level="error"))
    if ticket["status"] == "closed" and action == "close":
        return await ctx.send(embed=build_command_embed(ctx, "Ticket Already Closed", "This ticket is already closed.", level="warning"))
    if ticket["status"] == "open" and action == "open":
        return await ctx.send(embed=build_command_embed(ctx, "Ticket Already Open", "This ticket is already open.", level="warning"))
    PENDING_ACTIONS[ctx.channel.id] = action
    ticket["pending_action"] = action
    await _save_state()
    await ctx.send(embed=build_command_embed(ctx, "Confirm Ticket Action", f"Confirm to **{action}** this ticket, or cancel to leave it unchanged.", level="warning"), view=TicketConfirmView())


@bot.command(name="close", aliases=["ticketclose"])
async def ticketclose(ctx): await _manual_action(ctx, "close")


@bot.command(name="open", aliases=["ticketreopen"])
async def ticketreopen(ctx): await _manual_action(ctx, "open")


@bot.command(name="transcript", aliases=["tickettranscript"])
async def tickettranscript(ctx): await _manual_action(ctx, "transcript")


@bot.command(name="delete", aliases=["ticketdelete"])
async def ticketdelete(ctx): await _manual_action(ctx, "delete")


@bot.command(name="confirm")
async def ticketconfirm(ctx):
    ticket = STATE["tickets"].get(str(ctx.channel.id))
    action = PENDING_ACTIONS.get(ctx.channel.id)
    if not ticket or not action or not _can_action(ctx.author, ticket, action):
        return await ctx.send(embed=build_command_embed(ctx, "No Pending Action", "There is no ticket action awaiting your confirmation.", level="warning"))
    try:
        result = await _apply_action(ctx.guild, ctx.channel, ticket, action, ctx.author.id)
    except (discord.Forbidden, discord.HTTPException, RuntimeError) as error:
        return await ctx.send(embed=build_command_embed(ctx, "Ticket Action Failed", f"I could not {action} this ticket: {error}", level="error"))
    PENDING_ACTIONS.pop(ctx.channel.id, None)
    ticket.pop("pending_action", None)
    await _save_state()
    if action != "delete":
        await ctx.send(embed=build_command_embed(ctx, "Ticket Updated", result, level="success"))


@bot.command(name="cancel")
async def ticketcancel(ctx):
    ticket = STATE["tickets"].get(str(ctx.channel.id))
    action = PENDING_ACTIONS.get(ctx.channel.id)
    if not ticket or not action or not _can_action(ctx.author, ticket, action):
        return await ctx.send(embed=build_command_embed(ctx, "Access Denied", "You cannot manage this ticket.", level="error"))
    PENDING_ACTIONS.pop(ctx.channel.id, None)
    ticket.pop("pending_action", None)
    await _save_state()
    await ctx.send(embed=build_command_embed(ctx, "Action Cancelled", "The ticket was not changed.", level="info"))


@bot.command(name="ticketadd")
async def ticketadd(ctx, user: str):
    ticket = STATE["tickets"].get(str(ctx.channel.id))
    if not ticket or ctx.author.id == ticket.get("owner_id") or not _can_control(ctx.author, ticket):
        return await ctx.send(embed=build_command_embed(ctx, "Access Denied", "You do not have permission to manage this ticket.", level="error"))
    raw = user.strip().strip("<@!>")
    try:
        member = ctx.guild.get_member(int(raw)) or await ctx.guild.fetch_member(int(raw))
    except (ValueError, discord.HTTPException):
        member = ctx.guild.get_member_named(raw)
        if member is None:
            return await ctx.send(embed=build_command_embed(ctx, "Member Not Found", "Use a server username, mention, or user ID.", level="error"))
    await ctx.channel.set_permissions(member, overwrite=discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True))
    added = ticket.setdefault("added_user_ids", [])
    if member.id not in added and member.id != ticket["owner_id"]:
        added.append(member.id)
        await _save_state()
    await ctx.send(embed=build_command_embed(ctx, "Member Added", f"{member.mention} can now view and reply in this ticket. Ticket controls remain restricted to the responsible team and administrators.", level="success"))
