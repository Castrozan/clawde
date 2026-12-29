import asyncio

import discord
from application_flags import fetch_application_flags, intents_the_application_refuses

from hub.bot_connection import read_token_when_present
from hub.hub_log import log

RETRY_SECONDS = 120


def intents_allowed_for(bot_name: str, application_flags: int) -> discord.Intents:
    intents = discord.Intents.all()
    refused = intents_the_application_refuses(application_flags)
    for intent in refused:
        setattr(intents, intent, False)
    if refused:
        log(
            f"{bot_name} connects without {', '.join(refused)}:"
            " not enabled for its application in the Discord developer portal"
        )
    return intents


async def keep_bot_connected(
    bot,
    open_connection,
    tokens,
    fetch_flags=fetch_application_flags,
    wait=asyncio.sleep,
) -> None:
    while True:
        connection = None
        try:
            token = await read_token_when_present(bot.token_file)
            tokens[bot.name] = token
            flags = await asyncio.to_thread(fetch_flags, token)
            connection = open_connection(bot, intents_allowed_for(bot.name, flags))
            await connection.start(token)
        except Exception as failure:
            log(f"{bot.name} is offline, next try in {RETRY_SECONDS} s: {failure}")
        finally:
            if connection is not None:
                await connection.close()
        await wait(RETRY_SECONDS)
