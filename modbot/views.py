from __future__ import annotations

import asyncio
import json
import re

import discord

from .helpers import role_ids
from .settings import (
    ADMIN_GIVER_ROLES,
    SALES_PING_ROLE_ID,
    TICKET_TRANSCRIPTS_CHANNEL_ID,
    MM_FORM_STATE_FILE,
    VERIFIED_ROLE_ID,
    UNVERIFIED_ROLE_ID,
)
from .state import sticky_messages
from .ui import build_interaction_embed, build_panel_embed, trim_embed_text

PANEL_FOOTER_TEXT = "JBEM service panel"
MM_FORM_STATE = {}
try:
    MM_FORM_STATE = json.loads(MM_FORM_STATE_FILE.read_text(encoding="utf-8"))
except (OSError, json.JSONDecodeError):
    MM_FORM_STATE = {}


def save_mm_form_state(view: "MMFormPanelView") -> None:
    if view.message is None:
        return
    MM_FORM_STATE[str(view.message.id)] = {
        "guild_id": view.message.guild.id,
        "channel_id": view.message.channel.id,
        "message_id": view.message.id,
        "requester_id": view.requester.id,
        "participant_ids": list(view.participants),
        "submissions": {str(uid): data for uid, data in view.submissions.items()},
        "completed": view.completed,
        "transcript_sent": view.transcript_sent,
    }
    MM_FORM_STATE_FILE.write_text(json.dumps(MM_FORM_STATE, indent=2), encoding="utf-8")


async def restore_persistent_mm_forms(client: discord.Client) -> None:
    for state in list(MM_FORM_STATE.values()):
        try:
            guild = client.get_guild(state["guild_id"]) or await client.fetch_guild(state["guild_id"])
            requester = guild.get_member(state["requester_id"]) or await guild.fetch_member(state["requester_id"])
            participants = [
                guild.get_member(uid) or await guild.fetch_member(uid)
                for uid in state["participant_ids"]
            ]
            channel = client.get_channel(state["channel_id"]) or await client.fetch_channel(state["channel_id"])
            message = await channel.fetch_message(state["message_id"])
            view = MMFormPanelView(
                requester=requester,
                participant_one=participants[0],
                participant_two=participants[1],
                submissions={int(uid): data for uid, data in state.get("submissions", {}).items()},
                completed=state.get("completed", False),
                transcript_sent=state.get("transcript_sent", False),
            )
            view.message = message
            view._sync_button_state()
            client.add_view(view, message_id=message.id)
            await message.edit(view=view)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException, KeyError, IndexError):
            continue


# --- Existing Views ---


def _bullet_block(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def build_verify_panel_embed() -> discord.Embed:
    return build_panel_embed(
        "Verification",
        "Complete a short verification check to unlock the server.",
        level="success",
        sections=[
            (
                "What You Get",
                _bullet_block(
                    [
                        "Access to the main community channels",
                        "A safer onboarding step for new members",
                        "Automatic role assignment after one click",
                    ]
                ),
            ),
            (
                "How It Works",
                _bullet_block(
                    [
                        "Press the button below to verify",
                        "The verified role is added and the unverified role is removed automatically",
                    ]
                ),
            ),
        ],
        footer_text="Press the button below to begin.",
    )




def build_sticky_panel_embed() -> discord.Embed:
    return build_panel_embed(
        "Sticky Message Panel",
        "Create a reminder panel that stays visible in the current channel.",
        level="warning",
        sections=[
            (
                "Best Use Cases",
                _bullet_block(
                    [
                        "Channel rules and reminders",
                        "Temporary announcements for active discussions",
                        "Instructions members should keep seeing",
                    ]
                ),
            ),
        ],
        footer_text="Create the sticky message with the button below.",
    )




MM_FORM_QUESTIONS = (
    ("roblox_username", "What is your Roblox Username ?"),
    ("trading_items", "What items are you trading ?"),
    ("receiving_items", "What items are you recieving ?"),
    ("comments", "Comments :"),
    ("vouch_middleman", "Will you vouch the MiddleMan ?"),
)


def render_mm_form_status_lines(
    participants: list[tuple[int, str]],
    submitted_user_ids: set[int],
) -> str:
    return "\n".join(
        f"- {label}: **{'Submitted' if user_id in submitted_user_ids else 'Waiting'}**"
        for user_id, label in participants
    )


def build_mm_form_panel_embed(
    *,
    requester_label: str,
    participants: list[tuple[int, str]],
    submitted_user_ids: set[int],
    completed: bool,
) -> discord.Embed:
    status_text = "Both parties submitted. Transcript sent." if completed else "Waiting for both parties to submit."
    return build_panel_embed(
        "MiddleMan Form",
        "Only the two selected users can open and submit this form.",
        level="success" if completed else "info",
        sections=[
            ("Requested By", requester_label),
            ("Participants", "\n".join(f"- {label}" for _, label in participants)),
            ("Questions", "\n".join(f"- {question}" for _, question in MM_FORM_QUESTIONS)),
            ("Submission Status", render_mm_form_status_lines(participants, submitted_user_ids)),
            ("Current State", status_text),
        ],
        footer_text="Each participant should use their own button below.",
    )


def _truncate_embed_value(value: str, limit: int = 1024) -> str:
    return trim_embed_text(value, limit=limit)


def build_mm_form_transcript_embeds(
    *,
    requester_label: str,
    participants: list[dict[str, object]],
    source_channel_label: str,
) -> list[discord.Embed]:
    completed_at = discord.utils.utcnow()
    overview = build_panel_embed(
        "MiddleMan Form Transcript",
        "Both parties completed the middleman form.",
        level="success",
        sections=[
            ("Requested By", requester_label),
            ("Source Channel", source_channel_label),
            ("Completed At", discord.utils.format_dt(completed_at, style="F")),
            ("Participants", "\n".join(f"- {participant['member_label']}" for participant in participants)),
        ],
        footer_text="Participant responses are included below.",
    )
    overview.timestamp = completed_at

    embeds = [overview]
    for participant in participants:
        embed = discord.Embed(
            title=f"MiddleMan Form • {participant['member_label']}",
            color=discord.Color.green(),
            timestamp=completed_at,
        )
        answers = participant["answers"]
        for key, question in MM_FORM_QUESTIONS:
            embed.add_field(
                name=question,
                value=_truncate_embed_value(str(answers.get(key, ""))),
                inline=False,
            )
        embed.set_footer(text=f"User ID: {participant['member_id']}")
        embeds.append(embed)

    return embeds


NUMBER_INPUT_PATTERN = re.compile(r"^\d[\d,]*$")
MILLION_VALUE_PATTERN = re.compile(r"^(\d+(?:\.\d+)?)\s*([kmbt]?)$", re.IGNORECASE)
ORDINAL_PATTERN = re.compile(r"(\d+)(st|nd|rd|th)\b", re.IGNORECASE)
RELATIVE_DATE_PATTERN = re.compile(
    r"^(?:in\s+)?(\d+)\s*(hours?|hrs?|h|days?|d|weeks?|w|months?|mos?|mo|m|years?|yrs?|y)(?:\s+from\s+now|\s+later)?$",
    re.IGNORECASE,
)
















class StickyModal(discord.ui.Modal, title="Create Sticky Message"):
    sticky_input = discord.ui.TextInput(
        label="Sticky Message",
        style=discord.TextStyle.paragraph,
        placeholder="Enter the sticky message...",
        required=True,
        max_length=2000,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(
            description=self.sticky_input.value,
            color=discord.Color.orange(),
        )
        message = await interaction.channel.send(embed=embed)

        sticky_messages[interaction.channel.id] = {
            "content": self.sticky_input.value,
            "message_id": message.id,
        }
        await interaction.response.send_message(
            embed=build_interaction_embed(
                interaction,
                "Sticky Message Saved",
                "The sticky banner is now active in this channel.",
                level="success",
                timestamp=False,
            ),
            ephemeral=True,
        )


class StickyPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Create Sticky Banner", style=discord.ButtonStyle.primary, custom_id="create_sticky_button")
    async def create_sticky(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if not (role_ids(interaction.user) & ADMIN_GIVER_ROLES):
            await interaction.response.send_message(
                embed=build_interaction_embed(
                    interaction,
                    "Permission Denied",
                    "You do not have permission to manage sticky messages.",
                    level="error",
                    timestamp=False,
                ),
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(StickyModal())


class VerifyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Start Verification",
        style=discord.ButtonStyle.success,
        custom_id="verify_button",
    )
    async def verify(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        guild = interaction.guild
        member = interaction.user
        verify_role = guild.get_role(VERIFIED_ROLE_ID)
        unverified_role = guild.get_role(UNVERIFIED_ROLE_ID)

        if verify_role and verify_role in member.roles:
            await interaction.response.send_message(
                embed=build_interaction_embed(
                    interaction,
                    "Already Verified",
                    "You already have the verification role.",
                    level="success",
                    target=member,
                    timestamp=False,
                ),
                ephemeral=True,
            )
            return
        try:
            if verify_role is None:
                raise RuntimeError("The verified role is not configured.")
            await member.add_roles(verify_role, reason="Member completed one-click verification")
            if unverified_role and unverified_role in member.roles:
                await member.remove_roles(unverified_role, reason="Member completed one-click verification")
        except (discord.Forbidden, discord.HTTPException, RuntimeError) as error:
            await interaction.response.send_message(
                embed=build_interaction_embed(interaction, "Verification Unavailable", f"I could not assign the verification role: {error}", level="error"),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=build_interaction_embed(interaction, "Verification Complete", "You are verified and can now access the server.", level="success", target=member),
            ephemeral=True,
        )


class SalesPingRolePanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Get Stock Pings",
        style=discord.ButtonStyle.success,
        custom_id="sales_ping_role:assign:v1",
    )
    async def assign_sales_ping_role(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        guild = interaction.guild
        role = guild.get_role(SALES_PING_ROLE_ID) if guild else None
        if role is None:
            await interaction.response.send_message(
                "The Sales Ping role is unavailable in this server.",
                ephemeral=True,
            )
            return

        member = interaction.user
        try:
            if role in member.roles:
                await member.remove_roles(role, reason="Member opted out through the stock updates role panel")
                await interaction.response.send_message(
                    "You will no longer get pinged for stock updates and exclusive offers.",
                    ephemeral=True,
                )
                return

            await member.add_roles(role, reason="Member opted in through the stock updates role panel")
        except (discord.Forbidden, discord.HTTPException):
            await interaction.response.send_message(
                "I could not update your Sales Ping role. Please contact a server moderator.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            "You will now get pinged for stock updates and exclusive offers!",
            ephemeral=True,
        )


class MMFormModal(discord.ui.Modal, title="MiddleMan Form"):
    roblox_username = discord.ui.TextInput(
        label="What is your Roblox Username ?",
        required=True,
        max_length=100,
    )
    trading_items = discord.ui.TextInput(
        label="What items are you trading ?",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=1000,
    )
    receiving_items = discord.ui.TextInput(
        label="What items are you recieving ?",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=1000,
    )
    comments = discord.ui.TextInput(
        label="Comments :",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=1000,
    )
    vouch_middleman = discord.ui.TextInput(
        label="Will you vouch the MiddleMan ?",
        required=True,
        max_length=100,
    )

    def __init__(self, view: "MMFormPanelView", participant_id: int):
        super().__init__()
        self.view = view
        self.participant_id = participant_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.participant_id:
            await interaction.response.send_message(
                embed=build_interaction_embed(
                    interaction,
                    "Form Locked",
                    "This form is assigned to another user.",
                    level="warning",
                ),
                ephemeral=True,
            )
            return

        answers = {
            "roblox_username": self.roblox_username.value.strip(),
            "trading_items": self.trading_items.value.strip(),
            "receiving_items": self.receiving_items.value.strip(),
            "comments": self.comments.value.strip(),
            "vouch_middleman": self.vouch_middleman.value.strip(),
        }

        await interaction.response.defer(ephemeral=True)
        accepted, completed = await self.view.record_submission(interaction, answers)
        if not accepted:
            await interaction.followup.send(
                embed=build_interaction_embed(
                    interaction,
                    "Already Submitted",
                    "Your form was already submitted earlier.",
                    level="warning",
                ),
                ephemeral=True,
            )
            return

        if completed:
            await interaction.followup.send(
                embed=build_interaction_embed(
                    interaction,
                    "Submission Saved",
                    "Your answers were saved. Both parties have now completed the form.",
                    level="success",
                ),
                ephemeral=True,
            )
            return

        await interaction.followup.send(
            embed=build_interaction_embed(
                interaction,
                "Submission Saved",
                "Your answers were saved. Waiting for the other party to submit.",
                level="info",
            ),
            ephemeral=True,
        )


class MMFormPanelView(discord.ui.View):
    def __init__(
        self,
        *,
        requester: discord.Member,
        participant_one: discord.Member,
        participant_two: discord.Member,
        submissions: dict[int, dict] | None = None,
        completed: bool = False,
        transcript_sent: bool = False,
    ):
        super().__init__(timeout=None)
        self.requester = requester
        self.participants = {
            participant_one.id: participant_one,
            participant_two.id: participant_two,
        }
        self.submissions: dict[int, dict[str, object]] = submissions or {}
        self.message: discord.Message | None = None
        self.completed = completed
        self.transcript_sent = transcript_sent
        self._submit_lock = asyncio.Lock()
        self._participant_buttons: dict[int, discord.ui.Button] = {}

        for participant in (participant_one, participant_two):
            button = discord.ui.Button(
                label=self._button_label(participant, submitted=False),
                style=discord.ButtonStyle.primary,
                custom_id=f"mmform_{participant.id}",
            )
            button.callback = self._build_button_callback(participant.id)
            self._participant_buttons[participant.id] = button
            self.add_item(button)

    def _button_label(self, participant: discord.Member, *, submitted: bool) -> str:
        prefix = "Submitted" if submitted else "Fill Form"
        return f"{prefix} - {participant.display_name[:55]}"
        prefix = "Submitted" if submitted else "Fill Form"
        return f"{prefix} • {participant.display_name[:55]}"

    def _participant_rows(self) -> list[tuple[int, str]]:
        return [(user_id, member.mention) for user_id, member in self.participants.items()]

    def _build_button_callback(self, participant_id: int):
        async def callback(interaction: discord.Interaction) -> None:
            if interaction.user.id != participant_id:
                await interaction.response.send_message(
                    embed=build_interaction_embed(
                        interaction,
                        "Button Locked",
                        "This button is assigned to another user.",
                        level="warning",
                    ),
                    ephemeral=True,
                )
                return

            if participant_id in self.submissions:
                await interaction.response.send_message(
                    embed=build_interaction_embed(
                        interaction,
                        "Already Submitted",
                        "You already submitted your answers for this form.",
                        level="warning",
                    ),
                    ephemeral=True,
                )
                return

            await interaction.response.send_modal(MMFormModal(self, participant_id))

        return callback

    def _sync_button_state(self) -> None:
        for user_id, button in self._participant_buttons.items():
            participant = self.participants[user_id]
            submitted = user_id in self.submissions
            button.disabled = self.completed or submitted
            button.style = discord.ButtonStyle.success if submitted else discord.ButtonStyle.primary
            button.label = self._button_label(participant, submitted=submitted)

    async def _refresh_panel_message(self) -> None:
        if self.message is None:
            return

        embed = build_mm_form_panel_embed(
            requester_label=self.requester.mention,
            participants=self._participant_rows(),
            submitted_user_ids=set(self.submissions),
            completed=self.completed,
        )
        await self.message.edit(embed=embed, view=self)

    async def _resolve_transcript_channel(
        self,
        interaction: discord.Interaction,
        channel_id: int,
    ) -> discord.abc.Messageable | None:
        channel = interaction.guild.get_channel(channel_id) or interaction.client.get_channel(channel_id)
        if channel is not None:
            return channel

        try:
            fetched = await interaction.client.fetch_channel(channel_id)
        except Exception:
            return None

        return fetched if isinstance(fetched, discord.abc.Messageable) else None

    async def _send_transcript_embeds(self, interaction: discord.Interaction) -> None:
        if self.transcript_sent:
            return

        self.transcript_sent = True
        save_mm_form_state(self)
        participant_payload = [
            self.submissions[user_id]
            for user_id in self.participants
            if user_id in self.submissions
        ]
        embeds = build_mm_form_transcript_embeds(
            requester_label=self.requester.mention,
            participants=participant_payload,
            source_channel_label=interaction.channel.mention,
        )

        target_channel_ids = {interaction.channel.id, TICKET_TRANSCRIPTS_CHANNEL_ID}
        for channel_id in target_channel_ids:
            channel = await self._resolve_transcript_channel(interaction, channel_id)
            if channel is None:
                continue
            await channel.send(embeds=embeds, allowed_mentions=discord.AllowedMentions.none())

    async def record_submission(
        self,
        interaction: discord.Interaction,
        answers: dict[str, str],
    ) -> tuple[bool, bool]:
        async with self._submit_lock:
            participant = self.participants.get(interaction.user.id)
            if participant is None:
                return False, self.completed

            if self.completed or interaction.user.id in self.submissions:
                return False, self.completed

            self.submissions[interaction.user.id] = {
                "member_id": participant.id,
                "member_label": f"{participant} ({participant.id})",
                "member_mention": participant.mention,
                "avatar_url": getattr(getattr(participant, "display_avatar", None), "url", None),
                "answers": answers,
            }

            self.completed = len(self.submissions) == len(self.participants)
            self._sync_button_state()
            save_mm_form_state(self)
            await self._refresh_panel_message()

            if self.completed:
                await self._send_transcript_embeds(interaction)

            return True, self.completed



















