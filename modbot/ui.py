from __future__ import annotations

import discord

EMBED_COLORS = {
    "info": discord.Color.from_rgb(52, 91, 140),
    "success": discord.Color.from_rgb(34, 153, 84),
    "warning": discord.Color.from_rgb(212, 145, 36),
    "error": discord.Color.from_rgb(192, 57, 43),
    "neutral": discord.Color.from_rgb(84, 101, 111),
}

DEFAULT_NOTICE_TITLES = {
    "info": "Information",
    "success": "Success",
    "warning": "Attention",
    "error": "Action Needed",
}


def trim_embed_text(value: str | None, *, limit: int = 1024) -> str:
    text = (value or "").strip()
    if not text:
        return "N/A"
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3]}..."


def _display_name(entity) -> str:
    if entity is None:
        return "Unknown"
    return getattr(entity, "display_name", None) or getattr(entity, "name", None) or str(entity)


def _avatar_url(entity) -> str | None:
    avatar = getattr(entity, "display_avatar", None)
    if avatar is not None:
        try:
            return avatar.url
        except Exception:
            return None
    return None


def build_embed(
    title: str,
    description: str | None = None,
    *,
    level: str = "info",
    actor=None,
    target=None,
    fields: list[tuple[str, str, bool]] | None = None,
    footer_text: str | None = None,
    timestamp: bool = True,
) -> discord.Embed:
    embed = discord.Embed(
        title=title,
        description=description,
        color=EMBED_COLORS.get(level, EMBED_COLORS["info"]),
        timestamp=discord.utils.utcnow() if timestamp else None,
    )

    for name, value, inline in fields or []:
        embed.add_field(name=name, value=trim_embed_text(value), inline=inline)

    if actor is not None:
        author_name = _display_name(actor)
        avatar_url = _avatar_url(actor)
        if avatar_url:
            embed.set_author(name=author_name, icon_url=avatar_url)
        else:
            embed.set_author(name=author_name)

    if target is not None:
        avatar_url = _avatar_url(target)
        if avatar_url:
            embed.set_thumbnail(url=avatar_url)

    if footer_text:
        embed.set_footer(text=footer_text)

    return embed


def build_notice_embed(
    description: str,
    *,
    level: str = "info",
    actor=None,
    target=None,
    title: str | None = None,
    footer_text: str | None = None,
) -> discord.Embed:
    return build_embed(
        title or DEFAULT_NOTICE_TITLES.get(level, "Information"),
        description,
        level=level,
        actor=actor,
        target=target,
        footer_text=footer_text,
    )


def build_command_embed(
    ctx,
    title: str,
    description: str | None = None,
    *,
    level: str = "info",
    target=None,
    fields: list[tuple[str, str, bool]] | None = None,
    footer_text: str | None = None,
) -> discord.Embed:
    return build_embed(
        title,
        description,
        level=level,
        actor=getattr(ctx, "author", None),
        target=target,
        fields=fields,
        footer_text=footer_text,
    )


def build_interaction_embed(
    interaction: discord.Interaction,
    title: str,
    description: str | None = None,
    *,
    level: str = "info",
    target=None,
    fields: list[tuple[str, str, bool]] | None = None,
    footer_text: str | None = None,
    timestamp: bool = True,
) -> discord.Embed:
    return build_embed(
        title,
        description,
        level=level,
        actor=getattr(interaction, "user", None),
        target=target,
        fields=fields,
        footer_text=footer_text,
        timestamp=timestamp,
    )


def build_panel_embed(
    title: str,
    description: str,
    *,
    sections: list[tuple[str, str]] | None = None,
    footer_text: str | None = None,
    level: str = "info",
) -> discord.Embed:
    return build_embed(
        title,
        description,
        level=level,
        fields=[(name, value, False) for name, value in (sections or [])],
        footer_text=footer_text,
        timestamp=False,
    )
