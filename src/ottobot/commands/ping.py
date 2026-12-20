"""!ping — check that the bot is alive and see how your message got there."""

from ottobot import Context, command
from ottobot.messages import fits


@command("ping", help="Check that the bot is alive")
async def ping(ctx: Context) -> str:
    who = ctx.sender_name or "you"
    reply = f"@[{who}] pong ({ctx.path_description})"
    if not fits(reply):
        # A long route doesn't fit in one packet.
        reply = f"@[{who}] pong ({ctx.message.hop_count} hops)"
    return reply
