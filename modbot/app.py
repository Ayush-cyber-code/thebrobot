import discord
from discord.ext import commands

from .settings import COMMAND_PREFIX, intents
from .ui import build_command_embed


class ModBot(commands.Bot):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._persistent_views_registered = False

    def register_persistent_views(self):
        if self._persistent_views_registered:
            return

        from .views import (
            SalesPingRolePanelView,
            StickyPanel,
            VerifyView,
        )
        from .tickets import register_ticket_views

        # Keep one authoritative persistent-view registry so restarts and reconnects stay aligned.
        self.add_view(VerifyView())
        self.add_view(StickyPanel())
        self.add_view(SalesPingRolePanelView())
        
        register_ticket_views()

        self._persistent_views_registered = True

    async def setup_hook(self):
        self.register_persistent_views()

    async def on_command_error(self, ctx, error):
        if hasattr(ctx.command, "on_error"):
            return

        original = getattr(error, "original", error)

        if isinstance(error, commands.CommandNotFound):
            return

        if isinstance(error, commands.MissingRequiredArgument):
            await ctx.send(
                embed=build_command_embed(
                    ctx,
                    "Missing Information",
                    f"You are missing the `{error.param.name}` argument for this command.",
                    level="warning",
                )
            )
            return

        if isinstance(error, (commands.BadArgument, commands.BadUnionArgument, commands.UserInputError)):
            await ctx.send(
                embed=build_command_embed(
                    ctx,
                    "Invalid Input",
                    str(error),
                    level="error",
                )
            )
            return

        if isinstance(error, commands.CommandOnCooldown):
            await ctx.send(
                embed=build_command_embed(
                    ctx,
                    "Slow Down",
                    f"Try again in {error.retry_after:.1f} seconds.",
                    level="warning",
                )
            )
            return

        if isinstance(error, commands.NoPrivateMessage):
            await ctx.send(
                embed=build_command_embed(
                    ctx,
                    "Server Only",
                    "This command can only be used inside a server.",
                    level="warning",
                )
            )
            return

        if isinstance(error, commands.CheckFailure):
            await ctx.send(
                embed=build_command_embed(
                    ctx,
                    "Permission Denied",
                    "You cannot use this command here.",
                    level="error",
                )
            )
            return

        await ctx.send(
            embed=build_command_embed(
                ctx,
                "Command Error",
                f"Something went wrong while running this command.\n`{original}`",
                level="error",
            )
        )


bot = ModBot(
    command_prefix=COMMAND_PREFIX,
    intents=intents,
    help_command=None,
)
